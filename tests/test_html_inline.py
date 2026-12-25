from __future__ import annotations

from bs4 import BeautifulSoup

from pagespeak.utils._html_inline import block_of


def test_block_of_looks_past_inline_tags() -> None:
    soup = BeautifulSoup("<td>x <a><em>10<sup>5</sup></em></a></td>", "html.parser")
    assert block_of(soup.sup) is soup.td
    assert block_of(soup.sup.string) is soup.td


def test_block_of_a_top_level_tag_is_the_document() -> None:
    soup = BeautifulSoup("<sup>5</sup>", "html.parser")
    assert block_of(soup.sup) is soup
