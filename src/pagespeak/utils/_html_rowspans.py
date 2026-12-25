"""Write a table cell that covers several rows into each of them.

markitdown reads ``colspan`` and not ``rowspan``, so the rows under a merged cell come out one
column to the left. A copy of the cell in every row it covers keeps the columns and lets each row
be read on its own. A cell at the right edge, such as a note beside the whole table, can stay in
the first of its rows only.
"""

from __future__ import annotations

import copy

from bs4 import BeautifulSoup
from bs4.element import Tag

# The widest cell markitdown writes.
_MAX_SPAN = 1000


def repeat_merged_cells(soup: BeautifulSoup) -> int:
    """Copy each merged cell down its row group; return how many copies stay."""
    groups: dict[int, Tag] = {}
    for cell in soup.find_all(["td", "th"], attrs={"rowspan": True}):
        row = cell.parent
        if row is not None and row.name == "tr" and row.parent is not None:
            groups[id(row.parent)] = row.parent
    return sum(_fill_group(group) for group in groups.values())


def _fill_group(group: Tag) -> int:
    rows = group.find_all("tr", recursive=False)
    # Column -> the cell above that reaches down to this row, and how many rows it still covers.
    held: dict[int, tuple[Tag, int]] = {}
    copy_of: dict[int, int] = {}
    for row in rows:
        below: dict[int, tuple[Tag, int]] = {}
        own = iter(row.find_all(["td", "th"], recursive=False))
        cell = next(own, None)
        col = 0
        while cell is not None or any(c >= col for c in held):
            if col in held:
                source, left = held[col]
                twin = _twin(source)
                if cell is None:
                    row.append(twin)
                else:
                    cell.insert_before(twin)
                copy_of[id(twin)] = id(source)
                if left > 1:
                    below[col] = (source, left - 1)
                col += _span(source, "colspan")
            elif cell is not None:
                rows_down = _span(cell, "rowspan")
                if rows_down > 1:
                    below[col] = (cell, rows_down - 1)
                col += _span(cell, "colspan")
                cell = next(own, None)
            else:
                row.append(Tag(name="td"))
                col += 1
        held = below
    if group.name == "thead":
        return len(copy_of)
    dropped = _drop_repeated_notes(rows, copy_of)
    if _opens_table(rows[0]):
        dropped += _drop_repeated_notes(rows[1:], copy_of)
    return len(copy_of) - dropped


def _drop_repeated_notes(rows: list[Tag], copy_of: dict[int, int]) -> int:
    """Drop the copies of a cell that ends the first of `rows` when they end all the others."""
    lines = [row.find_all(["td", "th"], recursive=False) for row in rows]
    dropped = 0
    while lines and all(len(line) > 1 for line in lines):
        note, *below = [line.pop() for line in lines]
        if {copy_of.get(id(cell)) for cell in below} != {id(note)}:
            break
        for twin in below:
            twin.decompose()
        dropped += len(below)
    return dropped


def _opens_table(row: Tag) -> bool:
    table = row.find_parent("table")
    return table is not None and table.find("tr") is row


def _twin(cell: Tag) -> Tag:
    """A copy of `cell` without its pictures: each stays in the text once."""
    twin = copy.copy(cell)
    for picture in twin.find_all("img"):
        picture.decompose()
    return twin


def _span(cell: Tag, attr: str) -> int:
    value = str(cell.get(attr, ""))
    return min(max(int(value), 1), _MAX_SPAN) if value.isdecimal() else 1
