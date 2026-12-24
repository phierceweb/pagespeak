from __future__ import annotations

import random
import re

import pytest

from pagespeak.services import _scalpel as sc
from pagespeak.services._heading_normalize import _apply_normalization, _extract_headings
from pagespeak.services._toc import regenerate_toc

DOC = """# Manual

intro

## Contents

```bash
# Contents
## Setup
```

## Setup

### Wiring

#### Colours

## Note

text

### Note

## Care
"""


def _lines(md: str) -> list[str]:
    return md.splitlines()


def _entry(change: sc.Change) -> dict:
    return {
        "text": change.text,
        "occurrence": change.occurrence,
        "old_level": change.old_level,
        "new_level": change.new_level,
        "subtree": change.subtree,
    }


def test_promote_and_demote_move_one_heading_and_no_other_line() -> None:
    promoted, (change,) = sc.edit(DOC, "promote", "Contents")
    assert (change.line, change.old_level, change.new_level, change.occurrence) == (5, 2, 1, 1)
    assert change.lines == ((5, "## Contents", "# Contents"),)
    before, after = _lines(DOC), _lines(promoted)
    assert after[4] == "# Contents"
    assert [a for i, a in enumerate(after) if i != 4] == [b for i, b in enumerate(before) if i != 4]

    demoted, (change,) = sc.edit(DOC, "demote", "Care", levels=3)
    assert _lines(demoted)[-1] == "##### Care" and change.new_level == 5


def test_a_hash_line_inside_a_code_fence_is_never_matched() -> None:
    edited, changes = sc.edit(DOC, "demote", "Contents", every=True)
    assert [c.line for c in changes] == [5]
    assert _lines(edited)[7:9] == ["# Contents", "## Setup"]
    fenced_only = "```\n# Only here\n```\n"
    with pytest.raises(sc.ScalpelRefusal, match="no heading line has exactly this text"):
        sc.edit(fenced_only, "promote", "Only here")


def test_repeated_text_is_refused_with_its_lines_until_one_is_picked() -> None:
    with pytest.raises(sc.ScalpelRefusal) as refused:
        sc.edit(DOC, "promote", "Note")
    message = str(refused.value)
    assert "2 heading lines have this text" in message and "--all" in message
    assert "1. line 18: ## Note" in message and "2. line 22: ### Note" in message

    by_occurrence, (change,) = sc.edit(DOC, "promote", "Note", occurrence=2)
    assert (change.line, change.occurrence) == (22, 2)
    assert _lines(by_occurrence)[21] == "## Note" and _lines(by_occurrence)[17] == "## Note"
    by_line, (change,) = sc.edit(DOC, "promote", "Note", line=22)
    assert by_line == by_occurrence and change.occurrence == 2
    first, (change,) = sc.edit(DOC, "promote", "Note", line=18)
    assert (change.line, change.occurrence) == (18, 1)
    assert _lines(first)[17] == "# Note" and _lines(first)[21] == "### Note"


@pytest.mark.parametrize(("count", "tail"), [(10, "line 10: ## Part 10"), (13, "  … and 3 more")])
def test_a_text_no_heading_has_lists_at_most_ten_close_ones(count: int, tail: str) -> None:
    md = "".join(f"## Part {n}\n" for n in range(1, count + 1))
    with pytest.raises(sc.ScalpelRefusal) as refused:
        sc.edit(md, "promote", "part")
    listed = str(refused.value).splitlines()
    assert listed[1:11] == [f"  line {n}: ## Part {n}" for n in range(1, 11)]
    assert listed[-1].endswith(tail) and len(listed) == 11 + (count > 10)


@pytest.mark.parametrize(
    ("picks", "said"),
    [
        ({"occurrence": 3}, "--occurrence 3: 2 heading line(s) have this text"),
        ({"line": 20}, "line 20 is not a heading with this text"),
        ({"occurrence": 1, "line": 18}, "not both"),
        ({"occurrence": 1, "every": True}, "--all changes every heading line"),
    ],
)
def test_a_pick_that_names_no_heading_is_refused(picks: dict, said: str) -> None:
    with pytest.raises(sc.ScalpelRefusal, match=re.escape(said)):
        sc.edit(DOC, "promote", "Note", **picks)


def test_all_changes_every_heading_line_with_the_text_one_entry_each() -> None:
    edited, changes = sc.edit(DOC, "demote", "Note", every=True)
    assert [(c.occurrence, c.line, c.old_level, c.new_level) for c in changes] == [
        (1, 18, 2, 3),
        (2, 22, 3, 4),
    ]
    assert _lines(edited)[17] == "### Note" and _lines(edited)[21] == "#### Note"


def test_no_match_is_refused_with_the_closest_headings() -> None:
    with pytest.raises(sc.ScalpelRefusal) as refused:
        sc.edit(DOC, "promote", "wiring")
    assert "no heading line has exactly this text: 'wiring'" in str(refused.value)
    assert "line 14: ### Wiring" in str(refused.value)
    with pytest.raises(sc.ScalpelRefusal) as refused:
        sc.edit(DOC, "promote", "Absent")
    assert "Closest" not in str(refused.value)


def test_a_move_past_level_one_or_six_is_refused() -> None:
    with pytest.raises(sc.ScalpelRefusal, match="line 1 is at level 1; raising it 1 would pass"):
        sc.edit(DOC, "promote", "Manual")
    with pytest.raises(sc.ScalpelRefusal, match="raising it 2 would pass level 1"):
        sc.edit(DOC, "promote", "Setup", levels=2)
    with pytest.raises(sc.ScalpelRefusal) as refused:
        sc.edit(DOC, "demote", "Colours", levels=3)
    assert "would pass level 6" in str(refused.value)
    assert "pagespeak scalpel dehead" in str(refused.value)
    six, _ = sc.edit(DOC, "demote", "Colours", levels=2)
    assert "###### Colours" in _lines(six)


def test_subtree_moves_the_headings_under_it_and_stops_at_the_next_peer() -> None:
    edited, (change,) = sc.edit(DOC, "demote", "Setup", subtree=True)
    assert change.subtree is True
    assert change.lines == (
        (12, "## Setup", "### Setup"),
        (14, "### Wiring", "#### Wiring"),
        (16, "#### Colours", "##### Colours"),
    )
    after = _lines(edited)
    assert after[17] == "## Note" and after[8] == "## Setup"
    alone, (change,) = sc.edit(DOC, "demote", "Setup")
    assert len(change.lines) == 1 and _lines(alone)[13] == "### Wiring"


def test_subtree_refuses_when_a_child_would_pass_a_bound() -> None:
    with pytest.raises(sc.ScalpelRefusal, match=r"--subtree would move line 16 \(#### Colours\)"):
        sc.edit(DOC, "demote", "Setup", levels=3, subtree=True)


def test_closing_hashes_are_part_of_the_heading_text() -> None:
    md = "## Title ##\n\nbody\n"
    with pytest.raises(sc.ScalpelRefusal) as refused:
        sc.edit(md, "demote", "Title")
    assert "line 1: ## Title ##" in str(refused.value)
    edited, _ = sc.edit(md, "demote", "Title ##")
    assert edited == "### Title ##\n\nbody\n"


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_an_edit_keeps_every_other_byte(ending: str) -> None:
    md = ending.join(["text  ", "##   Spaced out   ", "", "\ttabbed", "last line, no newline"])
    edited, _ = sc.edit(md, "promote", "Spaced out")
    assert edited == ending.join(
        ["text  ", "# Spaced out", "", "\ttabbed", "last line, no newline"]
    )


@pytest.mark.parametrize(
    "heading", ["## 12 INSTALLATION", "### Note   ", "#  Spaced", "## Title ##"]
)
def test_dehead_writes_the_line_the_pipeline_writes(heading: str) -> None:
    md = f"before\n\n{heading}\n\n### Under it\n\nafter\n"
    text = _extract_headings(md)[0].text
    edited, (change,) = sc.edit(md, "dehead", text)
    assert (change.new_level, change.old_level) == (0, heading.count("#", 0, heading.index(" ")))
    pipeline = _apply_normalization(md, _extract_headings(md), {1: 0})
    assert _lines(edited) == _lines(pipeline)
    assert _lines(edited)[2] == text and _lines(edited)[4] == "### Under it"
    assert edited.endswith("after\n")


@pytest.mark.parametrize(
    ("heading", "plain"),
    [("## 1. Setup", "1. Setup"), ("## - note", "- note"), ("## > quote", "> quote")],
)
def test_dehead_writes_text_that_then_reads_as_a_list_item_bullet_or_quote(
    heading: str, plain: str
) -> None:
    edited, _ = sc.edit(f"intro\n\n{heading}\n\nbody\n", "dehead", plain)
    assert edited == f"intro\n\n{plain}\n\nbody\n"


def test_dehead_all_makes_every_one_plain_and_each_entry_replays_alone() -> None:
    edited, changes = sc.edit(DOC, "dehead", "Note", every=True)
    assert [(c.occurrence, c.line, c.old_level) for c in changes] == [(1, 18, 2), (2, 22, 3)]
    assert _lines(edited)[17] == "Note" and _lines(edited)[21] == "Note"
    replayed, statuses = sc.replay(DOC, [_entry(c) for c in changes])
    assert replayed == edited and statuses == [sc.APPLIED, sc.APPLIED]


def test_replay_over_a_regenerated_file_applies_each_entry_once() -> None:
    edited, first = sc.edit(DOC, "demote", "Setup", subtree=True)
    edited, second = sc.edit(edited, "promote", "Note", occurrence=2)
    edited, third = sc.edit(edited, "dehead", "Care")
    entries = [_entry(c) for c in (*first, *second, *third)]

    replayed, statuses = sc.replay(DOC, entries)
    assert replayed == edited and statuses == [sc.APPLIED] * 3

    again, statuses = sc.replay(edited, entries)
    assert again == edited and statuses == [sc.IN_PLACE] * 3


def test_replay_reports_an_entry_that_no_longer_matches_and_leaves_the_text() -> None:
    entries = [
        {"text": "Gone", "occurrence": 1, "old_level": 2, "new_level": 1, "subtree": False},
        {"text": "Setup", "occurrence": 1, "old_level": 4, "new_level": 5, "subtree": False},
        {"text": "Absent", "occurrence": 1, "old_level": 2, "new_level": 0, "subtree": False},
        {"text": "Care", "occurrence": 2, "old_level": 2, "new_level": 3, "subtree": False},
        {"text": "Setup", "occurrence": 1, "old_level": 2, "new_level": 5, "subtree": True},
        {"text": "Care", "occurrence": 0, "old_level": 2, "new_level": 3, "subtree": False},
    ]
    replayed, statuses = sc.replay(DOC, entries)
    assert replayed == DOC and statuses == [sc.NO_MATCH] * 6


def test_replay_does_not_take_a_fenced_line_for_a_heading_made_plain() -> None:
    md = "```\nNote\n```\n"
    entry = {"text": "Note", "occurrence": 1, "old_level": 2, "new_level": 0, "subtree": False}
    assert sc.replay(md, [entry]) == (md, [sc.NO_MATCH])
    assert sc.replay("Note\n", [entry]) == ("Note\n", [sc.IN_PLACE])


def test_occurrence_counts_a_plain_line_with_the_same_text() -> None:
    md = "Note\n\n## Note\n\n## Note\n"
    _, (change,) = sc.edit(md, "demote", "Note", occurrence=1)
    assert (change.occurrence, change.line) == (2, 3)


def test_replay_over_the_edited_file_leaves_the_repeated_heading_that_was_not_picked() -> None:
    md = "## Note\n\nbody\n\n## Note\n"
    edited, changes = sc.edit(md, "dehead", "Note", occurrence=1)
    entries = [_entry(c) for c in changes]
    assert sc.replay(edited, entries) == (edited, [sc.IN_PLACE])
    assert sc.replay(md, entries) == (edited, [sc.APPLIED])


_BASE = (
    "# Top\n\n## Note\n\nNote\n\n### Note\n\n## Other\n\n#### Deep\n\n"
    "## Note\n\n```\n## Note\n```\n\n### Deep\n"
)


def _random_edits(rng: random.Random, *, once_per_line: bool) -> tuple[str, list[dict]]:
    """A run of edits to `_BASE` as scalpel makes them: the text they leave and their log.
    `once_per_line` drops an edit that would rewrite a line an earlier one rewrote."""
    md, entries, rewritten = _BASE, [], set()
    for _ in range(rng.randint(1, 6)):
        text = rng.choice(["Note", "Other", "Deep", "Top"])
        count = sum(h.text == text for h in _extract_headings(md))
        if not count:
            continue
        pick = {"every": True} if rng.random() < 0.2 else {"occurrence": rng.randint(1, count)}
        op = rng.choice(["promote", "demote", "dehead"])
        try:
            edited, changes = sc.edit(
                md, op, text, levels=rng.randint(1, 2), subtree=rng.random() < 0.3, **pick
            )
        except sc.ScalpelRefusal:
            continue
        numbers = {number for c in changes for number, _, _ in c.lines}
        if once_per_line and numbers & rewritten:
            continue
        rewritten |= numbers
        md, entries = edited, entries + [_entry(c) for c in changes]
    return md, entries


_AFTER_CONTENTS = """# Manual

## Table of Contents

| Setup | 3 |
| Care | 9 |

## Setup

- a step
- another step

## A heading of more than eight words is never taken for an entry

## Care

text
"""


_LONG_AFTER_CONTENTS = (
    "## Table of Contents\n\n- x\n## This heading ends the list and runs past eight words\n\nt\n"
)
_HEADINGS_NEAR_CONTENTS = [
    (md, h.text, h.line_index)
    for md in (_AFTER_CONTENTS, _LONG_AFTER_CONTENTS)
    for h in _extract_headings(md)
]


@pytest.mark.parametrize(("md", "text", "at"), _HEADINGS_NEAR_CONTENTS)
def test_dehead_is_refused_exactly_where_the_rebuild_would_drop_the_line(
    md: str, text: str, at: int
) -> None:
    lines = md.splitlines(keepends=True)
    by_hand = "".join(lines[:at] + [text + "\n"] + lines[at + 1 :])
    dropped = text not in regenerate_toc(by_hand).splitlines()
    assert dropped == (text == "Setup")
    if dropped:
        with pytest.raises(sc.ScalpelRefusal, match=r"line 8 .*table of contents"):
            sc.edit(md, "dehead", text)
    else:
        assert sc.edit(md, "dehead", text)[0] == by_hand


@pytest.mark.parametrize(
    ("text", "refused"),
    [
        ("- Press the button and wait for it to stop.", True),
        ("1. Press the button and wait for it to stop.", True),
        ("| Press the button and wait for it to stop. | 4 |", True),
        ("Setup of the unit before its first use each day .....", True),
        ("Setup and care of the unit in daily use 12", True),
        ("one two three four five six seven eight", True),
        ("It ends here.", False),
        ("Does it end?", False),
        ("one two three four five six seven eight nine", False),
    ],
)
def test_dehead_after_a_contents_list_follows_what_the_rebuild_would_drop(
    text: str, refused: bool
) -> None:
    md = f"## Table of Contents\n\n- x\n\n## {text}\n\nbody text that ends the list here.\n"
    by_hand = md.replace(f"## {text}\n", f"{text}\n")
    assert (text not in regenerate_toc(by_hand).splitlines()) == refused
    if refused:
        with pytest.raises(sc.ScalpelRefusal, match="table of contents"):
            sc.edit(md, "dehead", text)
    else:
        assert sc.edit(md, "dehead", text)[0] == by_hand


@pytest.mark.parametrize(("op", "moved"), [("promote", "# Setup"), ("demote", "### Setup")])
def test_the_heading_after_the_contents_list_can_still_be_raised_and_lowered(
    op: str, moved: str
) -> None:
    edited, _ = sc.edit(_AFTER_CONTENTS, op, "Setup")
    assert edited.splitlines()[7] == moved


def test_dehead_all_is_refused_whole_when_one_pick_ends_the_contents_list() -> None:
    md = "## Table of Contents\n\n- x\n\n## Note\n\ntext\n\n## Note\n"
    with pytest.raises(sc.ScalpelRefusal, match="table of contents"):
        sc.edit(md, "dehead", "Note", every=True)
    assert sc.edit(md, "dehead", "Note", occurrence=2)[0].endswith("\nNote\n")


def test_replay_leaves_a_heading_that_dehead_would_now_refuse() -> None:
    entry = {"text": "Setup", "occurrence": 1, "old_level": 2, "new_level": 0, "subtree": False}
    assert sc.replay(_AFTER_CONTENTS, [entry]) == (_AFTER_CONTENTS, [sc.NO_MATCH])
    assert sc.replay(_AFTER_CONTENTS, [{**entry, "text": "Care"}])[1] == [sc.APPLIED]


def test_replay_over_the_regenerated_text_remakes_any_run_of_edits() -> None:
    rng = random.Random(28)
    for _ in range(500):
        edited, entries = _random_edits(rng, once_per_line=False)
        assert sc.replay(_BASE, entries) == (edited, [sc.APPLIED] * len(entries))


def test_replay_over_the_edited_text_changes_nothing_when_each_line_was_edited_once() -> None:
    rng = random.Random(82)
    for _ in range(500):
        edited, entries = _random_edits(rng, once_per_line=True)
        assert sc.replay(edited, entries) == (edited, [sc.IN_PLACE] * len(entries))
