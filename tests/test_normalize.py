import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from pkos.normalize import NormalizationError, normalize, rebuild
from pkos.storage import Workspace


class NormalizationTests(unittest.TestCase):
    def test_plain_text_normalization_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "decision.md"
            source.write_text("# Decision\n\nUse SQLite for local search.\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(source, kind="notes")

            first = normalize(workspace)
            second = normalize(workspace)

            self.assertEqual(first["items"], 1)
            self.assertEqual(second["items"], 1)
            with sqlite3.connect(workspace.database) as connection:
                counts = connection.execute(
                    "SELECT (SELECT count(*) FROM items), "
                    "(SELECT count(*) FROM item_revisions), "
                    "(SELECT count(*) FROM chunks)"
                ).fetchone()
                item = connection.execute(
                    "SELECT title, kind, original_path FROM items"
                ).fetchone()
            self.assertEqual(counts, (1, 1, 1))
            self.assertEqual(item, ("decision.md", "notes", str(source.resolve())))

    def test_chatgpt_export_becomes_one_item_per_conversation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            conversations = [
                {
                    "id": "conversation-123",
                    "title": "Authentication design",
                    "create_time": 1_700_000_000,
                    "mapping": {
                        "one": {
                            "message": {
                                "author": {"role": "user"},
                                "create_time": 1_700_000_001,
                                "content": {"parts": ["Should refresh tokens rotate?"]},
                            }
                        },
                        "two": {
                            "message": {
                                "author": {"role": "assistant"},
                                "create_time": 1_700_000_002,
                                "content": {"parts": ["Yes, rotate them after use."]},
                            }
                        },
                    },
                }
            ]
            with zipfile.ZipFile(export, "w") as archive:
                archive.writestr("conversations.json", json.dumps(conversations))
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(export, kind="chatgpt")

            normalize(workspace)

            with sqlite3.connect(workspace.database) as connection:
                item = connection.execute(
                    "SELECT native_id, title FROM items"
                ).fetchone()
                text = connection.execute("SELECT text FROM item_revisions").fetchone()[0]
            self.assertEqual(item, ("conversation-123", "Authentication design"))
            self.assertIn("USER: Should refresh tokens rotate?", text)
            self.assertIn("ASSISTANT: Yes, rotate them after use.", text)

    def test_chatgpt_export_finds_nested_conversations_file(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            conversations = [{"id": "nested-123", "title": "Nested export", "mapping": {}}]
            with zipfile.ZipFile(export, "w") as archive:
                archive.writestr("export/conversations.json", json.dumps(conversations))
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(export, kind="chatgpt")

            normalize(workspace)

            with sqlite3.connect(workspace.database) as connection:
                item = connection.execute("SELECT native_id, title FROM items").fetchone()
            self.assertEqual(item, ("nested-123", "Nested export"))

    def test_chatgpt_export_without_conversations_fails_visibly(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            with zipfile.ZipFile(export, "w") as archive:
                archive.writestr("user.json", '{"name":"Example"}')
                archive.writestr("chat.html", "<p>Not canonical conversation data</p>")
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(export, kind="chatgpt")

            with self.assertRaisesRegex(
                NormalizationError, "does not contain conversations.json"
            ):
                normalize(workspace)

            with sqlite3.connect(workspace.database) as connection:
                item_count = connection.execute("SELECT count(*) FROM items").fetchone()[0]
            self.assertEqual(item_count, 0)

    def test_unsafe_archive_path_fails_visibly(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            archive_path = base / "unsafe.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../outside.md", "must not escape")
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(archive_path, kind="notes")

            with self.assertRaisesRegex(NormalizationError, "unsafe archive path"):
                normalize(workspace)

            with sqlite3.connect(workspace.database) as connection:
                job = connection.execute("SELECT status, error FROM jobs").fetchone()
            self.assertEqual(job[0], "failed")
            self.assertIn("unsafe archive path", job[1])

    def test_rebuild_recreates_stable_identifiers(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "idea.txt"
            source.write_text("Combine the forgotten prototypes.\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(source, kind="notes")
            normalize(workspace)
            with sqlite3.connect(workspace.database) as connection:
                before = connection.execute(
                    "SELECT i.id, r.id, c.id FROM items i "
                    "JOIN item_revisions r ON r.item_id = i.id "
                    "JOIN chunks c ON c.revision_id = r.id"
                ).fetchone()
                connection.execute("CREATE TABLE disposable_junk (value TEXT)")

            rebuilt = rebuild(workspace)

            with sqlite3.connect(workspace.database) as connection:
                after = connection.execute(
                    "SELECT i.id, r.id, c.id FROM items i "
                    "JOIN item_revisions r ON r.item_id = i.id "
                    "JOIN chunks c ON c.revision_id = r.id"
                ).fetchone()
                junk_exists = connection.execute(
                    "SELECT count(*) FROM sqlite_master WHERE name = 'disposable_junk'"
                ).fetchone()[0]
            self.assertEqual(rebuilt["items"], 1)
            self.assertEqual(before, after)
            self.assertEqual(junk_exists, 0)


if __name__ == "__main__":
    unittest.main()
