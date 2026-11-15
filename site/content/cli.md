---
title: "CLI Reference"
weight: 5
---

# PKOS CLI Reference

## Checkout and default workspace

```text
/Users/ryanjohnson/Projects/PKos
```

Run commands with that directory as the working directory.

## Commands

Place global flags before the subcommand:

```bash
uv run python -m pkos --root "/absolute/workspace" --json init
uv run python -m pkos --root "/absolute/workspace" --json ingest file "/absolute/source" --kind "notes"
uv run python -m pkos --root "/absolute/workspace" --json ingest directory "/absolute/source" --kind "notes"
uv run python -m pkos --root "/absolute/workspace" --json normalize
uv run python -m pkos --root "/absolute/workspace" --json status
uv run python -m pkos --root "/absolute/workspace" --json stats
uv run python -m pkos --root "/absolute/workspace" --json search "query"
```

Append `--label "label"` to an `ingest` command only when a label is useful or
the user supplied one. `ingest` initializes workspace directories, so a
separate `init` is optional.

## Supported normalization

- UTF-8 `.md`, `.txt`, `.rst`, and `.json` files
- Directories and generic ZIPs containing those text types
- ChatGPT ZIP exports containing exactly one `conversations.json`

PDFs, Claude-specific exports, nested archives, non-UTF-8 text, and archives
without supported text are not currently normalized. They may still be
preserved as immutable raw acquisitions when the user chooses preservation
only.

## Result interpretation

Acquisition JSON includes `id`, `sha256`, `raw_object`, `original_path`,
`bytes`, `media_type`, `kind`, and `label`.

Normalization JSON includes `acquisitions`, `items`, `revisions`, `chunks`, and
`failures`. These are workspace totals, not counts processed during that run.

`normalize` records each failed job and exits nonzero if any attempted
acquisition fails. `status` reports `ledger_exists`, `database_exists`,
`acquisitions`, `last_acquired_at`, `completed_jobs`, and `failed_jobs`.

## Expected errors

- Preserve exact `error: ...` text in the report.
- A failed normalization may follow a successful immutable acquisition; state
  those outcomes separately.
- If `uv` cannot access its cache because of sandboxing, request approval to
  rerun the same scoped `uv run python -m pkos ...` command. Do not substitute a
  network service or copy source content elsewhere.
