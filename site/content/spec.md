---
title: "Foundation Specification"
weight: 3
---

# PKOS Foundation Specification

## Objective

PKOS is a single-user, local-first knowledge system for preserving and searching
the owner's repositories, AI conversation exports, notes, and documents. The
foundation release proves a trustworthy path from immutable source acquisition
to deterministic full-text retrieval. AI enrichment, embeddings, Obsidian
rendering, and automation build on this contract later.

The primary user must be able to:

1. Acquire a file or directory without changing the source.
2. Verify exactly what was acquired and when.
3. Normalize supported text into stable, source-cited records.
4. Delete all derived state and recreate equivalent searchable records.
5. Search locally and identify the acquisition and source path behind every hit.

## Foundation Scope

Supported inputs:

- Plain-text and Markdown files, individually or inside directory snapshots.
- ChatGPT export ZIP files containing `conversations.json`.
- Generic ZIP files containing supported text files.

Deferred inputs:

- Claude-specific export parsing until a representative export fixture exists.
- GitHub account inventory and mirror snapshots until a dedicated storage volume
  is configured.
- PDF extraction, source-code-aware chunking, embeddings, AI enrichment,
  Obsidian rendering, timelines, decisions, recommendations, and automation.

## Architecture and Data Contracts

`data/raw/` is an immutable content-addressed object store. An acquisition copies
source bytes into `data/raw/objects/<sha256-prefix>/<sha256>` using exclusive
creation. Directory acquisitions first become deterministic ZIP snapshots. Raw
objects are never updated or deleted by PKOS.

`data/control/acquisitions.jsonl` is the append-only provenance ledger. Each line
records an acquisition UUID, timestamp, source kind, original path, raw object
path, SHA-256 checksum, byte count, media type, and optional label. This ledger
is backed up with raw objects and is not derived state. Ledger appends require
strict type validation, enforce a trailing newline, and fsync both the file and
the `data/control` directory descriptor. Unterminated or malformed ledgers block
new acquisitions until reviewed and repaired.

`data/control/.writer.lock` provides an advisory, fail-fast single-writer lock
using Unix `fcntl.flock` with `O_NOFOLLOW` on supported hosts. Ingest,
normalization, and rebuild acquire this lock; concurrent writers fail visibly
without blocking or racing. Search and status operations remain read-only and
lock-free.

`data/derived/pkos.db` contains disposable normalized state. Schema migrations
are versioned in code. Rebuild stages a complete replacement database in a
temporary directory inside `data/derived/` and promotes it via SQLite's
transactional backup API (`source.backup(destination)`). If validation or parsing
fails during rebuild, the previous working index remains intact and usable. If a
restored ledger reuses an indexed acquisition ID with conflicting metadata or
content, incremental normalization halts with an explicit requirement to run
`pkos rebuild`. Foundation tables are:

- `acquisitions`: imported ledger entries used for joins and validation.
- `items`: stable logical records derived from an acquisition.
- `item_acquisitions`: provenance edges between records and acquisition events.
- `item_revisions`: immutable extracted text and metadata for an item.
- `chunks`: deterministic text chunks used by retrieval.
- `chunks_fts`: an FTS5 external-content index over chunks.
- `jobs`: processing results and visible failures.

Stable item IDs are UUIDv5 values derived from the acquisition checksum plus a
native identifier or normalized archive path. Reprocessing the same raw object
cannot churn IDs. Revision checksums distinguish text changes without changing
logical identity where a source provides a durable native identifier.

The normalizer treats all source content as untrusted data. It never executes
content, follows links, expands nested archives, or writes paths supplied by an
archive. ZIP entries with absolute paths or `..` components are rejected.

## CLI Contract

```text
pkos --root PATH init
pkos --root PATH ingest file PATH [--kind KIND] [--label LABEL]
pkos --root PATH ingest directory PATH [--kind KIND] [--label LABEL]
pkos --root PATH normalize
pkos --root PATH rebuild
pkos --root PATH search QUERY [--limit N]
pkos --root PATH stats
pkos --root PATH status
```

Commands print human-readable output by default and support `--json` for stable,
machine-readable output (`status` includes `ledger_exists` alongside derived state
health). Expected user errors return exit status 2 without a
traceback. Processing failures are recorded and cause a nonzero exit.

## Tech Stack

- Python 3.9+ standard library for the foundation.
- SQLite with FTS5 for durable metadata and full-text retrieval.
- `argparse` for the CLI and `unittest` for tests.
- `uv` for packaging and reproducible developer commands.
- No network calls and no AI runtime in the foundation.

## Commands

```bash
uv run python -m unittest discover -s tests -v
uv run python -m pkos --help
uv build
```

## Project Structure

```text
pkos/              Python package and CLI
tests/             unit and integration tests
docs/              product specifications and worked demos
site/              Hugo documentation site and markdown sync script
.github/workflows/ GitHub Actions workflows (including GitHub Pages deployment)
data/raw/          immutable objects, ignored by git
data/control/      append-only provenance, ignored by git
data/derived/      disposable database and generated output, ignored by git
```

## Code Style

Use explicit domain names, typed function signatures, `pathlib.Path`, small
pure functions for parsing, and context managers for resources.

```python
def checksum_file(source_path: Path) -> str:
    """Return the lowercase SHA-256 digest of a file without modifying it."""
```

## Testing Strategy

- Unit tests cover checksums, stable IDs, safe archive paths, deterministic
  directory snapshots, parsers, and chunking.
- Integration tests use temporary real files and SQLite databases to prove
  ingest idempotence, normalization idempotence, search citations, visible
  failure handling, and rebuild equivalence.
- Recovery and concurrency tests verify writer-lock exclusion, process-exit lock
  release, refusal of symlink locks, preservation of interrupted ledgers,
  staged-rebuild resilience, and synthetic raw/control restore drills that
  reproduce citations identically without real personal data.
- CLI tests invoke `python -m pkos` in a subprocess for the critical flow.
- No test uses the network, the user's real data, or a running Ollama instance.

## Boundaries

Always:

- Preserve raw bytes and provenance before normalization.
- Use atomic writes, checksums, parameterized SQL, and bounded reads.
- Record failures visibly and run the complete test suite before commits.
- Keep derived data disposable and raw/control data independently backed up.

Ask first:

- Delete or rewrite raw/control data.
- Send source text to any network service.
- Introduce a non-regenerable binary data format.
- Ingest the full GitHub account or relocate data to a new storage volume.

Never:

- Execute acquired content or trust archive paths.
- Store secrets in source control or command output.
- Claim successful ingestion after silently skipping an error.
- Make generated AI statements indistinguishable from source-authored text.

## Success Criteria

- Ingesting identical content twice creates one raw object and two provenance
  events, preserving the fact that two acquisition attempts occurred.
- Normalizing twice produces the same item, revision, and chunk identifiers.
- Search returns matching snippets with acquisition IDs and original paths.
- A rebuild recreates the same normalized record counts and identifiers from
  only `data/raw/` and `data/control/`.
- Unsafe ZIP paths and unsupported/corrupt inputs fail visibly.
- The complete test suite and package build pass on Python 3.9+.

## Milestones

1. Foundation package, configuration, schema, and provenance contracts.
2. Immutable file/directory acquisition and manifest validation.
3. Deterministic text and ChatGPT normalization with job reporting.
4. FTS5 search, stats, status, rebuild, and end-to-end CLI verification.
5. Storage-volume setup and bounded GitHub inventory pilot.
6. Retrieval evaluation set, source-aware expansion, and only then embeddings.

## Open Questions

- Which external or expanded internal volume will hold the long-term corpus?
- Which GitHub repositories merit full source/history indexing versus metadata?
- Which Claude export variants must be supported by fixtures?
- What recovery-point objective should backups meet?

These questions do not block the foundation because it uses small fixtures and
does not initiate bulk acquisition.
