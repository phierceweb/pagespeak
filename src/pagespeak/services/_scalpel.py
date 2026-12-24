"""A hand edit to one heading: raise it, lower it, or make it a plain line.

Pure: markdown in, markdown and one `Change` per heading picked out. Only the
heading lines moved are rewritten; every other byte of the text is kept.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pw_foundation.exceptions import InvalidInputError

from ._fences import fence_flags
from ._heading_normalize import _extract_headings, _HeadingRecord
from ._toc import contents_block

Operation = Literal["promote", "demote", "dehead"]
PLAIN_LINE = 0
MIN_LEVEL, MAX_LEVEL = 1, 6
APPLIED, IN_PLACE, NO_MATCH = "applied", "already in place", "no longer matching"
_MAX_CANDIDATES = 10


class ScalpelRefusal(InvalidInputError):
    """The edit cannot be made as asked."""


@dataclass(frozen=True)
class Change:
    """One heading picked and moved.

    `occurrence` counts every line holding exactly this text, heading or plain,
    from the top: the number stays the line's own when another is made plain.
    `lines` holds each line rewritten (the heading, then its children under
    `subtree`) as (number, before, after).
    """

    op: Operation
    text: str
    occurrence: int
    line: int
    old_level: int
    new_level: int
    subtree: bool
    lines: tuple[tuple[int, str, str], ...]


def edit(
    md: str,
    op: Operation,
    text: str,
    *,
    occurrence: int | None = None,
    line: int | None = None,
    every: bool = False,
    levels: int = 1,
    subtree: bool = False,
) -> tuple[str, list[Change]]:
    """Move the heading whose text is exactly `text`.

    `every` moves each heading line with that text. Each `Change` can be
    replayed on its own in the order given.

    Raises:
        ScalpelRefusal: no such heading, several with nothing to pick one, a
            move past level 1 or 6, or a `dehead` of the heading that ends the
            contents block.
    """
    if every and (occurrence is not None or line is not None):
        raise ScalpelRefusal("--all changes every heading line with this text; drop the pick")
    if occurrence is not None and line is not None:
        raise ScalpelRefusal("pick the heading with --occurrence or --line, not both")
    headings = _extract_headings(md)
    matches = [h for h in headings if h.text == text]
    if not matches:
        raise ScalpelRefusal(_no_match(text, headings))
    if every:
        # A line made plain leaves the count, so the next one is first again.
        picks = [1] * len(matches) if op == "dehead" else list(range(1, len(matches) + 1))
    else:
        picks = [_pick(matches, occurrence, line)]
    changes: list[Change] = []
    moved: set[int] = set()
    for pick in picks:
        headings = _extract_headings(md)
        target = [h for h in headings if h.text == text][pick - 1]
        if target.line_index + 1 in moved:  # under --subtree, with a pick above it
            continue
        holding = [index for index, _ in _holding(md, text, headings)]
        new_level = _new_level(op, target, levels)
        md, rewritten = _move(md, headings, target, new_level, subtree=subtree)
        moved.update(number for number, _, _ in rewritten)
        if op == "dehead":
            _refuse_a_contents_entry(md, target)
        changes.append(
            Change(
                op=op,
                text=text,
                occurrence=holding.index(target.line_index) + 1,
                line=target.line_index + 1,
                old_level=target.level,
                new_level=new_level,
                subtree=subtree,
                lines=rewritten,
            )
        )
    return md, changes


def replay(md: str, entries: Sequence[Mapping[str, Any]]) -> tuple[str, list[str]]:
    """Make logged edits again, in order. Returns the text and one status per
    entry: applied, already in place, or no longer matching.

    An entry's line is the one at its occurrence among the lines holding its
    text. It is applied when that line is a heading at the level the entry
    moved it from and `edit` would still make the move, and already in place
    when it is at the level moved to.
    """
    statuses: list[str] = []
    for entry in entries:
        headings = _extract_headings(md)
        holding = _holding(md, entry["text"], headings)
        occurrence, old_level = entry["occurrence"], entry["old_level"]
        status = NO_MATCH
        if 0 < occurrence <= len(holding):
            index, level = holding[occurrence - 1]
            if level == entry["new_level"]:
                status = IN_PLACE
            elif level == old_level and level != PLAIN_LINE:
                target = next(h for h in headings if h.line_index == index)
                try:
                    moved, _ = _move(
                        md, headings, target, entry["new_level"], subtree=bool(entry.get("subtree"))
                    )
                    if entry["new_level"] == PLAIN_LINE:
                        _refuse_a_contents_entry(moved, target)
                except ScalpelRefusal:  # `edit` would refuse it now
                    pass
                else:
                    md, status = moved, APPLIED
        statuses.append(status)
    return md, statuses


def _pick(matches: Sequence[_HeadingRecord], occurrence: int | None, line: int | None) -> int:
    where = "\n" + _listing(matches)
    if line is not None:
        for number, heading in enumerate(matches, 1):
            if heading.line_index + 1 == line:
                return number
        raise ScalpelRefusal(f"line {line} is not a heading with this text. It is on:{where}")
    if occurrence is not None:
        if not 1 <= occurrence <= len(matches):
            raise ScalpelRefusal(
                f"--occurrence {occurrence}: {len(matches)} heading line(s) have this text:{where}"
            )
        return occurrence
    if len(matches) > 1:
        raise ScalpelRefusal(
            f"{len(matches)} heading lines have this text. Pick one with --occurrence N or "
            f"--line N, or change every one with --all:{where}"
        )
    return 1


def _new_level(op: Operation, target: _HeadingRecord, levels: int) -> int:
    if op == "dehead":
        return PLAIN_LINE
    new_level = target.level - levels if op == "promote" else target.level + levels
    where = f"line {target.line_index + 1} is at level {target.level}"
    if new_level < MIN_LEVEL:
        raise ScalpelRefusal(f"{where}; raising it {levels} would pass level {MIN_LEVEL}")
    if new_level > MAX_LEVEL:
        raise ScalpelRefusal(
            f"{where}; lowering it {levels} would pass level {MAX_LEVEL}. To make it a plain "
            f"line, use `pagespeak scalpel dehead`"
        )
    return new_level


def _refuse_a_contents_entry(edited: str, target: _HeadingRecord) -> None:
    """A plain line inside the contents block goes when the rebuild writes its
    own contents list over the block."""
    block = contents_block(edited.splitlines())
    if block is not None and block[0] < target.line_index < block[1]:
        raise ScalpelRefusal(
            f"line {target.line_index + 1} comes straight after the table of contents: as a "
            "plain line it can be taken for a contents entry when the document is rebuilt, and "
            "the rebuild's own contents list is then written over it. Leave it a heading"
        )


def _move(
    md: str,
    headings: Sequence[_HeadingRecord],
    target: _HeadingRecord,
    new_level: int,
    *,
    subtree: bool,
) -> tuple[str, tuple[tuple[int, str, str], ...]]:
    moves = [(target, new_level)]
    if subtree and new_level != PLAIN_LINE:
        for child in _children(headings, target):
            level = child.level + new_level - target.level
            if not MIN_LEVEL <= level <= MAX_LEVEL:
                raise ScalpelRefusal(
                    f"--subtree would move line {child.line_index + 1} "
                    f"({'#' * child.level} {child.text}) to level {level}"
                )
            moves.append((child, level))
    kept, bare = md.splitlines(keepends=True), md.splitlines()
    rewritten: list[tuple[int, str, str]] = []
    for heading, level in moves:
        index = heading.line_index
        after = heading.text if level == PLAIN_LINE else f"{'#' * level} {heading.text}"
        rewritten.append((index + 1, bare[index], after))
        kept[index] = after + kept[index][len(bare[index]) :]
    return "".join(kept), tuple(rewritten)


def _children(headings: Sequence[_HeadingRecord], target: _HeadingRecord) -> list[_HeadingRecord]:
    """The headings under `target`: those after it, up to the next heading at its level or above."""
    children: list[_HeadingRecord] = []
    for heading in headings:
        if heading.line_index <= target.line_index:
            continue
        if heading.level <= target.level:
            break
        children.append(heading)
    return children


def _holding(md: str, text: str, headings: Sequence[_HeadingRecord]) -> list[tuple[int, int]]:
    """Every line holding exactly `text`, top to bottom, as (line index, level):
    a heading by its level, a plain line outside a code fence as `PLAIN_LINE`."""
    levels = {h.line_index: h.level for h in headings if h.text == text}
    lines = md.splitlines()
    for index, (line, fenced) in enumerate(zip(lines, fence_flags(lines), strict=True)):
        if line == text and not fenced:
            levels.setdefault(index, PLAIN_LINE)
    return sorted(levels.items())


def _listing(headings: Sequence[_HeadingRecord], *, numbered: bool = True) -> str:
    return "\n".join(
        f"  {f'{number}. ' if numbered else ''}line {h.line_index + 1}: {'#' * h.level} {h.text}"
        for number, h in enumerate(headings, 1)
    )


def _no_match(text: str, headings: Sequence[_HeadingRecord]) -> str:
    folded = text.casefold()
    close = [h for h in headings if folded in h.text.casefold()]
    message = f"no heading line has exactly this text: {text!r}"
    if not close:
        return message
    more = f"\n  … and {len(close) - _MAX_CANDIDATES} more" if len(close) > _MAX_CANDIDATES else ""
    return f"{message}. Closest:\n{_listing(close[:_MAX_CANDIDATES], numbered=False)}{more}"
