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

    def test_normalize_skips_completed_acquisitions_but_rebuild_verifies_raw_data(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "note.md"
            source.write_text("trusted source\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            acquisition = workspace.acquire_file(source, kind="notes")
            normalize(workspace)
            raw_object = workspace.root / acquisition["raw_object"]
            raw_object.write_text("corrupted after normalization\n", encoding="utf-8")

            incremental = normalize(workspace)

            self.assertEqual(incremental["items"], 1)
            self.assertEqual(incremental["failures"], 0)
            with self.assertRaisesRegex(NormalizationError, "missing or corrupt"):
                rebuild(workspace)

    def test_schema_omits_redundant_record_json_and_dead_fts_triggers(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            source = base / "note.md"
            source.write_text("schema contract\n", encoding="utf-8")
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(source, kind="notes")

            normalize(workspace)

            with sqlite3.connect(workspace.database) as connection:
                acquisition_columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(acquisitions)")
                }
                chunk_triggers = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master "
                        "WHERE type = 'trigger' AND tbl_name = 'chunks'"
                    )
                }
            self.assertNotIn("record_json", acquisition_columns)
            self.assertEqual(chunk_triggers, {"chunks_ai"})

    def test_schema_upgrade_drops_legacy_record_json_column(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            workspace = Workspace(Path(temporary_directory) / "workspace")
            workspace.initialize()
            with sqlite3.connect(workspace.database) as connection:
                connection.execute(
                    """
                    CREATE TABLE acquisitions (
                        id TEXT PRIMARY KEY, acquired_at TEXT NOT NULL,
                        kind TEXT NOT NULL, original_path TEXT NOT NULL,
                        raw_object TEXT NOT NULL, sha256 TEXT NOT NULL,
                        bytes INTEGER NOT NULL, media_type TEXT NOT NULL,
                        label TEXT, record_json TEXT NOT NULL
                    )
                    """
                )
                connection.execute("PRAGMA user_version = 1")

            normalize(workspace)

            with sqlite3.connect(workspace.database) as connection:
                columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(acquisitions)")
                }
                version = connection.execute("PRAGMA user_version").fetchone()[0]
            self.assertNotIn("record_json", columns)
            self.assertEqual(version, 2)

    def test_chatgpt_export_becomes_one_item_per_conversation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            conversations = [
                {
                    "id": "conversation-123",
                    "title": "Authentication design",
                    "create_time": 1_700_000_000,
                    "current_node": "two",
                    "mapping": {
                        "one": {
                            "parent": None,
                            "message": {
                                "author": {"role": "user"},
                                "create_time": 1_700_000_001,
                                "content": {"parts": ["Should refresh tokens rotate?"]},
                            }
                        },
                        "two": {
                            "parent": "one",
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

    def test_chatgpt_active_branch_preserved(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            conversations = [
                {
                    "id": "conversation-123",
                    "title": "Authentication design",
                    "create_time": 1_700_000_000,
                    "current_node": "chosen_branch",
                    "mapping": {
                        "root_node": {
                            "parent": None,
                            "message": {
                                "author": {"role": "user"},
                                "create_time": 1_700_000_001,
                                "content": {"parts": ["Should refresh tokens rotate?"]},
                            }
                        },
                        "discarded_branch": {
                            "parent": "root_node",
                            "message": {
                                "author": {"role": "assistant"},
                                "create_time": 1_700_000_002,
                                "content": {"parts": ["No, never rotate them."]},
                            }
                        },
                        "chosen_branch": {
                            "parent": "root_node",
                            "message": {
                                "author": {"role": "assistant"},
                                "create_time": 1_700_000_003,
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
                text = connection.execute("SELECT text FROM item_revisions").fetchone()[0]
            self.assertIn("USER: Should refresh tokens rotate?", text)
            self.assertIn("ASSISTANT: Yes, rotate them after use.", text)
            self.assertNotIn("No, never rotate them.", text)

    def test_chatgpt_cycle_raises_normalization_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            conversations = [
                {
                    "id": "conversation-123",
                    "title": "Authentication design",
                    "create_time": 1_700_000_000,
                    "current_node": "two",
                    "mapping": {
                        "one": {
                            "parent": "two",
                            "message": {
                                "author": {"role": "user"},
                                "content": {"parts": ["Looping?"]},
                            }
                        },
                        "two": {
                            "parent": "one",
                            "message": {
                                "author": {"role": "assistant"},
                                "content": {"parts": ["Yes."]},
                            }
                        },
                    },
                }
            ]
            with zipfile.ZipFile(export, "w") as archive:
                archive.writestr("conversations.json", json.dumps(conversations))
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(export, kind="chatgpt")

            with self.assertRaisesRegex(NormalizationError, "cycle detected"):
                normalize(workspace)

    def test_chatgpt_invalid_nested_structure_raises_normalization_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            conversations = [
                {
                    "id": "conversation-123",
                    "title": "Auth",
                    "current_node": "one",
                    "mapping": {
                        "one": {
                            "parent": None,
                            "message": {
                                "author": [{"role": "user"}],
                                "content": {"parts": ["Hello"]},
                            }
                        }
                    }
                }
            ]
            with zipfile.ZipFile(export, "w") as archive:
                archive.writestr("conversations.json", json.dumps(conversations))
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(export, kind="chatgpt")

            with self.assertRaisesRegex(NormalizationError, "is not a dictionary"):
                normalize(workspace)

    def test_duplicate_archive_entry_path_raises_normalization_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            archive_path = base / "duplicate.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("a/b.txt", "content 1")
                archive.writestr("a\\b.txt", "content 2")
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(archive_path, kind="notes")

            with self.assertRaisesRegex(NormalizationError, "duplicate archive entry path"):
                normalize(workspace)

    def test_chatgpt_missing_current_node_raises_normalization_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            conversations = [
                {
                    "id": "conversation-123",
                    "title": "Auth",
                    "mapping": {
                        "one": {
                            "parent": None,
                            "message": {
                                "author": {"role": "user"},
                                "content": {"parts": ["Hello"]},
                            }
                        }
                    }
                }
            ]
            with zipfile.ZipFile(export, "w") as archive:
                archive.writestr("conversations.json", json.dumps(conversations))
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(export, kind="chatgpt")

            with self.assertRaisesRegex(NormalizationError, "current_node is missing"):
                normalize(workspace)

    def test_chatgpt_extreme_create_time_raises_normalization_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"
            conversations = [
                {
                    "id": "conversation-123",
                    "title": "Auth",
                    "create_time": 9_999_999_999_999,  # Very extreme timestamp
                    "current_node": "one",
                    "mapping": {
                        "one": {
                            "parent": None,
                            "message": {
                                "author": {"role": "user"},
                                "content": {"parts": ["Hello"]},
                            }
                        }
                    }
                }
            ]
            with zipfile.ZipFile(export, "w") as archive:
                archive.writestr("conversations.json", json.dumps(conversations))
            workspace = Workspace(base / "workspace")
            workspace.acquire_file(export, kind="chatgpt")

            with self.assertRaisesRegex(NormalizationError, "invalid conversation create_time"):
                normalize(workspace)

    def test_chatgpt_falsy_mapping_raises_normalization_error(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            export = base / "chatgpt.zip"

            for index, malformed_mapping in enumerate(([], "", False)):
                conversations = [
                    {
                        "id": "conversation-123",
                        "title": "Auth",
                        "mapping": malformed_mapping
                    }
                ]
                with zipfile.ZipFile(export, "w") as archive:
                    archive.writestr("conversations.json", json.dumps(conversations))

                workspace = Workspace(base / f"workspace_{index}")
                workspace.acquire_file(export, kind="chatgpt")

                with self.assertRaisesRegex(NormalizationError, "mapping must be a dictionary"):
                    normalize(workspace)


if __name__ == "__main__":
    unittest.main()
