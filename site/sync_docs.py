#!/usr/bin/env python3
"""Sync authoritative repository markdown into site/content/ with Hugo frontmatter."""

from pathlib import Path
import re

SITE_DIR = Path(__file__).resolve().parent
REPO_ROOT = SITE_DIR.parent
CONTENT_DIR = SITE_DIR / "content"

PAGES = [
    {
        "source": REPO_ROOT / "README.md",
        "target": CONTENT_DIR / "_index.md",
        "title": "PKOS Overview",
        "weight": 1,
        "is_home": True,
    },
    {
        "source": REPO_ROOT / "docs" / "demos.md",
        "target": CONTENT_DIR / "demos.md",
        "title": "Worked Demos",
        "weight": 2,
        "is_home": False,
    },
    {
        "source": REPO_ROOT / "docs" / "SPEC.md",
        "target": CONTENT_DIR / "spec.md",
        "title": "Foundation Specification",
        "weight": 3,
        "is_home": False,
    },
    {
        "source": REPO_ROOT / "ROADMAP.md",
        "target": CONTENT_DIR / "roadmap.md",
        "title": "Implementation Roadmap",
        "weight": 4,
        "is_home": False,
    },
    {
        "source": REPO_ROOT / "skills" / "pkos-ingest" / "references" / "cli.md",
        "target": CONTENT_DIR / "cli.md",
        "title": "CLI Reference",
        "weight": 5,
        "is_home": False,
    },
]


def adjust_links(text: str, is_home: bool) -> str:
    prefix = "" if is_home else "../"

    replacements = [
        (r"\b(?:\.\./)?ROADMAP\.md\b", f"{prefix}roadmap/"),
        (r"\b(?:docs/)?SPEC\.md\b", f"{prefix}spec/"),
        (r"\b(?:docs/)?demos\.md\b", f"{prefix}demos/"),
        (r"\b(?:skills/pkos-ingest/references/)?cli\.md\b", f"{prefix}cli/"),
        (r"\b(?:\.\./)?project\.md\b", "https://github.com/ryan258/PKos/blob/main/project.md"),
    ]

    for pattern, repl in replacements:
        text = re.sub(r"\]\(" + pattern + r"\)", f"]({repl})", text)

    return text


def sync():
    CONTENT_DIR.mkdir(parents=True, exist_ok=True)
    for page in PAGES:
        src = page["source"]
        dest = page["target"]
        if not src.exists():
            print(f"Warning: source file missing: {src}")
            continue

        raw = src.read_text(encoding="utf-8")
        body = adjust_links(raw, page["is_home"])

        frontmatter = (
            f"---\n"
            f"title: \"{page['title']}\"\n"
            f"weight: {page['weight']}\n"
            f"---\n\n"
        )

        dest.write_text(frontmatter + body, encoding="utf-8")
        print(f"Synced {src.relative_to(REPO_ROOT)} -> {dest.relative_to(SITE_DIR)}")


if __name__ == "__main__":
    sync()
