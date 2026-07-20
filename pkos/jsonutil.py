"""Canonical JSON serialization shared by durable PKOS records."""

import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Serialize JSON deterministically without insignificant whitespace."""
    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
