from __future__ import annotations

import pytest
from bs4 import BeautifulSoup

from pagespeak.utils._html_rowspans import repeat_merged_cells


def _grid(table: str) -> list[list[str]]:
    """The cell texts of each row of `table` once its merged cells are repeated."""
    soup = BeautifulSoup(table, "html.parser")
    repeat_merged_cells(soup)
    return [
        [cell.get_text() for cell in row.find_all(["td", "th"], recursive=False)]
        for row in soup.find_all("tr")
    ]


def _row(*cells: str) -> str:
    return "<tr>" + "".join(c if c.startswith("<t") else f"<td>{c}</td>" for c in cells) + "</tr>"


def test_merged_cell_is_written_in_every_row_it_covers() -> None:
    table = (
        "<table>"
        + _row('<td rowspan="4">Fruit</td>', "apple", "1")
        + _row("pear", "2")
        + _row("plum", "3")
        + _row("fig", "5")
        + _row("Leaf", "kale", "4")
        + "</table>"
    )
    assert _grid(table) == [
        ["Fruit", "apple", "1"],
        ["Fruit", "pear", "2"],
        ["Fruit", "plum", "3"],
        ["Fruit", "fig", "5"],
        ["Leaf", "kale", "4"],
    ]


def test_two_equal_tables_are_both_filled() -> None:
    table = "<table>" + _row('<td rowspan="2">Fruit</td>', "apple") + _row("pear") + "</table>"
    assert _grid(table + table) == [["Fruit", "apple"], ["Fruit", "pear"]] * 2


def test_merged_cell_in_the_middle_or_at_the_end_keeps_its_column() -> None:
    table = (
        "<table>"
        + _row("a", '<td rowspan="2">m</td>', "b", '<td rowspan="2">z</td>')
        + _row("c", "d")
        + _row("e", "f", "g", "h")
        + "</table>"
    )
    assert _grid(table)[:2] == [["a", "m", "b", "z"], ["c", "m", "d", "z"]]


def test_row_that_stops_short_of_a_merged_cell_is_padded() -> None:
    head = "<table><thead>" + _row("Drug", "Dose", "When") + "</thead><tbody>"
    rows = _row("a", "1", "weekly") + _row("b", "2", '<td rowspan="2">daily</td>') + _row("c")
    assert _grid(head + rows + "</tbody></table>")[1:] == [
        ["a", "1", "weekly"],
        ["b", "2", "daily"],
        ["c", "", "daily"],
    ]


def test_row_made_only_of_merged_cells_is_filled() -> None:
    top = _row('<td rowspan="2">a</td>', '<td rowspan="2">b</td>')
    table = "<table>" + top + "<tr></tr>" + _row("c", "d") + "</table>"
    assert _grid(table) == [["a", "b"], ["a", "b"], ["c", "d"]]


def test_merged_cell_that_is_also_wide_covers_its_columns() -> None:
    table = (
        "<table>"
        + _row('<td rowspan="2" colspan="2">wide</td>', "1")
        + _row("2")
        + _row("a", "b", "3")
        + "</table>"
    )
    soup = BeautifulSoup(table, "html.parser")
    assert repeat_merged_cells(soup) == 1
    second = soup.find_all("tr")[1].find_all("td")
    assert [(c.get_text(), c.get("colspan")) for c in second] == [("wide", "2"), ("2", None)]


def test_merged_header_cell_is_written_in_the_second_header_row() -> None:
    table = (
        "<table><thead>"
        + _row('<th rowspan="2">Name</th>', '<th colspan="2">Size</th>')
        + _row("<th>cm</th>", "<th>in</th>")
        + "</thead></table>"
    )
    assert _grid(table) == [["Name", "Size"], ["Name", "cm", "in"]]


def test_merged_cell_stops_at_the_end_of_its_row_group() -> None:
    table = (
        "<table><thead>"
        + _row('<th rowspan="5">Name</th>', "<th>Size</th>")
        + "</thead><tbody>"
        + _row("a", "1")
        + "</tbody></table>"
    )
    assert _grid(table) == [["Name", "Size"], ["a", "1"]]


def test_picture_in_a_merged_cell_is_written_once() -> None:
    soup = BeautifulSoup(
        "<table>"
        + _row('<td rowspan="2">Knob <img src="k.png"/></td>', "turn")
        + _row("press")
        + "</table>",
        "html.parser",
    )
    repeat_merged_cells(soup)
    assert len(soup.find_all("img")) == 1
    assert soup.find_all("tr")[1].get_text() == "Knob press"


def test_table_inside_a_merged_cell_keeps_its_own_rows() -> None:
    inner = "<table>" + _row("x", "y") + "</table>"
    soup = BeautifulSoup(
        "<table>"
        + _row(f'<td rowspan="2">{inner}</td>', f"<td>{inner}</td>", '<td rowspan="2">z</td>')
        + _row("2")
        + _row("3", "4", "5")
        + "</table>",
        "html.parser",
    )
    assert repeat_merged_cells(soup) == 2
    rows = soup.table.find_all("tr", recursive=False)[:2]
    assert [[c.get_text() for c in r.find_all("td", recursive=False)] for r in rows] == [
        ["xy", "xy", "z"],
        ["xy", "2", "z"],
    ]


def test_cell_outside_a_row_is_left_alone() -> None:
    for html in ('<td rowspan="2">a</td>', '<table><td rowspan="2">a</td></table>'):
        soup = BeautifulSoup(html, "html.parser")
        assert repeat_merged_cells(soup) == 0
        assert str(soup) == html


def test_rowspan_that_is_no_number_covers_one_row() -> None:
    for value in ("", "x", "-1", "1"):
        table = f"<table>{_row(f'<td rowspan="{value}">a</td>', '1')}{_row('b', '2')}</table>"
        assert _grid(table) == [["a", "1"], ["b", "2"]], value


def test_width_counts_up_to_the_widest_cell() -> None:
    top = _row('<td colspan="99999999">a</td>', '<td rowspan="2">z</td>')
    head = f"<table><thead>{_row('h')}</thead><tbody>"
    *_, last = _grid(f"{head}{_row('b')}{top}{_row('c')}</tbody></table>")
    assert (len(last), last[0], last[-1]) == (1001, "c", "z")


def test_width_that_is_no_number_counts_as_one_column() -> None:
    for value in ("0", "x"):
        merged = f'<td rowspan="2" colspan="{value}">a</td>'
        table = f"<table>{_row(merged, '1')}{_row('2')}</table>"
        assert _grid(table) == [["a", "1"], ["a", "2"]], value


def test_table_without_merged_cells_is_untouched() -> None:
    table = "<table>" + _row("a", "1") + _row("b") + "</table>"
    soup = BeautifulSoup(table, "html.parser")
    before = str(soup)
    assert repeat_merged_cells(soup) == 0
    assert str(soup) == before


def test_note_beside_every_row_is_written_once() -> None:
    table = (
        "<table><thead>"
        + _row("<th>Sign</th>", "<th>Value</th>", "<th>Exam</th>")
        + "</thead><tbody>"
        + _row("Pulse", "80", '<td rowspan="3">calm</td>')
        + _row("Pain", "6")
        + _row("Weight", "54")
        + "</tbody></table>"
    )
    soup = BeautifulSoup(table, "html.parser")
    assert repeat_merged_cells(soup) == 0
    assert _grid(table) == [
        ["Sign", "Value", "Exam"],
        ["Pulse", "80", "calm"],
        ["Pain", "6"],
        ["Weight", "54"],
    ]


@pytest.mark.parametrize("tag", ["td", "th"])
def test_note_under_a_header_row_of_the_same_group_is_written_once(tag: str) -> None:
    head = _row(f"<{tag}>Sign</{tag}>", f"<{tag}>Exam</{tag}>")
    note = _row("Pulse", '<td rowspan="3">calm</td>')
    table = "<table>" + head + note + _row("Pain") + _row("Weight") + "</table>"
    page = "<table>" + _row("first", "table") + "</table>" + table
    soup = BeautifulSoup(page, "html.parser")
    assert repeat_merged_cells(soup) == 0
    assert str(soup) == page


def test_note_that_holds_a_table_is_written_once() -> None:
    note = "<table>" + _row("S1", "S2") + "</table>"
    table = "<table>" + _row("Pulse", f'<td rowspan="2">{note}</td>') + _row("Pain") + "</table>"
    soup = BeautifulSoup(table, "html.parser")
    assert repeat_merged_cells(soup) == 0
    assert str(soup) == table


def test_two_notes_side_by_side_are_each_written_once() -> None:
    notes = '<td rowspan="3">calm</td>', '<td rowspan="3" colspan="2">seen twice</td>'
    table = "<table>" + _row("Pulse", *notes) + _row("Pain") + _row("Weight") + "</table>"
    assert _grid(table) == [["Pulse", "calm", "seen twice"], ["Pain"], ["Weight"]]


def test_note_beside_a_merged_label_leaves_the_label_in_every_row() -> None:
    top = _row('<td rowspan="2">Signs</td>', "Pulse", '<td rowspan="2">calm</td>')
    table = "<table>" + top + _row("Pain") + "</table>"
    assert _grid(table) == [["Signs", "Pulse", "calm"], ["Signs", "Pain"]]


def test_cell_that_starts_beside_the_header_is_no_note() -> None:
    top = _row("Sign", '<td rowspan="3">calm</td>', "Exam")
    table = "<table>" + top + _row("Pulse") + _row("Pain") + "</table>"
    assert _grid(table) == [["Sign", "calm", "Exam"], ["Pulse", "calm"], ["Pain", "calm"]]


def test_first_column_is_never_a_note() -> None:
    table = (
        "<table>" + _row('<td rowspan="2">a</td>', '<td rowspan="2">b</td>') + "<tr></tr></table>"
    )
    assert _grid(table) == [["a", "b"], ["a"]]


def test_cell_with_another_beside_it_in_a_lower_row_is_repeated() -> None:
    top = _row("Pulse", '<td rowspan="3">calm</td>')
    table = "<table>" + top + _row("Pain") + _row("Weight", "54") + "</table>"
    assert _grid(table) == [["Pulse", "calm"], ["Pain", "calm"], ["Weight", "calm", "54"]]


def test_row_without_cells_stays_empty() -> None:
    table = "<table>" + _row('<td rowspan="2">a</td>', "b") + "<tr></tr><tr></tr></table>"
    assert _grid(table) == [["a", "b"], ["a"], []]


def test_cell_at_the_right_edge_beside_some_rows_is_repeated() -> None:
    head = "<table><thead>" + _row("Drug", "When") + "</thead><tbody>"
    first = _row("a", '<td rowspan="2">daily</td>') + _row("b") + _row("c", "weekly")
    last = _row("a", "weekly") + _row("b", '<td rowspan="2">daily</td>') + _row("c")
    assert _grid(head + first + "</tbody></table>")[1:] == [
        ["a", "daily"],
        ["b", "daily"],
        ["c", "weekly"],
    ]
    assert _grid(head + last + "</tbody></table>")[1:] == [
        ["a", "weekly"],
        ["b", "daily"],
        ["c", "daily"],
    ]


def test_merged_header_cell_at_the_right_edge_is_repeated() -> None:
    table = (
        "<table><thead>"
        + _row('<th colspan="2">Size</th>', '<th rowspan="2">Notes</th>')
        + _row("<th>cm</th>", "<th>in</th>")
        + "</thead></table>"
    )
    assert _grid(table) == [["Size", "Notes"], ["cm", "in", "Notes"]]
