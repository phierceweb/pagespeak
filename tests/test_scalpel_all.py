from __future__ import annotations

import re

import pytest

from pagespeak.services import _scalpel as sc

# "Note" is on lines 3, 7 and 13. Line 7 is under line 3 and has "Detail" under it.
NESTED = "# Doc\n\n## Note\n\none\n\n### Note\n\n#### Detail\n\ntwo\n\n## Note\n\n### Wiring\n"


def _entry(change: sc.Change) -> dict:
    return {
        "text": change.text,
        "occurrence": change.occurrence,
        "old_level": change.old_level,
        "new_level": change.new_level,
        "subtree": change.subtree,
    }


@pytest.mark.parametrize(
    ("op", "new_level", "moved"),
    [
        ("demote", 3, "# Doc\n\n### Note\n\none\n\n#### Note\n\n##### Detail\n\ntwo\n\n### Note\n\n#### Wiring\n"),
        ("promote", 1, "# Doc\n\n# Note\n\none\n\n## Note\n\n### Detail\n\ntwo\n\n# Note\n\n## Wiring\n"),
    ],
)  # fmt: skip
def test_all_with_subtree_moves_a_heading_under_another_pick_once(
    op: sc.Operation, new_level: int, moved: str
) -> None:
    edited, changes = sc.edit(NESTED, op, "Note", every=True, subtree=True)
    assert edited == moved
    assert [(c.occurrence, c.line, c.old_level, c.new_level) for c in changes] == [
        (1, 3, 2, new_level),
        (3, 13, 2, new_level),
    ]
    assert [[number for number, _, _ in c.lines] for c in changes] == [[3, 7, 9], [13, 15]]


def test_all_with_subtree_logs_what_replay_remakes_and_then_leaves() -> None:
    edited, changes = sc.edit(NESTED, "demote", "Note", every=True, subtree=True)
    entries = [_entry(change) for change in changes]
    assert sc.replay(NESTED, entries) == (edited, [sc.APPLIED, sc.APPLIED])
    assert sc.replay(edited, entries) == (edited, [sc.IN_PLACE, sc.IN_PLACE])


@pytest.mark.parametrize(
    ("md", "op", "levels", "moved"),
    [
        ("#### Note\n\n##### Note\n", "demote", 1, "##### Note\n\n###### Note\n"),
        ("### Note\n\n#### Note\n", "promote", 2, "# Note\n\n## Note\n"),
        (
            "## Note\n\n### Note\n\n#### Note\n",
            "demote",
            1,
            "### Note\n\n#### Note\n\n##### Note\n",
        ),
    ],
)
def test_all_with_subtree_takes_a_nested_pick_that_one_move_keeps_in_range(
    md: str, op: sc.Operation, levels: int, moved: str
) -> None:
    edited, changes = sc.edit(md, op, "Note", every=True, subtree=True, levels=levels)
    assert edited == moved and len(changes) == 1


def test_all_with_subtree_refuses_a_later_pick_by_its_level_in_the_file() -> None:
    md = "#### Note\n\n##### Note\n\n# Other\n\n###### Note\n"
    with pytest.raises(sc.ScalpelRefusal, match=re.escape("line 7 is at level 6; lowering it 1")):
        sc.edit(md, "demote", "Note", every=True, subtree=True)


@pytest.mark.parametrize(
    ("md", "subtree", "moved"),
    [
        ("## Note\n## Note\n", False, "### Note\n### Note\n"),
        ("## Note\n## Note\n", True, "### Note\n### Note\n"),
        ("## Note\n### Detail\n## Note\n", True, "### Note\n#### Detail\n### Note\n"),
    ],
)
def test_all_moves_a_pick_on_the_line_after_a_moved_one(md: str, subtree: bool, moved: str) -> None:
    edited, changes = sc.edit(md, "demote", "Note", every=True, subtree=subtree)
    assert edited == moved and len(changes) == 2


def test_all_without_subtree_still_moves_a_nested_heading_by_its_own_pick() -> None:
    edited, changes = sc.edit(NESTED, "demote", "Note", every=True)
    assert (
        edited
        == "# Doc\n\n### Note\n\none\n\n#### Note\n\n#### Detail\n\ntwo\n\n### Note\n\n### Wiring\n"
    )
    assert [c.line for c in changes] == [3, 7, 13]
