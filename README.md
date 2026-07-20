# PKOS — Personal Knowledge Operating System

PKOS is a local-first system for preserving and searching the work you have
created across notes, documents, source repositories, and AI conversations.
Its first working release focuses on trust: immutable source acquisitions,
durable provenance, deterministic normalization, and cited local search.

The project is usable today as a Python CLI. AI enrichment, embeddings,
Obsidian rendering, and large-scale GitHub ingestion remain deliberate later
milestones rather than simulated features.

## What Works

- Content-addressed immutable storage for files.
- Deterministic ZIP snapshots of directories.
- Append-only JSON Lines acquisition ledger.
- Plain-text, Markdown, generic text ZIP, and ChatGPT export normalization.
- Stable item, revision, and chunk identifiers.
- SQLite FTS5 search with source paths and acquisition IDs.
- Rebuild of the disposable database from raw objects and provenance.
- Workspace health, failure, and record-count reporting.
- Human-readable and JSON command output.

## Trust Model

```text
Source material
      │ acquire (copy + checksum)
      ▼
data/raw/objects/              immutable, content-addressed bytes
data/control/acquisitions.jsonl append-only provenance
      │ normalize (deterministic)
      ▼
data/derived/pkos.db           disposable SQLite + FTS5 index
      │
      ▼
pkos search                    cited local retrieval
```

PKOS never executes acquired content, follows links from it, or extracts archive
entries onto disk. Unsafe ZIP paths, symlinks in directory snapshots, corrupt
objects, and unsupported formats fail visibly.

`data/raw/` and `data/control/` are the backup boundary. `data/derived/` can be
deleted and recreated with `pkos rebuild`.

## Requirements

- Python 3.9 or newer
- SQLite compiled with FTS5 (included with current macOS Python)
- [`uv`](https://docs.astral.sh/uv/) for the documented development workflow

Ollama and Obsidian are not required for the foundation release.

## Quickstart

From this repository:

```bash
# Show available commands.
uv run python -m pkos --help

# Choose a workspace. It can be this checkout or another directory.
uv run python -m pkos --root ./demo init

# Preserve source material. The original is read but never changed.
uv run python -m pkos --root ./demo ingest file ~/notes/decision.md --kind notes
uv run python -m pkos --root ./demo ingest directory ~/notes --kind notes
uv run python -m pkos --root ./demo ingest file ~/Downloads/chatgpt.zip --kind chatgpt

# Create deterministic derived records and search them. Later normalize runs
# process only new or previously failed acquisitions.
uv run python -m pkos --root ./demo normalize
uv run python -m pkos --root ./demo search "authentication design"

# Inspect health and prove rebuildability.
uv run python -m pkos --root ./demo stats
uv run python -m pkos --root ./demo status
uv run python -m pkos --root ./demo rebuild  # full raw verification + recreation
```

Add `--json` before the command name for machine-readable output:

```bash
uv run python -m pkos --root ./demo --json search "SQLite"
```

## Supported Inputs

| Input | Command | Normalized shape |
|---|---|---|
| UTF-8 text or Markdown | `ingest file ... --kind notes` | One item per file |
| Directory | `ingest directory ...` | Deterministic ZIP; one item per supported text entry |
| ChatGPT export ZIP | `ingest file ... --kind chatgpt` | One item per conversation |
| Generic ZIP | `ingest file ...` | One item per `.md`, `.txt`, `.rst`, or `.json` entry |

Nested archives, symlinks, non-UTF-8 text, PDFs, and Claude-specific exports are
not silently approximated. They produce an explicit error until a tested parser
exists.

## Development

```bash
uv run python -m unittest discover -s tests -v
uv build
```

The suite uses temporary workspaces and real SQLite databases. It makes no
network calls and never reads personal source data.

## Storage Note

Bulk GitHub acquisition is intentionally not enabled yet. The current account
contains 435 repositories and the current system volume does not have enough
safe headroom for mirrors, source exports, indexes, models, and backups. The next
scale milestone begins by configuring a dedicated encrypted volume, measuring a
representative repository pilot, and defining full-versus-metadata indexing.

## Documentation

- [Foundation specification](docs/SPEC.md)
- [Implementation roadmap](ROADMAP.md)
- [Original master-plan narrative](project.md)

## Current Status

Foundation vertical slice complete on the `codex/pkos-foundation` branch. See
the roadmap for verified capabilities and next gates.
