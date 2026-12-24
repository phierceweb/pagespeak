"""The conviction log: searches that did not return the section holding the
answer. One JSON object per line, appended and never rewritten.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pw_foundation.exceptions import DataError, NotFoundError, PreconditionError
from pw_foundation.utils.env import resolve_str

from ..utils._jsonl import append_record, read_numbered
from ._qmd_search import SearchHit
from ._verify_doc import delivery_dir

LOG_FILENAME = "convictions.jsonl"
OPEN, RESOLVED = "open", "resolved"
DEFAULT_K = 10
_CONVERSIONS_ENV_VAR = "PAGESPEAK_CONVERSIONS_DIR"
_SECTIONS = "sections"
_SECTIONS_INDEX = "INDEX.md"
_GOLD_QUERY_TYPE = "semantic"

Record = dict[str, Any]


def conversions_dir() -> Path:
    named = resolve_str(None, _CONVERSIONS_ENV_VAR)
    return Path(named) if named else Path.cwd() / "conversions"


def log_path() -> Path:
    return conversions_dir() / LOG_FILENAME


def doc_folder(section_file: Path) -> Path:
    """The document folder a section file belongs to: the parent of its
    `sections` folder (the one holding `INDEX.md`, when a section folder is
    itself named `sections`); the file's own folder when it has none."""
    candidates = [p for p in section_file.parents if p.name == _SECTIONS]
    for candidate in candidates:
        if (candidate / _SECTIONS_INDEX).is_file():
            return candidate.parent
    return candidates[0].parent if candidates else section_file.parent


def delivered_copy(section_file: Path) -> Path | None:
    """The copy `deliver` made of a section file in a working folder
    (`…/out/<doc>/…` → `…/delivery/<doc>/…`), when it is there."""
    doc = doc_folder(section_file)
    delivery = delivery_dir(doc)
    if delivery is None:
        return None
    copy = delivery / section_file.relative_to(doc)
    return copy if os.path.isfile(copy) else None


def rank_of(expected: Path, hits: Sequence[SearchHit]) -> int | None:
    """Where `expected` came among `hits`, or None."""
    for hit in hits:
        if _same_file(hit.file, expected):
            return hit.rank
    return None


def _same_file(found: str, expected: Path) -> bool:
    try:
        return os.path.samefile(found, expected)
    except OSError:
        return found == str(expected)


def new_record(
    *,
    query: str,
    expected: Path,
    k: int,
    collection: str | None,
    hits: Sequence[SearchHit] | None,
    cause: str | None,
    note: str | None,
    version: str,
    taken_ids: Collection[str] = (),
) -> Record:
    """An open record. `hits` is None for a conviction recorded without a search."""
    real = expected.resolve()
    # The document is named as typed: a delivery link keeps its own name.
    typed = Path(os.path.abspath(expected))
    rank = None
    if hits is not None:
        rank = rank_of(real, hits)
        copy = delivered_copy(typed) if rank is None else None
        if copy is not None:
            rank = rank_of(copy, hits)
    return {
        "id": _new_id(taken_ids),
        "time": _utc_now(),
        "status": OPEN,
        "query": query,
        "expected": str(expected),
        "expected_path": str(real),
        "doc": doc_folder(typed).name,
        "collection": collection,
        "k": k,
        "searched": hits is not None,
        "rank": rank,
        "results": [asdict(hit) for hit in hits or ()],
        "cause": cause,
        "note": note,
        "pagespeak_version": version,
    }


def append(path: Path, record: Record) -> None:
    """Add one line to the log; no existing line is touched."""
    append_record(path, record)


def read_lines(path: Path) -> list[Record]:
    """Every line of the log, in order. A missing log is an empty one.

    Raises:
        DataError: a line is not a JSON object carrying an `id`.
    """
    lines: list[Record] = []
    for number, record in read_numbered(path):
        if not isinstance(record.get("id"), str):
            raise DataError(f"{path}:{number} is not a conviction record (no id)")
        lines.append(record)
    return lines


def fold(lines: Iterable[Record]) -> list[Record]:
    """One record per id, in the order first recorded; a later `resolved`
    line with the same id closes it."""
    by_id: dict[str, Record] = {}
    for line in lines:
        record = by_id.get(line["id"])
        if record is None:
            by_id[line["id"]] = dict(line)
        elif line.get("status") == RESOLVED:
            record.update(
                status=RESOLVED,
                resolved_time=line.get("time"),
                resolved_by=line.get("resolved_by"),
            )
    return list(by_id.values())


def find_open(path: Path, conviction_id: str) -> Record:
    """The open record with this id.

    Raises:
        NotFoundError: the log holds no such id.
        PreconditionError: the record is already resolved.
    """
    for record in fold(read_lines(path)):
        if record["id"] == conviction_id:
            if record.get("status") == RESOLVED:
                raise PreconditionError(f"conviction {conviction_id} is already resolved")
            return record
    raise NotFoundError(f"no conviction {conviction_id} in {path}")


def resolve(path: Path, conviction_id: str, *, by: str, version: str) -> Record:
    """Close an open record by appending its `resolved` line."""
    find_open(path, conviction_id)
    line: Record = {
        "id": conviction_id,
        "time": _utc_now(),
        "status": RESOLVED,
        "resolved_by": by,
        "pagespeak_version": version,
    }
    append(path, line)
    return line


def gold_fixture(convictions: Iterable[Record], *, description: str) -> Record:
    """The records as a `qmd bench` fixture, one query per (query, expected file)."""
    queries: list[Record] = []
    seen: set[tuple[str, str]] = set()
    collections: set[str | None] = set()
    for record in convictions:
        if not record.get("query") or not record.get("expected_path"):
            continue
        expected = Path(record["expected_path"])
        # From the document's folder down: a bare file name matches every file of that name.
        relative = expected.relative_to(doc_folder(expected).parent).as_posix()
        key = (record["query"], relative.lower())
        if key in seen:
            continue
        seen.add(key)
        collections.add(record.get("collection"))
        queries.append(
            {
                "id": record["id"],
                "query": record["query"],
                "type": _GOLD_QUERY_TYPE,
                "description": record.get("note") or record.get("cause") or "",
                "expected_files": [relative],
                "expected_in_top_k": record.get("k") or DEFAULT_K,
            }
        )
    fixture: Record = {"description": description, "version": 1}
    only = next(iter(collections)) if len(collections) == 1 else None
    if only:
        fixture["collection"] = only
    fixture["queries"] = queries
    return fixture


def _new_id(taken: Collection[str]) -> str:
    while True:
        candidate = uuid.uuid4().hex[:8]
        if candidate not in taken:
            return candidate


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
