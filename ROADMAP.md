# PKOS Roadmap

Twelve phases, strictly ordered. Each phase has a **Done when** check — a phase isn't complete until its check passes. Phases 1–6 build the core system; 7–11 make it smart; 12 is the horizon it all points at.

Guiding rule for every phase: raw data is never modified, and everything derived can be regenerated from scratch.

---

## Phase 1 — Foundation

Set up the MacBook and the skeleton.

- [ ] `brew install git gh python uv ollama` + `brew install --cask obsidian`
- [ ] `ollama pull llama3.1` and `ollama pull nomic-embed-text`; confirm both respond
- [ ] Create repo layout: `pkos/`, `data/raw/{github,chatgpt,claude,docs,notes}`, `data/derived/{vault,logs}`, `prompts/`
- [ ] `git init` this repo; `.gitignore` excludes `data/` (raw is backed up separately, derived is regenerable)
- [ ] Stub `pkos` CLI (`uv`-managed Python package, argparse — no framework)

**Done when:** `pkos --help` runs and `ollama run llama3.1 "hello"` answers.

## Phase 2 — Data Collection

Get everything onto disk. Nothing is modified — exports stay zipped, repos are bare mirrors, every drop is dated.

- [ ] `pkos ingest github` — `gh repo list` → `git clone --mirror` all 433+ repos into `data/raw/github/`
- [ ] `pkos ingest chatgpt <zip>` — copy export into `data/raw/chatgpt/YYYY-MM-DD/`, record checksum
- [ ] `pkos ingest claude <zip>` — same, into `data/raw/claude/`
- [ ] `pkos ingest notes <dir>` / `pkos ingest docs <dir>` — dated snapshots
- [ ] Ingest manifest (SQLite): what arrived, when, checksum — so re-runs are idempotent

**Done when:** all four source types are on disk and re-running any ingest is a no-op.

## Phase 3 — Normalization

Convert everything into a common shape. **No AI in this phase** — just clean, deterministic parsing.

- [ ] Create `pkos.db` schema: `items`, `entities`, `links`, FTS5 index
- [ ] Parser: ChatGPT `conversations.json` → one item per conversation (UUID, title, dates, messages)
- [ ] Parser: Claude export → same shape
- [ ] Parser: GitHub repos → one item per repo (README text, languages, commit date range, topics)
- [ ] Parser: notes and docs (PDF → text via `pdftotext`) → items
- [ ] UUIDs are stable: content-derived (UUIDv5 of source + native id), so re-runs never churn identities

**Done when:** `pkos stats` shows item counts per source, and running `pkos normalize` twice produces zero changes.

## Phase 4 — AI Enrichment

First AI pass. Every output is a regenerable artifact tagged with the prompt version and model that produced it.

- [ ] Prompt templates in `prompts/` (versioned in git)
- [ ] Per item, generate via Ollama: summary, topics, technologies, languages, companies/APIs mentioned, action items, decisions, open questions
- [ ] Store results in `items.metadata_json` + rows in `entities`
- [ ] `pkos enrich` is resumable and only touches items whose enrichment is missing or from an older prompt version
- [ ] `pkos enrich --force` regenerates everything (the "prompts improved five years later" path)

**Done when:** every item has a summary, and bumping a prompt version re-enriches only affected items.

## Phase 5 — Knowledge Graph

Relationships, discovered automatically. The graph is the `links` table — no graph database.

- [ ] Entity resolution: merge duplicates ("postgres" = "PostgreSQL"), aliases table
- [ ] Link items ↔ entities from enrichment output (`mentions`, `uses`, `implemented-in`), with confidence scores
- [ ] Link items ↔ items: conversation that led to a repo, note that references a project
- [ ] `pkos graph <entity>` — show neighbors from the CLI
- [ ] `pkos render` writes entity pages into the vault with `[[wikilinks]]`, so Obsidian's graph view displays it free

**Done when:** `pkos graph docker` lists the conversations, repos, and notes connected to Docker, and Obsidian's graph view shows the same structure.

## Phase 6 — Semantic Search

Ask questions, not folder paths.

- [ ] Chunk item text; embed with `nomic-embed-text`; store in `sqlite-vec`
- [ ] `pkos search <query>` — hybrid: vector similarity + FTS5 keyword, merged ranking
- [ ] `pkos ask <question>` — retrieve top chunks → llama3.1 answers with citations (item titles + UUIDs)
- [ ] `pkos embed` incremental like enrich: only new/changed chunks

**Done when:** "where did I discuss authentication?" returns the right conversations with sources cited.

## Phase 7 — Timeline

See the evolution of your thinking: idea → conversation → prototype → repo → production → archived.

- [ ] Every item already has dates; extract per-repo commit-activity ranges from the mirrors
- [ ] `pkos timeline` — global chronology; `pkos timeline <entity>` — one project's life story
- [ ] Rendered timeline pages in the vault (per year, per project)

**Done when:** `pkos timeline <project>` shows the chain from first conversation to last commit.

## Phase 8 — Decision Log

Systems remember *what*; almost none remember *why*.

- [ ] `decision` as a first-class entity type: problem, alternatives, decision, reasoning, outcome
- [ ] Enrichment (Phase 4) already extracts candidate decisions from conversations — surface them for confirmation
- [ ] `pkos decide` — manually record a decision in 30 seconds
- [ ] Decisions linked to their projects and rendered in the vault

**Done when:** `pkos decisions <project>` explains why the project is the way it is.

## Phase 9 — Evaluation Loop

The knowledge base critiques itself.

- [ ] `pkos audit` — AI pass that flags: weak summaries, suspicious tags, likely duplicate entities, low-confidence links, gaps in coverage
- [ ] Output is a Markdown report in the vault, not silent mutation — you approve fixes
- [ ] Approved fixes feed back: prompt tweaks, alias merges, re-enrichment

**Done when:** running `pkos audit` monthly produces a report you actually act on, and quality metrics (e.g. duplicate-entity count) trend down.

## Phase 10 — Recommendation Engine

The system starts helping proactively.

- [ ] `pkos recommend` — surfaces: repos to archive (dead >2 yrs), ideas worth reviving, duplicate ideas across conversations, undocumented active projects, questions you keep re-asking AI assistants, skills/technologies gone cold, ideas worth combining
- [ ] Mostly SQL over the graph + timeline; AI only for the synthesis paragraph
- [ ] Weekly recommendations page rendered into the vault

**Done when:** a recommendation causes you to do something you wouldn't have found manually.

## Phase 11 — Daily Automation

The system stays current without you thinking about it.

- [ ] `pkos sync` — one command: fetch repo mirrors, pick up new exports from a watched folder, then normalize → enrich → embed → link → render (all incremental, so it's fast)
- [ ] launchd job runs `pkos sync` daily; log to `data/derived/logs/`
- [ ] `pkos status` — last sync time, item counts, failures
- [ ] Backup: Time Machine covers `data/raw/`; periodic `pkos rebuild` drill proves derived data is truly regenerable

**Done when:** you drop a new Claude export in the watched folder and it's searchable the next morning, untouched by hand.

## Phase 12 — Long-Term Vision

The layers this all adds up to:

| Layer | What it does | Built by |
|---|---|---|
| **Memory** | stores everything | Phases 1–3 |
| **Understanding** | summarizes and links | Phases 4–5 |
| **Reasoning** | answers and synthesizes | Phases 6–8 |
| **Reflection** | evaluates itself | Phase 9 |
| **Recommendation** | suggests what's next | Phase 10 |

The last layer is the point: not a searchable archive but an active collaborator that recognizes patterns, reconnects forgotten ideas, and helps decide what to build, learn, or revisit next — from the full history of your own work.

Possible later additions (only when a real need appears): local web UI, better local models as they ship, multi-machine sync, voice capture. None are on the critical path.

---

## Sequencing Notes

- **1 → 2 → 3 are strict prerequisites.** Don't start enrichment until normalization is idempotent — AI on dirty data is wasted compute.
- **4, 5, 6 can interleave** once 3 is done; embeddings don't need enrichment.
- **7–10 are cheap once 3–6 exist** — mostly SQL over data you already have.
- **11 should come last:** automate a pipeline only after it's proven manually.
- At every phase the exit test is the same: `rm -rf data/derived && pkos rebuild` — if that scares you, the phase isn't done.
