> Historical vision document. The executable contract is now
> [docs/SPEC.md](docs/SPEC.md), and verified progress is tracked in
> [ROADMAP.md](ROADMAP.md). This narrative is preserved as the original product
> direction rather than edited to imply that future capabilities already ship.

# Master Plan: Personal Knowledge Operating System (PKOS)

## Vision

Build a **local-first knowledge platform** that combines:

* 433+ GitHub repositories
* ChatGPT exports
* Claude exports
* Obsidian notes
* Documents
* Future AI conversations

The objective isn't simply to archive information.

The objective is to build an AI that understands your work well enough to answer questions about it.

---

# Core Principles

### 1. Preserve Raw Data Forever

Never modify original exports.

```
Raw Data
    ChatGPT Export
    Claude Export
    GitHub
    PDFs
    Notes
```

Everything else is generated from these sources.

If your prompts improve five years from now, you regenerate everything without losing data.

---

### 2. Separate Data from Presentation

Think of Obsidian as the front end—not the database.

```
Raw Data

↓

Normalized Data

↓

Knowledge Store

↓

Obsidian
AI Assistant
CLI
Future Apps
```

If you ever leave Obsidian, nothing breaks.

---

### 3. Everything Has an Identity

Instead of organizing around folders, organize around entities.

Examples:

* Projects
* Technologies
* Companies
* APIs
* People
* Books
* Ideas
* Decisions
* Conversations

Every note becomes an object that can be linked.

---

# System Architecture

```
          Raw Sources
────────────────────────────────

GitHub Repositories
ChatGPT Export
Claude Export
Documents
Personal Notes

            │
            ▼

────────────────────────────────
      Ingestion Layer
────────────────────────────────

Import

Normalize

Extract Metadata

Generate IDs

Detect Relationships

            │
            ▼

────────────────────────────────
      Knowledge Layer
────────────────────────────────

Markdown

SQLite

Embeddings

Knowledge Graph

Metadata

Version History

            │
            ▼

────────────────────────────────
     Intelligence Layer
────────────────────────────────

Summaries

Tagging

Cross-links

Semantic Search

Decision Extraction

Timeline

Recommendations

            │
            ▼

────────────────────────────────
     User Interfaces
────────────────────────────────

Obsidian

Local AI Chat

Command Line

Future Web UI
```

---

# Phase 1 — Foundation

Install:

* Homebrew
* Git
* GitHub CLI
* Python
* Node
* Ollama
* Obsidian

Create folders for:

* Raw data
* Processed data
* Scripts
* Database
* Embeddings
* Logs

---

# Phase 2 — Data Collection

Import:

✓ GitHub repositories

✓ ChatGPT export

✓ Claude export

✓ Existing notes

Nothing gets modified.

---

# Phase 3 — Normalization

Convert everything into a common format.

Each item receives:

* UUID
* Source
* Date
* Tags
* Metadata
* Links

No AI yet.

Just clean data.

---

# Phase 4 — AI Enrichment

Generate:

* Summaries
* Topics
* Technologies
* APIs
* Frameworks
* Companies
* Programming languages
* Action items
* Decisions
* Questions
* Open problems

Keep these as generated artifacts that can be regenerated whenever your prompts improve.

---

# Phase 5 — Knowledge Graph

Automatically discover relationships.

Example:

```
Conversation

↓

mentions

↓

Docker

↑

used by

↑

Repository

↓

implemented

↓

Feature
```

Now ideas become connected.

---

# Phase 6 — Semantic Search

Generate embeddings for:

* Conversations
* READMEs
* Documentation
* Notes
* Summaries

Store them locally.

Now you can ask:

> Where did I discuss authentication?

instead of

> Which folder was it in?

---

# Phase 7 — Timeline

This is something I'd definitely add.

Every event gets placed on a timeline.

Examples:

```
Idea

↓

Conversation

↓

Prototype

↓

Repository

↓

Experiment

↓

Production

↓

Archived
```

You begin to see the evolution of your thinking.

---

# Phase 8 — Decision Log

Most systems remember *what* happened.

Very few remember *why*.

Capture:

* Problem
* Alternatives
* Decision
* Reasoning
* Outcome

Over years this becomes incredibly valuable.

---

# Phase 9 — Evaluation Loop

Another addition I'd make.

Periodically ask the AI:

* Which summaries are weak?
* Which tags look incorrect?
* Which entities appear duplicated?
* Which links have low confidence?
* What knowledge is missing?

Treat your knowledge base as something that improves over time.

---

# Phase 10 — Recommendation Engine

Eventually the system should begin helping you.

Examples:

* Projects to archive
* Projects to revive
* Duplicate ideas
* Missing documentation
* Repeated conversations
* Skills you've learned
* Technologies you haven't used recently
* Ideas worth combining

The goal is to surface insights you wouldn't have found manually.

---

# Phase 11 — Daily Automation

Whenever something new appears:

* New GitHub commit
* New ChatGPT export
* New Claude export
* New note

Automatically:

1. Import
2. Normalize
3. Summarize
4. Link
5. Embed
6. Refresh indexes

The system stays current with minimal effort.

---

# Phase 12 — Long-Term Vision

At the highest level, you're building a **Personal Knowledge Operating System** with distinct layers:

* **Memory** — stores everything.
* **Understanding** — summarizes and links information.
* **Reasoning** — answers questions and synthesizes ideas.
* **Reflection** — evaluates and improves its own understanding.
* **Recommendation** — helps decide what to build, learn, or revisit next.

That last layer is what transforms the project from a searchable archive into an active collaborator. Instead of just retrieving information, it begins helping you recognize patterns, reconnect forgotten ideas, and make better decisions based on the history of your own work.
