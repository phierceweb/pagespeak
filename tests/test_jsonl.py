from __future__ import annotations

from pathlib import Path

import pytest
from pw_foundation.exceptions import DataError

from pagespeak.utils._jsonl import append_record, read_numbered

# Characters `str.splitlines` breaks a line on; `json.dumps` writes the last three unescaped.
_LINE_BREAKERS = [
    "\x0b",
    "\x0c",
    "\x1c",
    "\x1d",
    "\x1e",
    "\r",
    "\n",
    "\r\n",
    "\x85",
    "\u2028",
    "\u2029",
]


def test_a_missing_log_reads_as_empty(tmp_path: Path) -> None:
    assert read_numbered(tmp_path / "log.jsonl") == []


def test_append_adds_one_line_and_touches_no_other(tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"

    append_record(log, {"n": 1})
    first = log.read_bytes()
    append_record(log, {"n": 2, "text": "é"})

    assert log.read_bytes().startswith(first)
    assert log.read_text(encoding="utf-8").splitlines() == ['{"n": 1}', '{"n": 2, "text": "é"}']
    assert read_numbered(log) == [(1, {"n": 1}), (2, {"n": 2, "text": "é"})]


def test_append_starts_a_new_line_when_the_log_ends_mid_line(tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"
    log.write_text('{"n": 1}', encoding="utf-8")

    append_record(log, {"n": 2})

    assert read_numbered(log) == [(1, {"n": 1}), (2, {"n": 2})]


@pytest.mark.parametrize("breaker", _LINE_BREAKERS)
def test_a_value_holding_a_line_breaking_character_reads_back_as_one_record(
    tmp_path: Path, breaker: str
) -> None:
    log = tmp_path / "log.jsonl"
    first, second = {"query": f"gain{breaker}stage", "note": breaker}, {"query": "after"}

    append_record(log, first)
    append_record(log, second)

    assert read_numbered(log) == [(1, first), (2, second)]


def test_blank_lines_are_skipped_and_still_counted(tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"
    log.write_bytes(b'\n{"n": 1}\r\n \t\n{"n": 2}\n\n')

    assert read_numbered(log) == [(2, {"n": 1}), (4, {"n": 2})]


@pytest.mark.parametrize(
    "line", [b"not json", b"[]", b'"text"', b"7", b"null", b"{", b"\xff\xfe", b'{"a": 1}{"b": 2}']
)
def test_a_line_that_is_not_a_json_object_is_refused_with_its_number(
    tmp_path: Path, line: bytes
) -> None:
    log = tmp_path / "log.jsonl"
    log.write_bytes(b'{"n": 1}\n\n' + line + b'\n{"n": 2}\n')

    with pytest.raises(DataError) as refusal:
        read_numbered(log)

    assert str(refusal.value) == f"{log}:3 is not a JSON object"
