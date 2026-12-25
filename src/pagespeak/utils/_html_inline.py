"""Which tags of a web page run inside a line of text, and the block a piece of text stands in."""

from __future__ import annotations

from bs4.element import PageElement, Tag

INLINE_TAGS = frozenset(
    {
        "a",
        "abbr",
        "b",
        "bdi",
        "bdo",
        "big",
        "cite",
        "code",
        "data",
        "del",
        "dfn",
        "em",
        "font",
        "i",
        "ins",
        "kbd",
        "label",
        "mark",
        "q",
        "s",
        "samp",
        "small",
        "span",
        "strike",
        "strong",
        "sub",
        "sup",
        "time",
        "tt",
        "u",
        "var",
        "wbr",
    }
)


def block_of(el: PageElement) -> Tag | None:
    """The nearest tag around `el` that is not an inline one."""
    parent = el.parent
    while parent is not None and parent.name in INLINE_TAGS:
        parent = parent.parent
    return parent
