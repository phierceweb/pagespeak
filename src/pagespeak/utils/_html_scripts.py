"""Mark the raised and lowered text a web page would lose: ``10<sup>5</sup>`` as ``10^5``.

markitdown writes ``<sup>`` and ``<sub>`` text with nothing around it, so a power reads as part
of the number or letter it stands on. :func:`mark_scripts` writes the mark where that happens. Most
text such as ``cm3``, ``Ca2+``, ``H2O`` or ``1st`` stays as markitdown writes it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup
from bs4.element import NavigableString, PageElement, Tag

from ._html_inline import INLINE_TAGS, block_of
from ._mathml import _TOKEN as _FORMULA

_SIGNS = "+−–‒-"
_ITALIC_TAGS = {"em", "i"}
_NUMBER_RE = re.compile(rf"[{_SIGNS}]?\d+")
_CHARGE_RE = re.compile(rf"[\dn]*[{_SIGNS}]+")
# What stands without braces when no letter or digit follows it.
_BARE_RE = re.compile(rf"[{_SIGNS}]?\d+|[^\W\d_]")
_TEN_RE = re.compile(r"(?<![\d.,])10$")
_LAST_WORD_RE = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*$")
_LAST_DIGITS_RE = re.compile(r"[0-9A-Z]{2,}$")
_VARIABLE_MAX_LETTERS = 3
# Digits 0-9 and A-Z write numbers up to this base.
_WIDEST_BASE = 36
_ORDINALS_AND_MARKS = {"st", "nd", "rd", "th", "o", "tm", "sm"}


@dataclass(frozen=True)
class _Base:
    """The text a raised or lowered tag stands on."""

    text: str
    gap: bool
    italic: bool
    raised: bool
    nodes: tuple[NavigableString, ...]


def mark_scripts(soup: BeautifulSoup) -> int:
    """Rewrite each raised or lowered text that needs a mark; return how many."""
    plan = []
    for tag in soup.find_all(["sup", "sub"]):
        if tag.find_parent(["sup", "sub"]) is not None:
            continue
        base = _base_of(tag)
        text = _marked_text(tag, base)
        if text is not None:
            plan.append((tag, base, text))
    for tag, base, text in plan:
        if base.gap:
            for node in base.nodes:
                node.replace_with(NavigableString(node.rstrip()))
        tag.replace_with(NavigableString(text))
    return len(plan)


def _marked_text(tag: Tag, base: _Base) -> str | None:
    raw = tag.get_text()
    body = " ".join(raw.split())
    if not body or not base.text or base.raised or _FORMULA in body or _is_note(tag):
        return None
    tail = body[-1] if len(body) > 1 and body[-1] in ".,;:" else ""
    body = body.removesuffix(tail)
    end = tail + (" " if raw[-1].isspace() else "")
    follows = end[:1] or _next_char(tag)
    if tag.name == "sub":
        mark, wanted = "_", _is_number_base(body, base)
    else:
        mark, wanted = "^", _is_power(body, base=base, follows=follows)
    if not wanted:
        return None
    if _BARE_RE.fullmatch(body) and not follows.isalnum():
        return f"{mark}{body}{end}"
    return f"{mark}{{{body}}}{end}"


def _is_power(body: str, *, base: _Base, follows: str) -> bool:
    if body.lower() in _ORDINALS_AND_MARKS or body[0] == "[" or not re.search(r"\w", body):
        return False
    charge = _CHARGE_RE.fullmatch(body) is not None
    variable = not charge and base.italic and _is_variable(base.text)
    if base.gap:
        of_ten = _TEN_RE.search(base.text) is not None and _NUMBER_RE.fullmatch(body) is not None
        return (variable or of_ten) and not follows.isalnum()
    last = base.text[-1]
    return last.isdecimal() or variable or (last in ")]}" and not charge)


def _is_number_base(body: str, base: _Base) -> bool:
    """Whether lowered `body` is the base of the number before it: ``4<sub>6</sub>``, ``3B<sub>12</sub>``."""
    if base.gap or not re.fullmatch(r"\d+", body):
        return False
    if base.text[-1].isdecimal():
        return True
    digits = _LAST_DIGITS_RE.search(base.text)
    if digits is None or int(body) > _WIDEST_BASE:
        return False
    return all(int(ch, 36) < int(body) for ch in digits[0])


def _is_variable(text: str) -> bool:
    word = _LAST_WORD_RE.search(text[-40:])
    return word is not None and len(word[0]) <= _VARIABLE_MAX_LETTERS


def _is_note(tag: Tag) -> bool:
    if tag.find(["a", "img"]) is not None:
        return True
    link = tag.find_parent("a")
    return link is not None and link.get_text().strip() == tag.get_text().strip()


def _base_of(tag: Tag) -> _Base:
    block, gap = block_of(tag), False
    nodes: list[NavigableString] = []
    for el in tag.previous_elements:
        if isinstance(el, Tag) and el.name not in INLINE_TAGS:
            break
        if type(el) is not NavigableString:
            continue
        if block_of(el) is not block:
            break
        nodes.append(el)
        text = el.rstrip()
        gap = gap or text != el
        if text:
            around = {parent.name for parent in el.parents}
            return _Base(text, gap, bool(_ITALIC_TAGS & around), "sup" in around, tuple(nodes))
    return _Base("", gap, False, False, ())


def _next_char(tag: Tag) -> str:
    """The character right after `tag` in its block, or ''."""
    last: PageElement = tag
    while isinstance(last, Tag) and last.contents:
        last = last.contents[-1]
    block = block_of(tag)
    for el in last.next_elements:
        if isinstance(el, Tag):
            if el.name not in INLINE_TAGS:
                return ""
        elif type(el) is NavigableString:
            return el[:1] if block_of(el) is block else ""
    return ""
