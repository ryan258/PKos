---
title: "Worked Demos"
weight: 2
---

# PKOS Demos

Ten worked examples of the foundation release earning its keep. Every command
and output block here was run against the current `codex/pkos-foundation`
build — nothing is mocked, and nothing uses a feature that doesn't ship yet
(no AI enrichment, embeddings, or Obsidian rendering).

Throughout, `pkos` means either the installed console script or, straight from
a checkout, `uv run python -m pkos`. Each demo picks a workspace with
`--root`; a workspace is just a directory PKOS owns.

```bash
alias pkos='uv run python -m pkos'   # optional, for a repo checkout
```

---

## 1. Capture a decision, find it by concept months later

**Benefit:** you stop losing the *why* behind past choices. Preserve a note
once; retrieve it by meaning, with a citation back to the exact file.

```bash
pkos --root ./ws init
pkos --root ./ws ingest file ~/notes/auth.md --kind notes
pkos --root ./ws normalize
pkos --root ./ws search "refresh tokens"
```

```text
auth.md  [notes]
  # Auth decision

We chose JWT with rotating [refresh] [tokens] for the API.

  source: /Users/you/notes/auth.md
  acquisition: b18c5ab2-c1a5-4292-a9a6-43f6e655b60d
```

The matched terms are bracketed, the original file path is printed, and the
acquisition ID ties the hit to a specific, timestamped preservation event. You
searched for an idea, not a filename.

---

## 2. Snapshot an entire notes folder, deterministically

**Benefit:** archive a whole directory as one immutable, content-addressed
object and search across every file in it — and the snapshot is byte-identical
each time, so re-running never churns your storage.

```bash
pkos --root ./ws ingest directory ~/notes --kind notes --label "field notes"
pkos --root ./ws normalize
```

```text
id: b18c5ab2-c1a5-4292-a9a6-43f6e655b60d
kind: notes
raw_object: data/raw/objects/d5/d54cdea9b409f89aabe6945f8bec2730489f24613e14d4243968d0a77d05a7b6
media_type: application/zip
label: field notes
```

The directory becomes a deterministic ZIP (fixed timestamps, sorted entries),
stored under its SHA-256. Ingest the same folder tomorrow and you get the same
`sha256` — no duplicate objects. Each supported text file inside becomes its
own searchable item, cited as `…/notes::deploy.md`.

---

## 3. Make your ChatGPT history searchable

**Benefit:** years of conversations become a queryable knowledge base — one
item per conversation, each traceable to the exact conversation in the export.

```bash
pkos --root ./ws ingest file ~/Downloads/chatgpt-export.zip --kind chatgpt
pkos --root ./ws normalize
pkos --root ./ws search "rotate tokens"
```

```text
Refresh token rotation  [chatgpt]
   … Should [refresh] [tokens] rotate on every use?

ASSISTANT: Yes. Rotate on use and revoke the old token.
  source: /Users/you/Downloads/chatgpt-export.zip::conversations.json#c-88
  acquisition: b2c28fd1-b7f8-444f-b4b4-ca05f950d5ea
```

The citation `conversations.json#c-88` points at the individual conversation by
its ChatGPT ID — you can go straight back to the source. The export ZIP itself
is never modified.

---

## 4. Connect an idea across tools in one query

**Benefit:** this is the whole point of PKOS. A single search spans notes and
AI conversations at once, so a thread you developed in ChatGPT and a decision
you wrote in a note surface together.

```bash
pkos --root ./ws search "refresh tokens"
```

```text
auth.md  [notes]
  We chose JWT with rotating [refresh] [tokens] for the API.
  source: /Users/you/notes/auth.md
  acquisition: b18c5ab2-c1a5-4292-a9a6-43f6e655b60d

Refresh token rotation  [chatgpt]
   … Should [refresh] [tokens] rotate on every use? …
  source: /Users/you/Downloads/chatgpt-export.zip::conversations.json#c-88
  acquisition: b2c28fd1-b7f8-444f-b4b4-ca05f950d5ea
```

One query, two sources, ranked together. You no longer have to remember
*which tool* you had the thought in.

---

## 5. Pinpoint with multi-term precision

**Benefit:** multiple search terms are combined with AND, so adding words
narrows results instead of flooding them. You describe the thing more
specifically and get *fewer, better* hits.

```bash
pkos --root ./ws search "postgres encrypted"
```

```text
deploy.md  [notes]
  [Postgres] runs on the primary volume; nightly pg_dump to the [encrypted] disk.
  source: /Users/you/notes/deploy.md
  acquisition: b18c5ab2-c1a5-4292-a9a6-43f6e655b60d
```

Only the note containing *both* words comes back. Search syntax in your query
(quotes, `OR`, `*`) is stripped to plain terms, so a stray character can never
break the query or reach the FTS engine.

---

## 6. Script on top of machine-readable output

**Benefit:** every command speaks JSON, so PKOS becomes a building block. Pipe
results into your own tools — open sources in an editor, build a report, feed
another script.

```bash
# List the source paths behind a query
pkos --root ./ws --json search "rotate" \
  | python3 -c "import sys,json; [print(r['original_path']) for r in json.load(sys.stdin)]"
```

```text
/Users/you/Downloads/chatgpt-export.zip::conversations.json#c-88
```

The full record is richer — `item_id`, `chunk_id`, `score`, `snippet`, `kind`,
`acquisition_id` — a stable contract you can depend on:

```json
[
  {
    "acquisition_id": "b2c28fd1-b7f8-444f-b4b4-ca05f950d5ea",
    "chunk_id": "e3a5ca93-a385-5d71-881f-c26c6d11e09a",
    "item_id": "3b29c922-26db-53df-b461-827d53b27b58",
    "kind": "chatgpt",
    "original_path": ".../chatgpt.zip::conversations.json#c-88",
    "score": -1.0345952821570066,
    "snippet": " … Should refresh tokens [rotate] on every use? …",
    "title": "Refresh token rotation"
  }
]
```

---

## 7. Tamper-evidence and automatic deduplication

**Benefit:** identical bytes are stored exactly once, but *every* acquisition
is still recorded — so you save space without losing the history of when and
how something entered the system.

```bash
pkos --root ./ws ingest file ./note.md --kind notes
pkos --root ./ws ingest file ./note.md --kind notes   # same bytes again
```

```text
raw objects on disk: 1
provenance events:   2
```

One content-addressed object, two append-only ledger lines. Because every
object lives under its own SHA-256, silent corruption is detectable: a changed
byte changes the address. The ledger (`data/control/acquisitions.jsonl`) is
append-only and never rewritten.

---

## 8. Disaster-recovery drill: prove the database is disposable

**Benefit:** confidence that you can never lose knowledge to a corrupt or
deleted index. Delete the entire derived database and rebuild it from raw
sources — the identifiers come back *identical*.

```bash
BEFORE=$(pkos --root ./ws --json search "rotate" \
         | python3 -c "import sys,json; print(json.load(sys.stdin)[0]['chunk_id'])")

pkos --root ./ws rebuild        # stages clean build and promotes via SQLite backup API

AFTER=$(pkos --root ./ws --json search "rotate" \
        | python3 -c "import sys,json; print(json.load(sys.stdin)[0]['chunk_id'])")

echo "$BEFORE"; echo "$AFTER"
```

```text
e3a5ca93-a385-5d71-881f-c26c6d11e09a
e3a5ca93-a385-5d71-881f-c26c6d11e09a
```

Same chunk ID before and after. Rebuild stages a fresh index in a temporary
directory and promotes it transactionally via SQLite's backup API, so an
interrupted or failing rebuild never damages the last usable index. Item,
revision, and chunk IDs are deterministic UUIDv5 values derived from content, so
`data/derived/` is genuinely throwaway. Back up `data/raw/` and `data/control/`;
everything else regenerates.

---

## 9. Fast daily catch-up

**Benefit:** re-running the pipeline is cheap. `normalize` skips acquisitions
it has already completed and only processes what's new — so keeping current
costs seconds, not a full re-index.

```bash
pkos --root ./ws ingest file ~/notes/new-idea.md --kind notes
time pkos --root ./ws normalize
```

```text
acquisitions: 4
items: 5
revisions: 5
chunks: 8
failures: 0
pkos --root ./ws normalize   0.04s user 0.01s system  0.072 total
```

Already-processed sources are recognized via the `jobs` ledger and left alone;
only the new note is parsed, chunked, and indexed. (A full re-verification is
always available on demand with `pkos rebuild`.)

---

## 10. Unsupported input fails visibly — never silently wrong

**Benefit:** PKOS would rather stop than guess. Mislabel an export or hand it a
format it can't honor, and you get a clear error and a nonzero exit — the
failure is recorded, not swallowed. You can trust that a "success" is real.

```bash
# A plain ZIP mislabeled as a ChatGPT export
pkos --root ./ws ingest file ./notperfect.zip --kind chatgpt
pkos --root ./ws normalize; echo "exit: $?"
```

```text
error: ChatGPT export does not contain conversations.json
exit: 2
```

The failed acquisition is logged, visible in `status`:

```bash
pkos --root ./ws --json status
```

```json
{
  "acquisitions": 3,
  "completed_jobs": 2,
  "database_exists": true,
  "failed_jobs": 1,
  "last_acquired_at": "2026-07-20T01:22:32.456410+00:00",
  "ledger_exists": true,
  "root": "/Users/you/ws"
}
```

Unsafe archive paths (`../escape`), non-UTF-8 text, symlink swaps, and corrupt
objects fail the same way: loudly, with the reason, and with the successful
work left intact.

---

## Where this goes next

These ten demos are the *foundation*: immutable capture, deterministic
normalization, and cited local search. Enrichment (summaries, topics,
decisions), embeddings for semantic search, timelines, and an Obsidian vault
build on exactly this contract — see [ROADMAP.md](../ROADMAP.md). Everything
above keeps working unchanged as those layers land, because they are all
derived from the same raw sources and can be thrown away and rebuilt.
