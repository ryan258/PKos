---
name: pkos-ingest
description: Preserve local files, folders, notes, generic text ZIPs, and ChatGPT export ZIPs into a PKOS workspace through Codex Desktop, then normalize and verify them. Use when the user asks to ingest, import, archive, preserve, capture, or add source material to PKOS, including attached files and local filesystem paths.
---

# PKOS Ingest

Preserve source bytes and provenance through the PKOS CLI, normalize supported
content, and return a compact receipt. Keep all source material local.

## Defaults

- Use `/Users/ryanjohnson/Projects/PKos` as both the PKOS checkout and default
  workspace root unless the user names another workspace.
- Treat `.md`, `.txt`, `.rst`, and `.json` files as `notes`.
- Treat a ZIP containing exactly one `conversations.json` as `chatgpt`.
- Treat other ZIPs and directories as `notes`.
- Normalize immediately after acquisition unless the user requests
  preservation only.

Read [references/cli.md](references/cli.md) when constructing commands,
handling unsupported inputs, or diagnosing a failure.

## Workflow

1. Resolve the source from the user's attached file, explicit path, or current
   task context. Never guess between multiple plausible sources.
2. Resolve the source path without reading more content than needed. Confirm it
   exists, identify whether it is a regular file or directory, and detect a
   ChatGPT ZIP by listing archive members rather than extracting them.
3. Select the source kind from the defaults. Preserve an explicit user-provided
   kind or label.
4. If required information is missing, ask one low-typing question at a time:
   offer A/B/C/D choices and allow a final custom-path choice.
5. Treat an explicit request such as "ingest this file" as authorization to
   acquire it. If the user is only exploring, show a compact preview containing
   source, type, workspace, kind, label, and whether normalization will run,
   then ask before writing.
6. Run the CLI from the PKOS checkout with `--json`. Quote every filesystem path
   as one shell argument. Do not move, rewrite, delete, or execute source data.
7. If acquisition succeeds, run normalization unless preservation-only was
   requested. Do not claim complete ingestion when normalization fails.
8. Run `status` after normalization. Use `search` only when the user supplied a
   useful query or when a short, non-sensitive verification term is obvious.
9. Return a receipt with the acquisition ID, SHA-256, stored object path,
   normalization counts, failures, and original source path. Keep it concise.

## Safety Boundaries

- Never send source text, filenames, metadata, or derived content to a network
  service.
- Never ingest the PKOS control directory or a parent directory containing it.
- Never follow symlinks or extract acquired archives onto disk.
- Never expose source contents merely to demonstrate success.
- Do not silently approximate unsupported formats. Offer:
  A. preserve raw bytes only, B. cancel, C. choose another source, D. custom.
- Ask before using a workspace other than the default when the destination was
  inferred rather than explicitly provided.
- Preserve the CLI's nonzero exit and exact error message in the final report.

## Completion Format

Use this compact structure:

```text
Ingested and normalized.
Source: /absolute/source/path
Kind: notes
Acquisition: <uuid>
SHA-256: <digest>
Stored: data/raw/objects/...
Normalized: <items> items, <chunks> chunks
Failures: 0
```

For preservation-only work, say `Preserved; normalization not run.` For a
failure, lead with `Preserved, but normalization failed` or `Not preserved`, as
appropriate, followed by the exact error and the safest next action.
