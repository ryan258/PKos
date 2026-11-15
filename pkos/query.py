"""Read-only workspace search and reporting."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

from .storage import Workspace


class QueryError(ValueError):
    """Raised when a read operation cannot be completed."""


def _connection(workspace: Workspace) -> sqlite3.Connection:
    if not workspace.database.is_file():
        raise QueryError("knowledge database does not exist; run 'pkos normalize' first")
    connection = sqlite3.connect(
        f"file:{workspace.database}?mode=ro", uri=True
    )
    connection.row_factory = sqlite3.Row
    return connection


def _match_expression(query: str) -> str:
    # Word extraction removes FTS operators and quoting syntax before MATCH.
    tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    if not tokens:
        raise QueryError("search query must contain at least one word")
    return " AND ".join(f'"{token}"' for token in tokens)


def search(workspace: Workspace, query: str, *, limit: int = 10) -> List[Dict[str, Any]]:
    """Return ranked FTS results with enough provenance to inspect the source."""
    if limit < 1 or limit > 100:
        raise QueryError("search limit must be between 1 and 100")
    expression = _match_expression(query)
    connection = _connection(workspace)
    try:
        rows = connection.execute(
            """
            SELECT
                i.id AS item_id,
                i.title,
                i.kind,
                i.original_path,
                (
                    SELECT a.id FROM item_acquisitions ia
                    JOIN acquisitions a ON a.id = ia.acquisition_id
                    WHERE ia.item_id = i.id
                    ORDER BY a.acquired_at, a.id LIMIT 1
                ) AS acquisition_id,
                c.id AS chunk_id,
                snippet(chunks_fts, 0, '[', ']', ' … ', 18) AS snippet,
                bm25(chunks_fts) AS score
            FROM chunks_fts
            JOIN chunks c ON c.rowid = chunks_fts.rowid
            JOIN item_revisions r ON r.id = c.revision_id
            JOIN items i ON i.id = r.item_id
            WHERE chunks_fts MATCH ?
            ORDER BY score, i.title, c.ordinal
            LIMIT ?
            """,
            (expression, limit),
        ).fetchall()
        return [dict(row) for row in rows]
    except sqlite3.OperationalError as error:
        raise QueryError(f"search failed: {error}") from error
    finally:
        connection.close()


def stats(workspace: Workspace) -> Dict[str, Any]:
    """Return normalized record counts, including counts by source kind."""
    connection = _connection(workspace)
    try:
        counts = connection.execute(
            """
            SELECT
                (SELECT count(*) FROM acquisitions) AS acquisitions,
                (SELECT count(*) FROM items) AS items,
                (SELECT count(*) FROM item_revisions) AS revisions,
                (SELECT count(*) FROM chunks) AS chunks
            """
        ).fetchone()
        by_kind = connection.execute(
            "SELECT kind, count(*) AS count FROM items GROUP BY kind ORDER BY kind"
        ).fetchall()
        result = dict(counts)
        result["by_kind"] = {row["kind"]: row["count"] for row in by_kind}
        return result
    finally:
        connection.close()


def status(workspace: Workspace) -> Dict[str, Any]:
    """Report acquisition and processing health without creating derived state."""
    acquisitions = workspace.acquisitions()
    result: Dict[str, Any] = {
        "root": str(workspace.root),
        "ledger_exists": workspace.ledger.is_file(),
        "database_exists": workspace.database.is_file(),
        "acquisitions": len(acquisitions),
        "last_acquired_at": acquisitions[-1]["acquired_at"] if acquisitions else None,
        "completed_jobs": 0,
        "failed_jobs": 0,
    }
    if not workspace.database.is_file():
        return result
    connection = _connection(workspace)
    try:
        for row in connection.execute(
            "SELECT status, count(*) AS count FROM jobs GROUP BY status"
        ):
            result[f'{row["status"]}_jobs'] = row["count"]
    finally:
        connection.close()
    return result
