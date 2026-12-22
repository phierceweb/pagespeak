from __future__ import annotations

import json
from pathlib import Path

import pytest
from pw_foundation.exceptions import DataError

import pagespeak.services._scalpel_log as sl
from pagespeak.services._rerun import RERUN_STAGES, invalidate_caches
from pagespeak.services._scalpel import edit

_MD = "# Doc\n\n## Note\n\nbody\n\n## Note\n\nmore\n"


def _lines(out: Path) -> list[str]:
    return sl.log_path(out).read_text(encoding="utf-8").splitlines()


def test_append_writes_one_line_per_heading_changed(tmp_path: Path) -> None:
    _, changes = edit(_MD, "demote", "Note", every=True)

    sl.append(tmp_path, changes, conviction="ab12cd34", version="9.9.9")

    first, second = (json.loads(line) for line in _lines(tmp_path))
    assert first == {
        "time": first["time"],
        "op": "demote",
        "text": "Note",
        "occurrence": 1,
        "line": 3,
        "old_level": 2,
        "new_level": 3,
        "subtree": False,
        "conviction": "ab12cd34",
        "pagespeak_version": "9.9.9",
    }
    assert first["time"].endswith("Z")
    assert (second["occurrence"], second["line"]) == (2, 7)


def test_dehead_is_logged_at_level_zero(tmp_path: Path) -> None:
    _, changes = edit(_MD, "dehead", "Note", occurrence=2)

    sl.append(tmp_path, changes, conviction=None, version="9.9.9")

    entry = json.loads(_lines(tmp_path)[0])
    assert (entry["op"], entry["old_level"], entry["new_level"]) == ("dehead", 2, 0)
    assert entry["conviction"] is None


def test_the_log_only_grows(tmp_path: Path) -> None:
    _, first = edit(_MD, "demote", "Note", occurrence=1)
    sl.append(tmp_path, first, conviction=None, version="9.9.9")
    before = sl.log_path(tmp_path).read_bytes()

    _, second = edit(_MD, "promote", "Note", occurrence=2)
    sl.append(tmp_path, second, conviction=None, version="9.9.9")

    after = sl.log_path(tmp_path).read_bytes()
    assert after.startswith(before)
    assert len(after.splitlines()) == 2


def test_read_returns_what_was_appended_in_order(tmp_path: Path) -> None:
    _, changes = edit(_MD, "dehead", "Note", every=True)
    sl.append(tmp_path, changes, conviction=None, version="9.9.9")

    entries = sl.read(tmp_path)

    assert [(e["op"], e["text"], e["occurrence"], e["new_level"]) for e in entries] == [
        ("dehead", "Note", 1, 0),
        ("dehead", "Note", 2, 0),
    ]


def test_read_of_a_folder_with_no_log_is_empty(tmp_path: Path) -> None:
    assert sl.read(tmp_path) == []


@pytest.mark.parametrize(
    ("line", "complaint"),
    [
        ("not json", "is not a JSON object"),
        ('{"op": "demote", "text": "Note", "occurrence": 1, "old_level": 2}', "new_level"),
        (
            '{"op": "lift", "text": "Note", "occurrence": 1, "old_level": 2, "new_level": 1}',
            "op",
        ),
        (
            '{"op": "demote", "text": 7, "occurrence": 1, "old_level": 2, "new_level": 3}',
            "text",
        ),
        (
            '{"op": "demote", "text": "Note", "occurrence": "1", "old_level": 2, "new_level": 3}',
            "occurrence",
        ),
        (
            '{"op": "demote", "text": "Note", "occurrence": true, "old_level": 2, "new_level": 3}',
            "occurrence",
        ),
    ],
)
def test_read_refuses_a_line_it_cannot_replay(tmp_path: Path, line: str, complaint: str) -> None:
    good = '{"op": "demote", "text": "Note", "occurrence": 1, "old_level": 2, "new_level": 3}'
    sl.log_path(tmp_path).write_text(f"{good}\n{line}\n", encoding="utf-8")

    with pytest.raises(DataError) as refusal:
        sl.read(tmp_path)

    assert f"{sl.LOG_FILENAME}:2" in str(refusal.value)
    assert complaint in str(refusal.value)


def test_deliver_does_not_copy_the_log(tmp_path: Path) -> None:
    from pagespeak.services._deliver import strip_for_delivery
    from tests.fixtures.delivered_docs import _make_doc

    doc = tmp_path / "out" / "manual"
    _make_doc(doc, "manual")
    sl.log_path(doc).write_text("{}\n", encoding="utf-8")

    strip_for_delivery(doc, tmp_path / "delivery" / "manual")

    delivered = {p.name for p in (tmp_path / "delivery" / "manual").rglob("*")}
    assert "manual.md" in delivered
    assert sl.LOG_FILENAME not in delivered


@pytest.mark.parametrize("stage", RERUN_STAGES)
def test_invalidate_at_any_stage_leaves_the_log(tmp_path: Path, stage: str) -> None:
    from tests.fixtures.delivered_docs import _make_doc

    _make_doc(tmp_path, "manual")
    (tmp_path / "manual.structured.md").write_text("structured\n", encoding="utf-8")
    sl.log_path(tmp_path).write_text('{"kept": true}\n', encoding="utf-8")

    deleted = invalidate_caches(tmp_path, stage, "manual")  # type: ignore[arg-type]

    assert deleted, "the stage deleted nothing, so the check proved nothing"
    assert sl.log_path(tmp_path).read_text(encoding="utf-8") == '{"kept": true}\n'
