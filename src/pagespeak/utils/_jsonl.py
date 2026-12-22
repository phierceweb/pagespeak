"""Append-only JSON-lines logs: add a record, read every record."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pw_foundation.exceptions import DataError


def append_record(path: Path, record: dict[str, Any]) -> None:
    """Add one line to the log; no existing line is touched."""
    lead = "\n" if _ends_mid_line(path) else ""
    with path.open("a", encoding="utf-8") as log:
        log.write(lead + json.dumps(record, ensure_ascii=False) + "\n")


def read_numbered(path: Path) -> list[tuple[int, dict[str, Any]]]:
    """Every record of the log with its line number, in order. A missing log
    is an empty one.

    Raises:
        DataError: a line is not a JSON object.
    """
    if not path.exists():
        return []
    records: list[tuple[int, dict[str, Any]]] = []
    # Split on the writer's line end alone: a value can hold U+2028 or U+0085 unescaped.
    for number, line in enumerate(path.read_bytes().split(b"\n"), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line.decode("utf-8"))
        except ValueError as e:
            raise DataError(f"{path}:{number} is not a JSON object") from e
        if not isinstance(record, dict):
            raise DataError(f"{path}:{number} is not a JSON object")
        records.append((number, record))
    return records


def _ends_mid_line(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open("rb") as log:
        log.seek(0, 2)
        if log.tell() == 0:
            return False
        log.seek(-1, 2)
        return log.read(1) != b"\n"
