import tempfile
import unittest
from pathlib import Path

from pkos.normalize import normalize
from pkos.query import search, stats, status
from pkos.storage import Workspace


class QueryTests(unittest.TestCase):
    def test_search_returns_source_cited_results(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            auth_note = base / "authentication.md"
            auth_note.write_text("Rotate refresh tokens after every use.\n", encoding="utf-8")
            garden_note = base / "garden.md"
            garden_note.write_text("Plant tomatoes after the final frost.\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            acquisition = workspace.acquire_file(auth_note, kind="notes")
            workspace.acquire_file(garden_note, kind="notes")
            normalize(workspace)

            results = search(workspace, "refresh tokens", limit=5)

            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["title"], "authentication.md")
            self.assertEqual(results[0]["original_path"], str(auth_note.resolve()))
            self.assertEqual(results[0]["acquisition_id"], acquisition["id"])
            self.assertIn("[refresh]", results[0]["snippet"].lower())

    def test_search_strips_fts_punctuation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "query.md"
            source.write_text("Use SQLite FTS5 for local retrieval.\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(source, kind="notes")
            normalize(workspace)

            results = search(workspace, 'SQLite () ""', limit=5)

            self.assertEqual(results[0]["title"], "query.md")

    def test_search_requires_every_query_term(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            workspace = Workspace(base / "workspace")
            for name, text in (
                ("authentication.md", "Authentication requires careful review.\n"),
                ("design.md", "Design documents explain tradeoffs.\n"),
                ("both.md", "Authentication design uses rotating tokens.\n"),
            ):
                source = base / name
                source.write_text(text, encoding="utf-8")
                workspace.acquire_file(source, kind="notes")
            normalize(workspace)

            results = search(workspace, "authentication design", limit=5)

            self.assertEqual([result["title"] for result in results], ["both.md"])

    def test_stats_and_status_report_real_workspace_state(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "note.txt"
            source.write_text("one item\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(source, kind="notes")
            normalize(workspace)

            workspace_stats = stats(workspace)
            workspace_status = status(workspace)

            self.assertEqual(workspace_stats["items"], 1)
            self.assertEqual(workspace_stats["by_kind"], {"notes": 1})
            self.assertTrue(workspace_status["ledger_exists"])
            self.assertTrue(workspace_status["database_exists"])
            self.assertEqual(workspace_status["acquisitions"], 1)
            self.assertEqual(workspace_status["failed_jobs"], 0)

    def test_identical_text_at_different_paths_keeps_distinct_provenance(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            first_source = base / "first.md"
            second_source = base / "second.md"
            first_source.write_text("A shared retrieval phrase.\n", encoding="utf-8")
            second_source.write_text("A shared retrieval phrase.\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            first_acquisition = workspace.acquire_file(first_source, kind="notes")
            second_acquisition = workspace.acquire_file(second_source, kind="notes")
            normalize(workspace)

            results = search(workspace, "shared retrieval phrase", limit=5)

            citations = {
                result["original_path"]: result["acquisition_id"] for result in results
            }
            self.assertEqual(
                citations,
                {
                    str(first_source.resolve()): first_acquisition["id"],
                    str(second_source.resolve()): second_acquisition["id"],
                },
            )


if __name__ == "__main__":
    unittest.main()
