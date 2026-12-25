from __future__ import annotations

from pathlib import Path

import pytest

from pagespeak.utils._html_notation import write_out_notation


def _markdown(body: str) -> str:
    """`body` written out, through real markitdown."""
    pytest.importorskip("markitdown")
    from markitdown import MarkItDown

    from pagespeak.backends._docx import _convert_html_string

    html = write_out_notation(f"<html><body>{body}</body></html>")
    return str(_convert_html_string(MarkItDown(), html).text_content)


def test_page_without_any_of_the_shapes_is_returned_as_is() -> None:
    html = "<p>a &amp; b</p><ol><li>one</li></ol><table><tr><td>1</td></tr></table>"
    assert write_out_notation(html) is html


def test_page_where_nothing_needs_writing_out_is_returned_as_is() -> None:
    html = '<p>H<sub>2</sub>O &amp; Ca<sup>2+</sup></p><ol type="1"><li>one</li></ol>'
    assert write_out_notation(html) is html


def test_powers_cells_and_letters_are_written_out_together() -> None:
    body = (
        "<p>About 10<sup>5</sup> cells in base 4<sub>6</sub></p>"
        '<table><tr><th>Kind</th><th>Size</th></tr><tr><td rowspan="2">10<sup>2</sup></td>'
        "<td>1</td></tr><tr><td>2</td></tr></table>"
        '<ol type="a"><li>10<sup>3</sup></li><li>none</li></ol>'
    )
    assert _markdown(body).splitlines() == [
        "About 10^5 cells in base 4\\_6",
        "",
        "| Kind | Size |",
        "| --- | --- |",
        "| 10^2 | 1 |",
        "| 10^2 | 2 |",
        "",
        "* a) 10^3",
        "* b) none",
    ]


def test_page_with_a_single_change_is_rewritten() -> None:
    row = '<tr><td rowspan="2">Fruit</td><td>apple</td></tr><tr><td>pear</td></tr>'
    for body, line in (
        ("<p>10<sup>5</sup></p>", "10^5"),
        ("<p>4<sub>6</sub></p>", "4\\_6"),
        (f"<table>{row}</table>", "| Fruit | pear |"),
        ('<ol type="a"><li>x</li></ol>', "* a) x"),
        ('<ol style="list-style: lower-alpha"><li>x</li></ol>', "* a) x"),
    ):
        assert line in _markdown(body).splitlines(), body


def _converted(folder: Path, name: str, body: str) -> list[str]:
    """The lines a web page file `name` with `body` converts to."""
    pytest.importorskip("markitdown")
    from pagespeak.backends._docx import convert_with_markitdown

    source = folder / name
    source.write_text(f"<html><body>{body}</body></html>", encoding="utf-8")
    return convert_with_markitdown(source, output_dir=folder / "out").markdown.splitlines()


def test_every_web_page_file_is_written_out(tmp_path: Path) -> None:
    for name in ("page.html", "page.htm", "PAGE2.HTML"):
        assert "10^5" in _converted(tmp_path, name, "<p>10<sup>5</sup></p>"), name


def test_formulas_and_leading_hashes_keep_their_own_reading(tmp_path: Path) -> None:
    half = "<math><mfrac><mn>1</mn><mn>2</mn></mfrac></math>"
    lines = _converted(
        tmp_path,
        "page.html",
        f"<p>10<sup>{half}</sup> of 10<sup>5</sup></p>"
        '<ol type="a"><li># of cells</li><li>10<sup>3</sup></li></ol>',
    )
    assert "10$\\frac{1}{2}$ of 10^5" in lines
    assert lines[-2:] == ["* a) # of cells", "* b) 10^3"]


def test_shape_is_seen_in_any_case_and_with_attributes() -> None:
    for body in ("<P>10<SUP CLASS='x'>5</SUP></P>", "<p>10<sup\nid='n'>5</sup></p>"):
        assert "10^5" in write_out_notation(body), body
    assert "a) x" in write_out_notation("<OL class='q' TYPE='a'><LI>x</LI></OL>")
    styled = "<ol class='q' style='list-style-type:lower-alpha'><li>x</li></ol>"
    assert "a) x" in write_out_notation(styled)
