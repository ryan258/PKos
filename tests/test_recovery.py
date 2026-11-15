"""Synthetic writer/interruption/restore proofs; no personal source data."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pkos.normalize import NormalizationError, normalize, rebuild
from pkos.query import search
from pkos.storage import AcquisitionError, Workspace, checksum_file


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.workspace = Workspace(self.base / "workspace")
        self.source = self.base / "note.md"
        self.source.write_text("SQLite preserves a portable recovery journal.\n")

    def tearDown(self):
        self.temporary.cleanup()

    def test_second_workspace_writer_fails_without_appending(self):
        other = Workspace(self.workspace.root)
        with self.workspace.writer_lock():
            with self.assertRaisesRegex(AcquisitionError, "busy"):
                other.acquire_file(self.source, kind="notes")
        self.assertFalse(self.workspace.ledger.exists())
        self.workspace.acquire_file(self.source, kind="notes")
        self.assertEqual(len(self.workspace.acquisitions()), 1)

    def test_normalize_and_rebuild_share_the_writer_guard(self):
        self.workspace.acquire_file(self.source, kind="notes")
        with self.workspace.writer_lock():
            for operation in (normalize, rebuild):
                with self.assertRaisesRegex(AcquisitionError, "busy"):
                    operation(Workspace(self.workspace.root))
        self.assertFalse(self.workspace.database.exists())

    def test_directory_acquisition_is_reentrant_in_owning_thread(self):
        folder = self.base / "notes"
        folder.mkdir()
        (folder / "one.md").write_text("one source")
        result = self.workspace.acquire_directory(folder, kind="notes")
        self.assertEqual(result["media_type"], "application/zip")
        self.assertEqual(len(self.workspace.acquisitions()), 1)

    def test_symlink_lock_is_refused_without_touching_target(self):
        self.workspace.initialize()
        outside = self.base / "outside.lock"
        outside.write_text("sentinel")
        (self.workspace.control / ".writer.lock").symlink_to(outside)
        with self.assertRaisesRegex(AcquisitionError, "symbolic link"):
            self.workspace.acquire_file(self.source, kind="notes")
        self.assertEqual(outside.read_text(), "sentinel")

    def test_process_exit_releases_lock_without_deleting_coordination_file(self):
        program = (
            "import os,sys; from pathlib import Path; from pkos.storage import Workspace; "
            "workspace=Workspace(Path(sys.argv[1])); "
            "guard=workspace.writer_lock(); guard.__enter__(); os._exit(0)"
        )
        result = subprocess.run(
            [sys.executable, "-c", program, str(self.workspace.root)],
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            timeout=10, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertTrue((self.workspace.control / ".writer.lock").exists())
        self.workspace.acquire_file(self.source, kind="notes")
        self.assertEqual(len(self.workspace.acquisitions()), 1)

    def test_interrupted_ledger_append_is_preserved_and_blocks_ingest(self):
        self.workspace.acquire_file(self.source, kind="notes")
        with self.workspace.ledger.open("ab") as ledger:
            ledger.write(b'{"id":"interrupted')
        before = self.workspace.ledger.read_bytes()
        raw_before = sorted(p.name for p in self.workspace.raw_objects.rglob("*") if p.is_file())
        self.source.write_text("new bytes that must not be added")
        with self.assertRaisesRegex(AcquisitionError, "interrupted append"):
            self.workspace.acquire_file(self.source, kind="notes")
        self.assertEqual(self.workspace.ledger.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.workspace.raw_objects.rglob("*") if p.is_file()), raw_before)

    def test_valid_record_without_final_newline_is_not_silently_joined(self):
        self.workspace.acquire_file(self.source, kind="notes")
        before = self.workspace.ledger.read_bytes().rstrip(b"\n")
        self.workspace.ledger.write_bytes(before)
        with self.assertRaisesRegex(AcquisitionError, "no final newline"):
            self.workspace.acquire_file(self.source, kind="notes")
        self.assertEqual(self.workspace.ledger.read_bytes(), before)

    def test_manifest_rejects_boolean_byte_count(self):
        record = self.workspace.acquire_file(self.source, kind="notes")
        record["bytes"] = True
        self.workspace.ledger.write_text(json.dumps(record) + "\n")
        with self.assertRaisesRegex(AcquisitionError, "wrong type"):
            self.workspace.acquisitions()

    def test_failed_rebuild_preserves_last_usable_index(self):
        acquisition = self.workspace.acquire_file(self.source, kind="notes")
        normalize(self.workspace)
        before = self.workspace.database.read_bytes()
        (self.workspace.root / acquisition["raw_object"]).write_text("corrupt")
        with self.assertRaises(NormalizationError):
            rebuild(self.workspace)
        self.assertEqual(self.workspace.database.read_bytes(), before)
        self.assertEqual(search(self.workspace, "portable")[0]["title"], "note.md")

    def test_malformed_ledger_rebuild_preserves_last_usable_index(self):
        self.workspace.acquire_file(self.source, kind="notes")
        normalize(self.workspace)
        before = self.workspace.database.read_bytes()
        with self.workspace.ledger.open("a") as ledger:
            ledger.write("{interrupted")
        with self.assertRaises(AcquisitionError):
            rebuild(self.workspace)
        self.assertEqual(self.workspace.database.read_bytes(), before)
        self.assertEqual(search(self.workspace, "portable")[0]["title"], "note.md")

    def test_conflicting_restored_acquisition_requires_explicit_rebuild(self):
        original = self.workspace.acquire_file(self.source, kind="notes")
        normalize(self.workspace)
        self.source.write_text("Restored content describes a different constellation.\n")
        restored = self.workspace.acquire_file(self.source, kind="notes")
        restored["id"] = original["id"]
        self.workspace.ledger.write_text(json.dumps(restored) + "\n")

        with self.assertRaisesRegex(NormalizationError, "conflicts with indexed acquisition"):
            normalize(self.workspace)

        self.assertEqual(search(self.workspace, "portable")[0]["acquisition_id"], original["id"])
        self.assertEqual(search(self.workspace, "constellation"), [])
        rebuild(self.workspace)
        self.assertEqual(search(self.workspace, "portable"), [])
        self.assertEqual(search(self.workspace, "constellation")[0]["acquisition_id"], original["id"])

    def test_conflicting_restored_metadata_is_not_silently_ignored(self):
        acquisition = self.workspace.acquire_file(self.source, kind="notes", label="original")
        normalize(self.workspace)
        acquisition["original_path"] = "/synthetic/restored-name.md"
        acquisition["label"] = "restored"
        self.workspace.ledger.write_text(json.dumps(acquisition) + "\n")

        with self.assertRaisesRegex(NormalizationError, "conflicts with indexed acquisition"):
            normalize(self.workspace)

        self.assertEqual(search(self.workspace, "portable")[0]["original_path"], str(self.source.resolve()))

    def test_raw_control_restore_rebuilds_known_answers_and_identical_citations(self):
        sources = {
            "journal.md": "SQLite preserves a portable recovery journal.",
            "garden.md": "The garden plan includes tomatoes and basil.",
            "audio.md": "Audio cues retain take identifiers and timing.",
        }
        for name, content in sources.items():
            source = self.base / name
            source.write_text(content)
            self.workspace.acquire_file(source, kind="notes")
        normalize(self.workspace)
        queries = {
            "portable recovery": "journal.md", "SQLite": "journal.md",
            "tomatoes basil": "garden.md", "garden": "garden.md",
            "audio timing": "audio.md",
        }
        before = {q:search(self.workspace,q) for q in queries}
        restored = Workspace(self.base / "restored")
        shutil.copytree(self.workspace.root / "data/raw", restored.root / "data/raw")
        shutil.copytree(self.workspace.control, restored.control)
        rebuild(restored)
        acquisitions = {a["id"]:a for a in restored.acquisitions()}
        for query, title in queries.items():
            result = search(restored,query)
            self.assertEqual(result[0]["title"],title)
            self.assertEqual(result[0]["item_id"],before[query][0]["item_id"])
            self.assertEqual(result[0]["chunk_id"],before[query][0]["chunk_id"])
            acq = acquisitions[result[0]["acquisition_id"]]
            self.assertEqual(checksum_file(restored.root / acq["raw_object"]),acq["sha256"])
            self.assertEqual(result[0]["original_path"],acq["original_path"])


if __name__ == "__main__":
    unittest.main()
