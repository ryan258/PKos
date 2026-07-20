# PKOS — Personal Knowledge Operating System

A **local-first knowledge platform** that ingests everything you've made — 433+ GitHub repositories, ChatGPT exports, Claude exports, Obsidian notes, documents — and builds an AI on top of it that understands your work well enough to answer questions about it.

Not an archive. A collaborator with a perfect memory of your history.

## Core Principles

**1. Raw data is sacred.** Original exports are never modified. Everything else — summaries, tags, links, embeddings — is *generated* and can be regenerated when your prompts or models improve. Delete `data/derived/` at any time and rebuild it; you lose nothing.

**2. Data is separate from presentation.** Obsidian is a front end, not the database. The knowledge store is plain Markdown + one SQLite file. Leave Obsidian tomorrow and nothing breaks.

**3. Everything has an identity.** Organization is by *entity* (project, technology, person, decision, conversation, idea), not by folder. Every item gets a stable UUID and becomes a linkable object.

**4. Longevity over cleverness.** The whole system is plain text, SQLite, and Python scripts. Every format used here will be readable in 20 years.

## Architecture

```
Raw Sources          GitHub repos · ChatGPT export · Claude export · docs · notes
      │
Ingestion            import → normalize → UUIDs → metadata → relationships
      │
Knowledge Layer      Markdown files · SQLite (metadata + FTS5 + vectors) · git history
      │
Intelligence         summaries · tags · cross-links · semantic search · timeline · decisions
      │
Interfaces           Obsidian vault · CLI (`pkos`) · local AI chat (Ollama) · future web UI
```

## The Stack (deliberately boring)

| Concern | Choice | Why |
|---|---|---|
| Storage | Markdown files + one SQLite db | Zero servers, survives decades, git-friendly |
| Full-text search | SQLite FTS5 | Built into SQLite, no service to run |
| Vector search | `sqlite-vec` extension | Embeddings live in the same db file |
| Embeddings & summaries | Ollama (local models) | Free, private, offline |
| Glue | Python 3 + uv | One language, scripts not services |
| Knowledge graph | `links` table in SQLite | A graph is just an edge table |
| Version history | git | Already the best tool for it |
| Front end | Obsidian reading `vault/` | Great UI, holds no unique data |
| Automation | launchd + a `pkos sync` command | macOS-native, no daemon to babysit |

Skipped on purpose: Postgres, Neo4j, LangChain, Docker, any cloud service. Each can be added later if SQLite measurably falls short; none is needed to start.

## Repository Layout

```
PKos/
├── README.md
├── ROADMAP.md
├── pkos/                  # the Python package (ingest, enrich, search, cli)
├── data/
│   ├── raw/               # ⚠️ append-only, never modified
│   │   ├── github/        # cloned/mirrored repos (bare mirrors)
│   │   ├── chatgpt/       # dated export zips, untouched
│   │   ├── claude/        # dated export zips, untouched
│   │   ├── docs/          # PDFs and documents
│   │   └── notes/         # snapshots of existing notes
│   └── derived/           # 🔁 fully regenerable
│       ├── vault/         # generated Markdown — open this in Obsidian
│       ├── pkos.db        # SQLite: items, entities, links, FTS5, vectors
│       └── logs/
└── prompts/               # versioned prompt templates for enrichment
```

## Data Model (three tables carry the system)

- **items** — every atomic thing: a conversation, a repo, a note, a document. Columns: `uuid, source, type, title, created_at, path, checksum, metadata_json`.
- **entities** — the nouns: projects, technologies, people, companies, decisions, ideas.
- **links** — edges: `from_uuid, to_uuid, kind, confidence`. This *is* the knowledge graph.

FTS5 indexes item text; `sqlite-vec` holds one embedding per chunk. One file, everything joinable.

## Quickstart

```bash
# 1. Tools (once)
brew install git gh python uv ollama
brew install --cask obsidian
ollama pull llama3.1 && ollama pull nomic-embed-text

# 2. Ingest raw sources (append-only)
pkos ingest github        # mirrors all repos via gh
pkos ingest chatgpt ~/Downloads/chatgpt-export.zip
pkos ingest claude  ~/Downloads/claude-export.zip
pkos ingest notes   ~/path/to/existing/notes

# 3. Build the knowledge layer
pkos normalize            # raw → items with UUIDs + metadata
pkos enrich               # summaries, tags, entities, links (Ollama)
pkos embed                # embeddings into sqlite-vec
pkos render               # generate data/derived/vault/ for Obsidian

# 4. Use it
pkos search "authentication"          # semantic + full-text
pkos ask "where did I discuss JWT refresh tokens?"
pkos timeline my-project
open data/derived/vault                # point Obsidian here
```

## Guarantees

- **Reproducible:** `rm -rf data/derived && pkos rebuild` restores everything from raw.
- **Portable:** the vault is plain Markdown; the db is one SQLite file. Copy the `PKos/` folder and the whole system moves.
- **Private:** nothing leaves the machine. All AI runs through Ollama.
- **Tool-independent:** Obsidian, Ollama, even Python are replaceable. The data formats are the contract.

## Status

See [ROADMAP.md](ROADMAP.md). Currently: **Phase 0 — planning.**
