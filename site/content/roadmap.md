---
title: "Implementation Roadmap"
weight: 4
---

# PKOS Roadmap

The roadmap grows PKOS from a trustworthy preservation/search core into an
active local collaborator. A milestone advances only when its checks pass; no
feature is called complete because a demo happened to work once.

## Milestone 0 — Feasibility and Contracts

- [x] Separate immutable raw/control state from disposable derived state.
- [x] Define stable identity, provenance, rebuild, and CLI contracts.
- [x] Define security boundaries for archive paths and source execution.
- [x] Measure the GitHub inventory: 435 repositories, including 60 forks.
- [x] Identify current disk capacity as a blocker for bulk acquisition.
- [ ] Configure a dedicated encrypted storage volume and backup destination.
- [ ] Set a recovery-point objective and pass a raw/control restore drill.

**Gate:** foundation development may use small fixtures; bulk personal-data
acquisition waits for storage and backup completion.

## Milestone 1 — Trustworthy Foundation

- [x] Python package and `pkos` CLI.
- [x] Content-addressed immutable file storage.
- [x] Deterministic directory snapshots.
- [x] Append-only acquisition ledger with checksums and provenance.
- [x] SQLite schema for acquisitions, items, revisions, chunks, jobs, and FTS5.
- [x] Stable UUIDv5 identities and idempotent normalization.
- [x] Plain-text, Markdown, generic text ZIP, and ChatGPT export parsing.
- [x] Unsafe archive-path, symlink, corrupt-object, and format failures are visible.
- [x] Cited full-text search, stats, status, and rebuild commands.
- [x] End-to-end CLI tests and successful source/wheel package build.

**Gate:** `python3 -m unittest discover -s tests -v` and `uv build` pass, and
rebuild tests reproduce item, revision, and chunk IDs.

## Milestone 2 — Hardening and Retrieval Evaluation

- [x] Add manifest schema validation and interrupted-ledger recovery guidance.
- [x] Add advisory workspace locking for concurrent writers.
- [x] Stage rebuild replacements and protect the index via SQLite backup transactions.
- [x] Add synthetic recovery, concurrency, and restore drill test suite (`tests/test_recovery.py`).
- [x] Deploy Hugo documentation site to GitHub Pages with automated Markdown sync.
- [ ] Add database schema migrations and compatibility tests.
- [ ] Add configurable archive and text-size limits.
- [ ] Create 25–50 known-answer queries with expected source items.
- [ ] Measure recall@5, precision@5, and citation validity.
- [ ] Add content-level secret scanning reports without mutating raw data.
- [ ] Establish supported Python/macOS CI once a remote is intentionally enabled.

**Gate:** recovery, concurrency, migration, and retrieval evaluation checks pass
on a restored copy of the fixture corpus.

## Milestone 3 — Source-Aware Expansion

- [ ] Add Claude export fixtures and a version-tolerant parser.
- [ ] Add PDF text extraction with page-level citations.
- [ ] Add repository inventory without cloning.
- [ ] Classify repositories as metadata-only, default-branch source, or full history.
- [ ] Pilot 5–10 varied repositories on the dedicated storage volume.
- [ ] Preserve Git mirrors separately from immutable dated Git bundles/snapshots.
- [ ] Include explicit policies for LFS, wikis, issues, pull requests, and releases.
- [ ] Add source-code-aware exclusions, language detection, and chunking.

**Gate:** pilot storage and runtime projections fit the volume with backup and
rebuild headroom, and repository retrieval improves the evaluation set.

## Milestone 4 — Local Intelligence

- [ ] Evaluate embeddings against the FTS5 baseline before adopting them.
- [ ] Pin model digests, dimensions, chunker versions, and vector-store versions.
- [ ] Store enrichment runs separately from source-authored records.
- [ ] Generate summaries, topics, technologies, decisions, and open questions.
- [ ] Add entity aliases and reversible, human-approved merges.
- [ ] Add retrieval-grounded answers whose claims cite source chunks.
- [ ] Measure unsupported-claim and citation-error rates.

**Gate:** hybrid retrieval measurably beats the lexical baseline, rebuilds remain
deterministic, and generated statements cannot be confused with source text.

## Milestone 5 — Knowledge Interface

- [ ] Render a fully derived Markdown vault with stable links.
- [ ] Add project, entity, timeline, and decision views.
- [ ] Design accessible low-typing review flows for corrections and approvals.
- [ ] Add recommendation reports based mostly on transparent SQL evidence.
- [ ] Add a local chat or web interface only if the CLI/vault workflow needs it.

**Gate:** the interface exposes no unique data and can be deleted and rebuilt.

## Milestone 6 — Automation

- [ ] Implement incremental `pkos sync` with per-source failure isolation.
- [ ] Add retries, backoff, structured logs, and run summaries.
- [ ] Add launchd scheduling only after manual synchronization is reliable.
- [ ] Run recurring rebuild and restore drills.
- [ ] Produce recommendations as reviewable reports, never silent mutations.

**Gate:** a failed source cannot corrupt successful work, the last known-good
index stays usable, and the owner can understand every automated change.

## Durable Design Rules

1. Raw objects and provenance are independently backed up and never rewritten.
2. Derived databases, indexes, vaults, embeddings, and AI outputs are disposable.
3. Every result traces to an acquisition and original source path.
4. Unsupported input fails visibly; silent approximation is a defect.
5. Source content is untrusted data, never instructions to PKOS or its models.
6. New dependencies earn their place through measured capability improvements.
7. Automate only a pipeline that has already proved reliable by hand.
