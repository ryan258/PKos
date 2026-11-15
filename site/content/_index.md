---
title: "PKOS Overview"
weight: 1
---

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

## Saving and Refreshing Claude Data

The following diagram defines the target hierarchy for saving authored material
and refreshing a cumulative Claude data export. It is an architectural contract,
not a claim that Claude import or Obsidian rendering ships in the foundation
release.

```mermaid
flowchart TD
    SAVE{"What are you saving?"}

    subgraph INPUT["Capture layer"]
        NOTE["Your thought, decision, or authored note"]
        EXPORT["Claude data export ZIP"]
        INBOX["Temporary import inbox<br/>outside the Obsidian vault"]
    end

    subgraph CANONICAL["Canonical sources — preserve and back up"]
        HUMAN["Obsidian /Notes<br/>human-authored and editable"]
        RECONCILE["Reconcile conversations by stable identity<br/>Claude account + conversation ID"]
        ARCHIVE["PKOS source records + control<br/>conversation revisions and provenance"]
    end

    subgraph DERIVED["Derived state — safe to rebuild"]
        DATABASE["PKOS SQLite and search index"]
        RENDERER["Vault renderer + manifest<br/>one stable path per logical item"]
        GENERATED["Obsidian /_PKOS<br/>managed, read-only generated notes"]
    end

    SAVE -->|"My own knowledge"| NOTE
    NOTE -->|"save and edit"| HUMAN
    HUMAN -->|"ingest changed human notes only"| ARCHIVE

    SAVE -->|"Claude conversation history"| EXPORT
    EXPORT --> INBOX
    INBOX -->|"validate and import"| RECONCILE
    RECONCILE -->|"new conversation → add<br/>existing conversation → new revision"| ARCHIVE
    INBOX -->|"after verified import"| DISCARD["Delete or replace transfer ZIP"]

    ARCHIVE --> DATABASE
    DATABASE --> RENDERER
    RENDERER -->|"same stable ID → replace same file"| GENERATED

    NEXT["Next cumulative Claude export"] --> INBOX
    GENERATED -.->|"never ingest this folder back into PKOS"| EXCLUDE["Excluded from source ingestion"]
```

The ownership rules are:

- Claude export ZIPs are temporary transfer bundles and never belong in the
  Obsidian vault.
- `/Notes` contains canonical, human-authored, editable notes.
- `/_PKOS` contains PKOS-managed notes that can be replaced or rebuilt.
- Refreshed Claude conversations use a stable logical identity based on the
  Claude account and conversation ID, not the export ZIP checksum.
- The vault renderer uses that identity and a manifest to replace an existing
  managed note rather than create a duplicate.
- Only human-authored vault paths are ingested as sources; `/_PKOS` is always
  excluded to prevent a derived-content feedback loop.
- A transfer ZIP is deleted or replaced only after the canonical conversation
  records and provenance have been verified.

The foundation does not implement this refresh loop yet. Claude parsing remains
deferred, and current item identity includes the acquisition checksum. Before
Obsidian synchronization ships, PKOS needs conversation-level canonical storage,
stable identity independent of the cumulative export ZIP, a managed-vault
manifest, and an explicit transfer-bundle retention policy.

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

## Writer and recovery boundary

Ingest, normalize and rebuild take an advisory workspace writer lock on supported
Unix hosts. A second writer fails visibly instead of racing. Do not delete
`data/control/.writer.lock` to bypass a busy writer: the OS releases the lock when
the process exits, and the file may safely remain. Search/status are read-only.

An interrupted or malformed acquisition ledger is preserved and blocks new
acquisitions. Stop writers and make a separate before-copy of `data/raw/` and
`data/control/` before reviewing the reported line. Do not truncate the ledger or
guess a missing record. An intact final JSON record missing only its newline must
be deliberately validated before repairing the delimiter. An incomplete record
needs reconciliation with its raw object; PKOS does not silently repair it.

Rebuild now stages a complete replacement before promoting it with SQLite's
transactional backup API. Failed validation leaves the previous index usable;
raw/control remain the canonical backup boundary. The synthetic restore test
proves the software route, not the owner's encrypted-volume/independent-backup
readiness. Bulk personal acquisition stays paused behind that separate gate.

If a restored ledger reuses an indexed acquisition ID with different content or
metadata, incremental normalization stops instead of retaining stale search
results or citations. Review the restored raw/control pair and explicitly run
`pkos rebuild` to replace the derived index from that restore.

## Development

```bash
uv run python -m unittest discover -s tests -v
uv build

# Preview documentation site locally with Hugo:
python site/sync_docs.py
hugo server --source site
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

- [Documentation Website](https://ryan258.github.io/PKos/)
- [Foundation specification](spec/)
- [Foundation demos](demos/)
- [Implementation roadmap](roadmap/)
- [Original master-plan narrative](https://github.com/ryan258/PKos/blob/main/project.md)

## Current Status

Foundation vertical slice implemented with hardened writer and recovery boundaries (immutable acquisition, advisory writer locking, ledger/restore safety, deterministic normalization, cited FTS search, and staged rebuild promotion). See the roadmap for verified capabilities and next gates.
