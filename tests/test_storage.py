import json
import errno
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkos.jsonutil import canonical_json
from pkos.storage import AcquisitionError, Workspace


class WorkspaceAcquisitionTests(unittest.TestCase):
    def test_identical_files_share_raw_object_but_record_each_acquisition(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "source.md"
            source.write_text("durable knowledge\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")

            first = workspace.acquire_file(source, kind="notes")
            second = workspace.acquire_file(source, kind="notes")

            self.assertEqual(first["sha256"], second["sha256"])
            self.assertEqual(first["raw_object"], second["raw_object"])
            self.assertNotEqual(first["id"], second["id"])
            raw_files = [path for path in workspace.raw_objects.rglob("*") if path.is_file()]
            self.assertEqual(len(raw_files), 1)
            self.assertEqual(raw_files[0].read_bytes(), source.read_bytes())
            self.assertEqual(len(workspace.acquisitions()), 2)

    def test_manifest_is_append_only_json_lines_with_relative_object_paths(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "notes.txt"
            source.write_text("one\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")

            acquisition = workspace.acquire_file(source, kind="notes", label="journal")

            lines = workspace.ledger.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertEqual(record, acquisition)
            self.assertEqual(lines[0], canonical_json(acquisition))
            self.assertEqual(record["label"], "journal")
            self.assertFalse(Path(record["raw_object"]).is_absolute())

    def test_directory_snapshots_are_deterministic(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "notes"
            source.mkdir()
            (source / "b.md").write_text("second\n", encoding="utf-8")
            (source / "a.md").write_text("first\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")

            first = workspace.acquire_directory(source, kind="notes")
            second = workspace.acquire_directory(source, kind="notes")

            self.assertEqual(first["sha256"], second["sha256"])
            self.assertEqual(first["raw_object"], second["raw_object"])

    def test_directory_snapshot_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "notes"
            source.mkdir()
            target = source / "target.md"
            target.write_text("target\n", encoding="utf-8")
            (source / "alias.md").symlink_to(target)
            workspace = Workspace(base / "workspace")

            with self.assertRaisesRegex(AcquisitionError, "symbolic link"):
                workspace.acquire_directory(source, kind="notes")

    def test_interrupted_copy_never_leaves_a_partial_raw_object(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "source.md"
            source.write_text("must be copied atomically\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")

            with patch("pkos.storage.shutil.copyfileobj", side_effect=OSError("interrupted")):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    workspace.acquire_file(source, kind="notes")

            raw_files = [path for path in workspace.raw_objects.rglob("*") if path.is_file()]
            self.assertEqual(raw_files, [])
            self.assertEqual(workspace.acquisitions(), [])

    def test_directory_swap_to_symlink_is_rejected_during_write(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "notes"
            source.mkdir()
            victim = source / "note.md"
            victim.write_text("safe content\n", encoding="utf-8")
            outside = base / "outside.md"
            outside.write_text("must not be archived\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            original_writer = Workspace._write_directory_zip

            def swap_before_write(directory, destination):
                victim.unlink()
                victim.symlink_to(outside)
                return original_writer(directory, destination)

            with patch.object(Workspace, "_write_directory_zip", side_effect=swap_before_write):
                with self.assertRaisesRegex(AcquisitionError, "symbolic link"):
                    workspace.acquire_directory(source, kind="notes")

    def test_directory_snapshot_streams_files_instead_of_buffering_them(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "notes"
            source.mkdir()
            (source / "note.md").write_text("stream me\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")

            with patch.object(Path, "read_bytes", side_effect=AssertionError("buffered read")):
                acquisition = workspace.acquire_directory(source, kind="notes")

            self.assertEqual(acquisition["media_type"], "application/zip")

    def test_acquisition_falls_back_when_hardlinks_are_unavailable(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "note.md"
            source.write_text("portable storage\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")

            with patch("pkos.storage.os.link", side_effect=OSError(errno.EPERM, "no links")):
                acquisition = workspace.acquire_file(source, kind="notes")

            raw_object = workspace.root / acquisition["raw_object"]
            self.assertEqual(raw_object.read_text(encoding="utf-8"), "portable storage\n")

    def test_directory_snapshot_rejects_overlapping_paths(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            workspace_path = base / "workspace"
            workspace = Workspace(workspace_path)
            workspace.initialize()

            # Case 1: source is parent of control directory (the workspace itself)
            with self.assertRaisesRegex(AcquisitionError, "contains the workspace control path"):
                workspace.acquire_directory(workspace_path, kind="notes")

            # Case 2: source is control directory itself
            with self.assertRaisesRegex(AcquisitionError, "contains the workspace control path"):
                workspace.acquire_directory(workspace.control, kind="notes")

            # Case 3: source is a safe directory nested under the workspace
            sub_dir = workspace_path / "imports" / "notes"
            sub_dir.mkdir(parents=True)
            (sub_dir / "note.md").write_text("safe import\n", encoding="utf-8")
            acquisition = workspace.acquire_directory(sub_dir, kind="notes")
            self.assertEqual(acquisition["media_type"], "application/zip")

    def test_reject_duplicate_acquisition_ids(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            workspace = Workspace(base / "workspace")
            workspace.initialize()

            common_id = "b18c5ab2-c1a5-4292-a9a6-43f6e655b60d"
            record1 = {
                "id": common_id,
                "acquired_at": "2026-07-20T01:00:00Z",
                "kind": "notes",
                "original_path": "/path/to/one.md",
                "raw_object": "data/raw/objects/11/1111111111111111111111111111111111111111111111111111111111111111",
                "sha256": "1111111111111111111111111111111111111111111111111111111111111111",
                "bytes": 10,
                "media_type": "text/markdown",
            }
            record2 = {
                "id": common_id,
                "acquired_at": "2026-07-20T01:05:00Z",
                "kind": "notes",
                "original_path": "/path/to/two.md",
                "raw_object": "data/raw/objects/22/2222222222222222222222222222222222222222222222222222222222222222",
                "sha256": "2222222222222222222222222222222222222222222222222222222222222222",
                "bytes": 20,
                "media_type": "text/markdown",
            }

            # Write both to the ledger
            with workspace.ledger.open("w", encoding="utf-8") as f:
                f.write(json.dumps(record1) + "\n")
                f.write(json.dumps(record2) + "\n")

            with self.assertRaisesRegex(AcquisitionError, "duplicate acquisition ID"):
                workspace.acquisitions()

            # Write identical duplicates to the ledger
            with workspace.ledger.open("w", encoding="utf-8") as f:
                f.write(json.dumps(record1) + "\n")
                f.write(json.dumps(record1) + "\n")

            with self.assertRaisesRegex(AcquisitionError, "duplicate acquisition ID"):
                workspace.acquisitions()


if __name__ == "__main__":
    unittest.main()
