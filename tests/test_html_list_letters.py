from __future__ import annotations

import pytest
from bs4 import BeautifulSoup

from pagespeak.utils._html_list_letters import letter_lists


def _items(html: str) -> list[str]:
    """The text of each list item once lettered lists carry their letters."""
    soup = BeautifulSoup(html, "html.parser")
    letter_lists(soup)
    return [li.get_text() for li in soup.find_all("li")]


def _markdown(html: str) -> str:
    """`html` with its letters, through real markitdown."""
    pytest.importorskip("markitdown")
    from markitdown import MarkItDown

    from pagespeak.backends._docx import _convert_html_string

    soup = BeautifulSoup(f"<html><body>{html}</body></html>", "html.parser")
    letter_lists(soup)
    return str(_convert_html_string(MarkItDown(), str(soup)).text_content)


def test_each_letter_type_is_written_into_its_items() -> None:
    for kind, first, fourth in (("a", "a) ", "d) "), ("A", "A) ", "D) "), ("i", "i) ", "iv) ")):
        items = _items(f'<ol type="{kind}">' + "<li>x</li>" * 4 + "</ol>")
        assert (items[0], items[3]) == (f"{first}x", f"{fourth}x"), kind
    assert _items('<ol type="I" start="9">' + "<li>x</li>" * 2 + "</ol>") == ["IX) x", "X) x"]


def test_letter_from_a_style_counts_as_one() -> None:
    for style, label in (
        ("list-style-type: lower-alpha", "a) "),
        ("list-style-type: upper-alpha", "A) "),
        ("list-style-type: lower-latin", "a) "),
        ("list-style-type:upper-latin;", "A) "),
        ("color: red; list-style: lower-roman inside", "i) "),
        ("LIST-STYLE-TYPE: Upper-Roman", "I) "),
    ):
        assert _items(f'<ol style="{style}"><li>x</li></ol>') == [f"{label}x"], style


def test_style_wins_over_the_type() -> None:
    assert _items('<ol type="a" style="list-style-type: decimal"><li>x</li></ol>') == ["x"]


def test_numbered_and_bulleted_lists_are_untouched() -> None:
    html = '<ol><li>x</li></ol><ol type="1"><li>x</li></ol><ul type="a"><li>x</li></ul>'
    soup = BeautifulSoup(html, "html.parser")
    before = str(soup)
    assert letter_lists(soup) == 0
    assert str(soup) == before


def test_letters_follow_the_start_and_run_past_z() -> None:
    assert _items('<ol type="a" start="3"><li>x</li><li>y</li></ol>') == ["c) x", "d) y"]
    many = _items('<ol type="a" start="26">' + "<li>x</li>" * 2 + "</ol>")
    assert many == ["z) x", "aa) x"]
    assert _items('<ol type="a" start="x"><li>x</li></ol>') == ["a) x"]


def test_list_whose_items_carry_circled_letters_is_left() -> None:
    html = '<ol type="a"><li>ⓐ −3</li><li>ⓑ 4</li></ol>'
    assert _items(html) == ["ⓐ −3", "ⓑ 4"]
    assert _markdown(html) == "1. ⓐ −3\n2. ⓑ 4"
    assert _items('<ol type="a"><li>ⓐ −3</li><li>4</li></ol>') == ["ⓐ −3", "4"]


def test_lettered_list_reads_as_bullets_that_open_with_the_letter() -> None:
    html = (
        '<ol type="a"><li>nucleus</li><li><p>cell <em>wall</em></p></li>'
        "<li><div>a <strong>vacuole</strong></div></li></ol>"
    )
    assert _markdown(html) == "* a) nucleus\n* b) cell *wall*\n* c) a **vacuole**"


def test_letter_stands_outside_the_emphasis_that_opens_the_item() -> None:
    html = '<ol type="a"><li> <strong>True</strong>. Yes</li><li><a href="u">b</a></li></ol>'
    assert _markdown(html) == "* a) **True**. Yes\n* b) [b](u)"


def test_letter_goes_before_a_picture() -> None:
    assert _markdown('<ol type="a"><li><img alt="graph" src="g.png"/></li></ol>') == (
        "* a) ![graph](g.png)"
    )


def test_letter_before_a_table_or_a_list_stands_on_its_own_line() -> None:
    table = "<table><tr><th>x</th></tr><tr><td>1</td></tr></table>"
    assert _markdown(f'<ol type="a"><li>{table}</li></ol>').splitlines()[0] == "* a)"
    nested = _markdown('<ol type="a"><li><ul><li>one</li></ul></li></ol>').splitlines()
    assert nested == ["* a)", "  + one"]


def test_nested_lettered_lists_carry_their_own_letters() -> None:
    html = '<ol><li>Q<ol type="a"><li>one<ol type="i"><li>deep</li></ol></li></ol></li></ol>'
    assert _markdown(html).split() == ["1.", "Q", "*", "a)", "one", "+", "i)", "deep"]


def test_line_break_and_blanks_before_the_text_go() -> None:
    for item, expected in (
        ("\n  <br/>text", "* a) text"),
        ("<!-- check this -->text", "* a) text"),
        ('<span><br/><img alt="graph" src="g.png"/></span>', "* a) ![graph](g.png)"),
        ("<em> Homo sapiens</em>", "* a) *Homo sapiens*"),
        ("<span> <em>Homo sapiens</em></span>", "* a) *Homo sapiens*"),
    ):
        assert _markdown(f'<ol type="a"><li>{item}</li></ol>') == expected, item


def test_item_that_shows_nothing_gets_no_letter() -> None:
    soup = BeautifulSoup('<ol type="a"><li>x</li><li> </li><li>z</li></ol>', "html.parser")
    assert letter_lists(soup) == 2
    assert [li.get_text() for li in soup.find_all("li")] == ["a) x", " ", "c) z"]
