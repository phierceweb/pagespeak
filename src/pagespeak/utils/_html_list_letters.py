"""Write the letters of a lettered list into its items.

markitdown numbers every ordered list 1, 2, 3, so "the answer is b" points at nothing. A list its
page letters (``type="a"``, ``list-style-type: upper-roman``) becomes a bulleted list whose items
open with the letter: ``* b) mitosis``.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup
from bs4.element import NavigableString, PageElement, Tag

from ._html_inline import INLINE_TAGS

_STYLE_RE = re.compile(r"list-style(?:-type)?\s*:\s*([a-z-]+)", re.IGNORECASE)
_STYLE_KINDS = {
    "lower-alpha": "a",
    "lower-latin": "a",
    "upper-alpha": "A",
    "upper-latin": "A",
    "lower-roman": "i",
    "upper-roman": "I",
}
_ROMAN = (
    (1000, "m"),
    (900, "cm"),
    (500, "d"),
    (400, "cd"),
    (100, "c"),
    (90, "xc"),
    (50, "l"),
    (40, "xl"),
    (10, "x"),
    (9, "ix"),
    (5, "v"),
    (4, "iv"),
    (1, "i"),
)
# An item that carries its letter already: "ⓐ −3".
_CIRCLED_LETTER_RE = re.compile(r"\s*[Ⓐ-ⓩ]")
_WRAPPER_TAGS = {"p", "div"}


def letter_lists(soup: BeautifulSoup) -> int:
    """Letter every list the page letters; return how many items got one."""
    lettered = 0
    for ol in soup.find_all("ol"):
        kind = _kind(ol)
        items = ol.find_all("li", recursive=False)
        if kind is None or not items or _CIRCLED_LETTER_RE.match(items[0].get_text()):
            continue
        start = str(ol.get("start", ""))
        for number, item in enumerate(items, int(start) if start.isdecimal() else 1):
            lettered += _put_in_front(item, f"{_letters(kind, number)}) ")
        ol.name = "ul"
    return lettered


def _kind(ol: Tag) -> str | None:
    style = _STYLE_RE.search(str(ol.get("style", "")))
    if style is not None:
        return _STYLE_KINDS.get(style[1].lower())
    kind = str(ol.get("type", ""))
    return kind if kind in ("a", "A", "i", "I") else None


def _letters(kind: str, number: int) -> str:
    out = ""
    if kind in "iI":
        for amount, numeral in _ROMAN:
            count, number = divmod(number, amount)
            out += numeral * count
    else:
        while number > 0:
            number, letter = divmod(number - 1, 26)
            out = chr(ord("a") + letter) + out
    return out.upper() if kind in "AI" else out


def _put_in_front(item: Tag, label: str) -> bool:
    """Put `label` before the first thing `item` shows; False when it shows nothing."""
    blanks: list[PageElement] = []
    first: PageElement | None = None
    for el in item.descendants:
        if isinstance(el, Tag):
            if el.name == "br":
                blanks.append(el)
            elif el.name not in INLINE_TAGS and el.name not in _WRAPPER_TAGS:
                first = el
                break
        elif type(el) is NavigableString:
            if el.strip():
                first = NavigableString(el.lstrip())
                el.replace_with(first)
                break
            blanks.append(el)
    if first is None:
        return False
    for blank in blanks:
        blank.extract()
    while first.parent is not None and first.parent.name in INLINE_TAGS:
        first = first.parent
    first.insert_before(NavigableString(label))
    return True
