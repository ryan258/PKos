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


if __name__ == "__main__":
    unittest.main()
