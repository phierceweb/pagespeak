"""The scalpel log: one line per hand edit, kept in the document's folder so
`pagespeak scalpel replay` can make the edits again."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

from pw_foundation.exceptions import DataError

from ..utils._jsonl import append_record, read_numbered
from ._scalpel import Change, Operation

LOG_FILENAME = ".pagespeak-scalpel.jsonl"

Entry = dict[str, Any]
_OPERATIONS = get_args(Operation)
_REPLAYED_INTS = ("occurrence", "old_level", "new_level")


def log_path(out: Path) -> Path:
    return out / LOG_FILENAME


def append(out: Path, changes: Sequence[Change], *, conviction: str | None, version: str) -> None:
    """Add one line per heading changed; no existing line is touched."""
    time = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    for change in changes:
        append_record(
            log_path(out),
            {
                "time": time,
                "op": change.op,
                "text": change.text,
                "occurrence": change.occurrence,
                "line": change.line,
                "old_level": change.old_level,
                "new_level": change.new_level,
                "subtree": change.subtree,
                "conviction": conviction,
                "pagespeak_version": version,
            },
        )


def read(out: Path) -> list[Entry]:
    """Every entry of the folder's log, in order. No log is an empty one.

    Raises:
        DataError: a line is not an entry `replay` can apply.
    """
    path = log_path(out)
    entries: list[Entry] = []
    for number, entry in read_numbered(path):
        wrong = _wrong_field(entry)
        if wrong:
            raise DataError(f"{path}:{number} is not a scalpel entry ({wrong})")
        entries.append(entry)
    return entries


def _wrong_field(entry: Entry) -> str | None:
    if entry.get("op") not in _OPERATIONS:
        return f"op is not one of {', '.join(_OPERATIONS)}"
    if not isinstance(entry.get("text"), str):
        return "text is not a string"
    for key in _REPLAYED_INTS:
        value = entry.get(key)
        if not isinstance(value, int) or isinstance(value, bool):
            return f"{key} is not a whole number"
    return None
