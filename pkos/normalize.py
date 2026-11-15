"""Deterministic normalization from immutable acquisitions into SQLite."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import stat
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional

from .jsonutil import canonical_json
from .storage import Workspace, checksum_file


MAX_ARCHIVE_ENTRY_BYTES = 50 * 1024 * 1024
MAX_ARCHIVE_TOTAL_BYTES = 250 * 1024 * 1024
TEXT_SUFFIXES = {".md", ".txt", ".rst", ".json"}


class NormalizationError(ValueError):
    """Raised when an acquisition cannot be normalized safely."""


def _stable_uuid(*parts: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, ":".join(("pkos", *parts))))


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS acquisitions (
            id TEXT PRIMARY KEY,
            acquired_at TEXT NOT NULL,
            kind TEXT NOT NULL,
            original_path TEXT NOT NULL,
            raw_object TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            bytes INTEGER NOT NULL,
            media_type TEXT NOT NULL,
            label TEXT
        );
        CREATE INDEX IF NOT EXISTS acquisitions_sha256 ON acquisitions(sha256);

        CREATE TABLE IF NOT EXISTS items (
            id TEXT PRIMARY KEY,
            source_checksum TEXT NOT NULL,
            native_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT,
            original_path TEXT NOT NULL,
            UNIQUE(source_checksum, native_id)
        );
        CREATE TABLE IF NOT EXISTS item_revisions (
            id TEXT PRIMARY KEY,
            item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            content_checksum TEXT NOT NULL,
            text TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            UNIQUE(item_id, content_checksum)
        );
        CREATE TABLE IF NOT EXISTS item_acquisitions (
            item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            acquisition_id TEXT NOT NULL REFERENCES acquisitions(id),
            PRIMARY KEY(item_id, acquisition_id)
        );
        CREATE TABLE IF NOT EXISTS chunks (
            id TEXT UNIQUE NOT NULL,
            revision_id TEXT NOT NULL REFERENCES item_revisions(id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL,
            start_char INTEGER NOT NULL,
            end_char INTEGER NOT NULL,
            text TEXT NOT NULL,
            UNIQUE(revision_id, ordinal)
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            text, content='chunks', content_rowid='rowid', tokenize='unicode61'
        );
        CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
            INSERT INTO chunks_fts(rowid, text) VALUES (new.rowid, new.text);
        END;
        DROP TRIGGER IF EXISTS chunks_ad;
        DROP TRIGGER IF EXISTS chunks_au;
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            acquisition_id TEXT NOT NULL REFERENCES acquisitions(id),
            operation TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('completed', 'failed')),
            error TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(acquisition_id, operation)
        );
        """
    )
    acquisition_columns = {
        row[1] for row in connection.execute("PRAGMA table_info(acquisitions)")
    }
    if "record_json" in acquisition_columns:
        connection.execute("ALTER TABLE acquisitions DROP COLUMN record_json")
    connection.execute("PRAGMA user_version = 2")


def _connect(workspace: Workspace) -> sqlite3.Connection:
    workspace.initialize()
    connection = sqlite3.connect(workspace.database)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    _create_schema(connection)
    return connection


def _sync_acquisitions(
    connection: sqlite3.Connection, acquisitions: Iterable[Dict[str, Any]]
) -> None:
    for acquisition in acquisitions:
        values = (
            acquisition["id"],
            acquisition["acquired_at"],
            acquisition["kind"],
            acquisition["original_path"],
            acquisition["raw_object"],
            acquisition["sha256"],
            acquisition["bytes"],
            acquisition["media_type"],
            acquisition.get("label"),
        )
        indexed = connection.execute(
            "SELECT id, acquired_at, kind, original_path, raw_object, sha256, "
            "bytes, media_type, label FROM acquisitions WHERE id = ?",
            (acquisition["id"],),
        ).fetchone()
        if indexed is not None and indexed != values:
            raise NormalizationError(
                f"acquisition {acquisition['id']} conflicts with indexed acquisition; "
                "review restored raw/control, then run 'pkos rebuild'"
            )
        connection.execute(
            """
            INSERT OR IGNORE INTO acquisitions
            (id, acquired_at, kind, original_path, raw_object, sha256, bytes,
             media_type, label)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            values,
        )


def _safe_archive_name(info: zipfile.ZipInfo) -> str:
    normalized = info.filename.replace("\\", "/")
    path = PurePosixPath(normalized)
    mode = info.external_attr >> 16
    if (
        not normalized
        or normalized.startswith("/")
        or ".." in path.parts
        or (path.parts and ":" in path.parts[0])
        or stat.S_ISLNK(mode)
    ):
        raise NormalizationError(f"unsafe archive path: {info.filename}")
    return path.as_posix()


def _validated_archive_entries(archive: zipfile.ZipFile) -> Dict[str, zipfile.ZipInfo]:
    entries: Dict[str, zipfile.ZipInfo] = {}
    total_bytes = 0
    for info in archive.infolist():
        name = _safe_archive_name(info)
        if info.is_dir():
            continue
        if info.file_size > MAX_ARCHIVE_ENTRY_BYTES:
            raise NormalizationError(f"archive entry is too large: {name}")
        total_bytes += info.file_size
        if total_bytes > MAX_ARCHIVE_TOTAL_BYTES:
            raise NormalizationError("archive expands beyond the configured size limit")
        if name in entries:
            raise NormalizationError(f"duplicate archive entry path: {name}")
        entries[name] = info
    return entries


def _message_text(message: Dict[str, Any]) -> Optional[str]:
    author = message.get("author") or {}
    role = str(author.get("role") or "unknown").upper()
    content = message.get("content") or {}
    parts = content.get("parts") or []
    rendered: List[str] = []
    for part in parts:
        if isinstance(part, str):
            rendered.append(part)
        elif part is not None:
            rendered.append(json.dumps(part, sort_keys=True, ensure_ascii=False))
    body = "\n".join(value for value in rendered if value.strip()).strip()
    return f"{role}: {body}" if body else None


def _chatgpt_records(
    archive: zipfile.ZipFile, entry: zipfile.ZipInfo, acquisition: Dict[str, Any]
) -> List[Dict[str, Any]]:
    try:
        conversations = json.loads(archive.read(entry).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise NormalizationError(f"invalid ChatGPT conversations.json: {error}") from error
    if not isinstance(conversations, list):
        raise NormalizationError("ChatGPT conversations.json must contain a list")
    records: List[Dict[str, Any]] = []
    for index, conversation in enumerate(conversations):
        if not isinstance(conversation, dict):
            raise NormalizationError(f"ChatGPT conversation {index} is not an object")
        native_id = str(conversation.get("id") or f"conversation-{index}")
        title = str(conversation.get("title") or "Untitled conversation")
        messages = []
        mapping = conversation.get("mapping")
        if mapping is None:
            mapping = {}
        if not isinstance(mapping, dict):
            raise NormalizationError(f"ChatGPT conversation {index} mapping must be a dictionary")

        current_node_id = conversation.get("current_node")
        if current_node_id is None and mapping:
            raise NormalizationError(f"ChatGPT conversation {index} mapping is non-empty but current_node is missing")

        path_nodes = []
        visited = set()
        node_id = current_node_id
        while node_id is not None:
            if not isinstance(node_id, str):
                raise NormalizationError(f"invalid node ID in conversation {index}: {node_id}")
            if node_id in visited:
                raise NormalizationError(f"cycle detected in conversation {index} mapping at node {node_id}")
            if node_id not in mapping:
                raise NormalizationError(f"missing node {node_id} in conversation {index} mapping")

            node = mapping[node_id]
            if not isinstance(node, dict):
                raise NormalizationError(f"node {node_id} in conversation {index} mapping is not a dictionary")

            parent = node.get("parent")
            if parent is not None and not isinstance(parent, str):
                raise NormalizationError(f"invalid parent ID in node {node_id} in conversation {index}: {parent}")

            message = node.get("message")
            if message is not None:
                if not isinstance(message, dict):
                    raise NormalizationError(f"message in node {node_id} in conversation {index} is not a dictionary")
                author = message.get("author")
                if author is not None and not isinstance(author, dict):
                    raise NormalizationError(f"author in node {node_id} in conversation {index} is not a dictionary")
                content = message.get("content")
                if content is not None and not isinstance(content, dict):
                    raise NormalizationError(f"content in node {node_id} in conversation {index} is not a dictionary")
                if isinstance(content, dict):
                    parts = content.get("parts")
                    if parts is not None and not isinstance(parts, list):
                        raise NormalizationError(f"parts in node {node_id} in conversation {index} is not a list")

            visited.add(node_id)
            path_nodes.append(node)
            node_id = parent

        path_nodes.reverse()
        for node in path_nodes:
            message = node.get("message")
            if isinstance(message, dict):
                rendered = _message_text(message)
                if rendered:
                    messages.append(rendered)

        created_at = conversation.get("create_time")
        if isinstance(created_at, (int, float)):
            try:
                created_at = datetime.fromtimestamp(created_at, timezone.utc).isoformat()
            except (OverflowError, ValueError, OSError) as error:
                raise NormalizationError(f"invalid conversation create_time in conversation {index}: {error}") from error
        else:
            created_at = None
        records.append(
            {
                "native_id": native_id,
                "title": title,
                "created_at": created_at,
                "original_path": f'{acquisition["original_path"]}::{entry.filename}#{native_id}',
                "text": f"# {title}\n\n" + "\n\n".join(messages),
                "metadata": {"format": "chatgpt", "message_count": len(messages)},
            }
        )
    return records


def _archive_records(raw_path: Path, acquisition: Dict[str, Any]) -> List[Dict[str, Any]]:
    try:
        with zipfile.ZipFile(raw_path) as archive:
            entries = _validated_archive_entries(archive)
            if acquisition["kind"] == "chatgpt":
                chatgpt_entries = [
                    info
                    for name, info in entries.items()
                    if PurePosixPath(name).name == "conversations.json"
                ]
                if not chatgpt_entries:
                    raise NormalizationError(
                        "ChatGPT export does not contain conversations.json"
                    )
                if len(chatgpt_entries) > 1:
                    raise NormalizationError(
                        "ChatGPT export contains multiple conversations.json files"
                    )
                return _chatgpt_records(archive, chatgpt_entries[0], acquisition)
            records = []
            for name, info in sorted(entries.items()):
                if Path(name).suffix.lower() not in TEXT_SUFFIXES:
                    continue
                try:
                    text = archive.read(info).decode("utf-8")
                except UnicodeDecodeError as error:
                    raise NormalizationError(f"archive text is not UTF-8: {name}") from error
                records.append(
                    {
                        "native_id": name,
                        "title": Path(name).name,
                        "created_at": None,
                        "original_path": f'{acquisition["original_path"]}::{name}',
                        "text": text,
                        "metadata": {"format": "archive-text", "archive_path": name},
                    }
                )
            if not records:
                raise NormalizationError("archive contains no supported text entries")
            return records
    except zipfile.BadZipFile as error:
        raise NormalizationError(f"invalid ZIP archive: {error}") from error


def _records_for(workspace: Workspace, acquisition: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw_path = workspace.root / acquisition["raw_object"]
    if not raw_path.is_file() or checksum_file(raw_path) != acquisition["sha256"]:
        raise NormalizationError(f"raw object is missing or corrupt: {acquisition['sha256']}")
    if acquisition["media_type"] == "application/zip" or zipfile.is_zipfile(raw_path):
        return _archive_records(raw_path, acquisition)
    suffix = Path(acquisition["original_path"]).suffix.lower()
    if acquisition["media_type"].startswith("text/") or suffix in TEXT_SUFFIXES:
        try:
            text = raw_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise NormalizationError("source text is not UTF-8") from error
        return [
            {
                "native_id": acquisition["original_path"],
                "title": acquisition.get("label") or Path(acquisition["original_path"]).name,
                "created_at": None,
                "original_path": acquisition["original_path"],
                "text": text,
                "metadata": {"format": "plain-text"},
            }
        ]
    raise NormalizationError(
        f"unsupported source media type: {acquisition['media_type']}"
    )


def _chunks(text: str, maximum: int = 1500, overlap: int = 200) -> Iterable[Dict[str, Any]]:
    if not text:
        return
    start = 0
    ordinal = 0
    while start < len(text):
        end = min(start + maximum, len(text))
        yield {"ordinal": ordinal, "start": start, "end": end, "text": text[start:end]}
        if end == len(text):
            break
        start = end - overlap
        ordinal += 1


def _store_record(
    connection: sqlite3.Connection,
    acquisition: Dict[str, Any],
    record: Dict[str, Any],
) -> None:
    item_id = _stable_uuid("item", acquisition["sha256"], record["native_id"])
    content_checksum = hashlib.sha256(record["text"].encode("utf-8")).hexdigest()
    revision_id = _stable_uuid("revision", item_id, content_checksum)
    connection.execute(
        """
        INSERT OR IGNORE INTO items
        (id, source_checksum, native_id, kind, title, created_at, original_path)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            item_id,
            acquisition["sha256"],
            record["native_id"],
            acquisition["kind"],
            record["title"],
            record["created_at"],
            record["original_path"],
        ),
    )
    connection.execute(
        "INSERT OR IGNORE INTO item_acquisitions (item_id, acquisition_id) VALUES (?, ?)",
        (item_id, acquisition["id"]),
    )
    connection.execute(
        """
        INSERT OR IGNORE INTO item_revisions
        (id, item_id, content_checksum, text, metadata_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            revision_id,
            item_id,
            content_checksum,
            record["text"],
            canonical_json(record["metadata"]),
        ),
    )
    for chunk in _chunks(record["text"]):
        chunk_id = _stable_uuid("chunk", revision_id, str(chunk["ordinal"]))
        connection.execute(
            """
            INSERT OR IGNORE INTO chunks
            (id, revision_id, ordinal, start_char, end_char, text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                chunk_id,
                revision_id,
                chunk["ordinal"],
                chunk["start"],
                chunk["end"],
                chunk["text"],
            ),
        )


def _record_job(
    connection: sqlite3.Connection,
    acquisition_id: str,
    status: str,
    error: Optional[str] = None,
) -> None:
    job_id = _stable_uuid("job", "normalize", acquisition_id)
    connection.execute(
        """
        INSERT INTO jobs (id, acquisition_id, operation, status, error, updated_at)
        VALUES (?, ?, 'normalize', ?, ?, ?)
        ON CONFLICT(acquisition_id, operation) DO UPDATE SET
            status=excluded.status, error=excluded.error, updated_at=excluded.updated_at
        """,
        (job_id, acquisition_id, status, error, datetime.now(timezone.utc).isoformat()),
    )


def normalize(workspace: Workspace) -> Dict[str, int]:
    """Normalize acquisitions without completed jobs, recording failures."""
    with workspace.writer_lock():
        return _normalize_unlocked(workspace)


def _normalize_unlocked(workspace: Workspace) -> Dict[str, int]:
    acquisitions = workspace.acquisitions()
    connection = _connect(workspace)
    failures: List[str] = []
    try:
        with connection:
            _sync_acquisitions(connection, acquisitions)
        completed_acquisitions = {
            row[0]
            for row in connection.execute(
                "SELECT acquisition_id FROM jobs WHERE operation = 'normalize' "
                "AND status = 'completed'"
            )
        }
        for acquisition in acquisitions:
            if acquisition["id"] in completed_acquisitions:
                continue
            try:
                records = _records_for(workspace, acquisition)
                with connection:
                    for record in records:
                        _store_record(connection, acquisition, record)
                    _record_job(connection, acquisition["id"], "completed")
            except (KeyError, OSError, NormalizationError, sqlite3.Error) as error:
                message = str(error)
                with connection:
                    _record_job(connection, acquisition["id"], "failed", message)
                failures.append(message)
        counts = {
            "acquisitions": connection.execute("SELECT count(*) FROM acquisitions").fetchone()[0],
            "items": connection.execute("SELECT count(*) FROM items").fetchone()[0],
            "revisions": connection.execute("SELECT count(*) FROM item_revisions").fetchone()[0],
            "chunks": connection.execute("SELECT count(*) FROM chunks").fetchone()[0],
            "failures": connection.execute(
                "SELECT count(*) FROM jobs WHERE status = 'failed'"
            ).fetchone()[0],
        }
    finally:
        connection.close()
    if failures:
        raise NormalizationError("; ".join(failures))
    return counts


def rebuild(workspace: Workspace) -> Dict[str, int]:
    """Build separately, then replace derived contents through SQLite backup.

    A malformed ledger, corrupt raw object or interrupted staging build leaves
    the last usable index untouched. SQLite's backup transaction coordinates
    promotion with any read-only connections; raw/control are never rewritten.
    """
    with workspace.writer_lock():
        with tempfile.TemporaryDirectory(prefix=".pkos-rebuild-", dir=workspace.derived) as temporary:
            staged = Workspace(workspace.root)
            staged.database = Path(temporary) / "pkos.db"
            counts = _normalize_unlocked(staged)
            source = sqlite3.connect(staged.database)
            destination = sqlite3.connect(workspace.database)
            try:
                source.backup(destination)
                destination.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                destination.close()
                source.close()
            for sidecar in (
                Path(str(workspace.database) + "-wal"),
                Path(str(workspace.database) + "-shm"),
            ):
                sidecar.unlink(missing_ok=True)
            return counts
