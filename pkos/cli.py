"""Command-line interface for PKOS."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

from .normalize import NormalizationError, normalize, rebuild
from .query import QueryError, search, stats, status
from .storage import AcquisitionError, Workspace


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pkos", description="Preserve and search your work locally."
    )
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="PKOS workspace root")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init", help="initialize workspace directories")
    ingest = commands.add_parser("ingest", help="preserve a file or directory")
    ingest_types = ingest.add_subparsers(dest="ingest_type", required=True)
    for ingest_type in ("file", "directory"):
        command = ingest_types.add_parser(ingest_type)
        command.add_argument("path", type=Path)
        command.add_argument("--kind", required=True)
        command.add_argument("--label")

    commands.add_parser("normalize", help="build derived records from acquisitions")
    commands.add_parser("rebuild", help="recreate all derived records")
    search_command = commands.add_parser("search", help="search normalized text")
    search_command.add_argument("query")
    search_command.add_argument("--limit", type=int, default=10)
    commands.add_parser("stats", help="show normalized record counts")
    commands.add_parser("status", help="show workspace health")
    return parser


def _print_human(command: str, value: Any) -> None:
    if command == "search":
        if not value:
            print("No results.")
            return
        for result in value:
            print(f'{result["title"]}  [{result["kind"]}]')
            print(f'  {result["snippet"]}')
            print(f'  source: {result["original_path"]}')
            print(f'  acquisition: {result["acquisition_id"]}')
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, dict):
                print(f"{key}:")
                for nested_key, nested_item in item.items():
                    print(f"  {nested_key}: {nested_item}")
            else:
                print(f"{key}: {item}")
        return
    print(value)


def _run(arguments: argparse.Namespace) -> Any:
    workspace = Workspace(arguments.root)
    if arguments.command == "init":
        workspace.initialize()
        return {"root": str(workspace.root), "initialized": True}
    if arguments.command == "ingest":
        if arguments.ingest_type == "file":
            return workspace.acquire_file(
                arguments.path, kind=arguments.kind, label=arguments.label
            )
        return workspace.acquire_directory(
            arguments.path, kind=arguments.kind, label=arguments.label
        )
    if arguments.command == "normalize":
        return normalize(workspace)
    if arguments.command == "rebuild":
        return rebuild(workspace)
    if arguments.command == "search":
        return search(workspace, arguments.query, limit=arguments.limit)
    if arguments.command == "stats":
        return stats(workspace)
    if arguments.command == "status":
        return status(workspace)
    raise AssertionError(f"unhandled command: {arguments.command}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    arguments = parser.parse_args(argv)
    try:
        result = _run(arguments)
    except (
        AcquisitionError,
        NormalizationError,
        QueryError,
        OSError,
        sqlite3.Error,
        json.JSONDecodeError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if arguments.json:
        print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        _print_human(arguments.command, result)
    return 0
