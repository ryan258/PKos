import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CliTests(unittest.TestCase):
    def run_cli(self, project_root: Path, workspace: Path, *arguments: str):
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(project_root)
        return subprocess.run(
            [sys.executable, "-m", "pkos", "--root", str(workspace), *arguments],
            cwd=project_root,
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_end_to_end_ingest_normalize_and_search(self):
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "architecture.md"
            source.write_text("SQLite keeps the knowledge base portable.\n", encoding="utf-8")
            workspace = base / "workspace"

            initialized = self.run_cli(project_root, workspace, "--json", "init")
            ingested = self.run_cli(
                project_root, workspace, "--json", "ingest", "file", str(source), "--kind", "notes"
            )
            normalized = self.run_cli(project_root, workspace, "--json", "normalize")
            searched = self.run_cli(
                project_root, workspace, "--json", "search", "portable"
            )

            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            self.assertEqual(ingested.returncode, 0, ingested.stderr)
            self.assertEqual(normalized.returncode, 0, normalized.stderr)
            self.assertEqual(searched.returncode, 0, searched.stderr)
            self.assertEqual(json.loads(normalized.stdout)["items"], 1)
            self.assertEqual(json.loads(searched.stdout)[0]["title"], "architecture.md")

    def test_expected_errors_are_concise_and_nonzero(self):
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary_directory:
            workspace = Path(temporary_directory) / "workspace"

            result = self.run_cli(
                project_root, workspace, "ingest", "file", "does-not-exist", "--kind", "notes"
            )

            self.assertEqual(result.returncode, 2)
            self.assertIn("error:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_malformed_ledger_is_reported_without_a_traceback(self):
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary_directory:
            workspace = Path(temporary_directory) / "workspace"
            ledger = workspace / "data" / "control" / "acquisitions.jsonl"
            ledger.parent.mkdir(parents=True)
            ledger.write_text('{"id":"missing-required-fields"}\n', encoding="utf-8")

            result = self.run_cli(project_root, workspace, "status")

            self.assertEqual(result.returncode, 2)
            self.assertIn("invalid acquisition ledger line 1", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_status_reports_ledger_health(self):
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "note.md"
            source.write_text("status health\n", encoding="utf-8")
            workspace = base / "workspace"
            self.run_cli(project_root, workspace, "init")
            self.run_cli(project_root, workspace, "ingest", "file", str(source), "--kind", "notes")
            result = self.run_cli(project_root, workspace, "--json", "status")
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["ledger_exists"])
            self.assertEqual(payload["acquisitions"], 1)


if __name__ == "__main__":
    unittest.main()
