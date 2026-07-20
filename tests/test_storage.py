import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
