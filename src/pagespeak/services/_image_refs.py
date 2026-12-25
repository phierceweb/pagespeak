"""The shared `![alt](target "title")` parser, and the dangling-ref degrade pass.

Every pass that scans image refs uses `parse_image_refs` / `replace_image_refs`
rather than its own regex, so alt text containing brackets and CommonMark
titles are handled the same way everywhere.

`degrade_missing_image_refs` complements the vision pass: vision resolves refs
whose files exist, this rewrites refs whose LOCAL target is missing into their
alt text so the description survives instead of a broken link. It mirrors the
audit's `dangling_image_ref` rule; external `http`/`data` refs are untouched.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

_LETTER_RE = re.compile(r"[^\W\d_]")
_TITLE_OPENERS = {'"': '"', "'": "'", "(": ")"}


@dataclass(frozen=True)
class ImageRef:
    """One `![alt](target "title")` occurrence."""

    alt: str
    target: str
    span: tuple[int, int]
    line: int
    title: str | None = None

    def retargeted(self, target: str) -> str:
        """This ref rebuilt with a new destination, title preserved."""
        suffix = f' "{self.title}"' if self.title is not None else ""
        return f"![{self.alt}]({target}{suffix})"


def _alt_end_candidates(text: str, start: int) -> Iterator[int]:
    """Indices just past each `]` that could close the alt, nearest first.

    Not depth-tracking: alt text carries unmatched brackets (`[-3, 5)`), so
    pairing them closes one ref's alt on a later ref's `]`. Stops at a blank
    line so an unclosed `![` cannot run away through the document. Lazy — the
    caller takes the first candidate that parses, and scanning to the blank line
    per ref is quadratic where there is none, as in a table of images.
    """
    i, n = start, len(text)
    while i < n:
        char = text[i]
        if char == "\n" and text[i + 1 : i + 2] == "\n":
            return
        if char == "\\":
            # Never step over a newline, or the blank-line bound above is lost.
            i += 1 if text[i + 1 : i + 2] == "\n" else 2
            continue
        if char == "]":
            yield i + 1
        i += 1


def _scan_destination(text: str, start: int, *, balance_parens: bool) -> tuple[str, int] | None:
    """`(target, index past it)` for an angle-wrapped or bare destination.

    With `balance_parens`, a bare destination may carry balanced parens
    (`fig_(1).png`) and only an unmatched `)` ends it; without, the first `)`
    does. The caller tries both — see `_scan_tail`.
    """
    n = len(text)
    if start < n and text[start] == "<":
        end = text.find(">", start)
        return (text[start + 1 : end], end + 1) if end >= 0 else None
    i, depth = start, 0
    while i < n:
        char = text[i]
        if char in " \t\n":
            break
        # Never step over a newline: the destination ends at the line.
        if balance_parens and char == "\\" and i + 1 < n and text[i + 1] != "\n":
            i += 2
            continue
        if char == ")":
            if not balance_parens or depth == 0:
                break
            depth -= 1
        elif balance_parens and char == "(":
            depth += 1
        i += 1
    return text[start:i], i


def _scan_tail(text: str, k: int, *, balance_parens: bool) -> tuple[str, str | None, int] | None:
    """`(target, title, index past the closing paren)`, scanning from after `(`."""
    n = len(text)
    dest = _scan_destination(text, k, balance_parens=balance_parens)
    if dest is None:
        return None
    target, k = dest
    while k < n and text[k] in " \t":
        k += 1
    title: str | None = None
    if k < n and text[k] in _TITLE_OPENERS:
        end = text.find(_TITLE_OPENERS[text[k]], k + 1)
        if end < 0:
            return None
        title = text[k + 1 : end]
        k = end + 1
        while k < n and text[k] in " \t":
            k += 1
    if k >= n or text[k] != ")":
        return None
    return target, title, k + 1


def parse_image_refs(text: str) -> list[ImageRef]:
    """Every image ref in `text`, in document order.

    Handles the two shapes a naive regex gets wrong: brackets inside alt text,
    and a CommonMark title that must not be folded into the target.
    """
    refs: list[ImageRef] = []
    i = line = 0
    scanned = 0
    while (i := text.find("![", i)) >= 0:
        # Accumulate from the previous ref; counting from byte 0 each time is
        # quadratic on an image-dense document.
        line += text.count("\n", scanned, i)
        scanned = i
        parsed = _parse_one(text, i, line + 1)
        if parsed is None:
            i += 2
            continue
        refs.append(parsed)
        i = parsed.span[1]
    return refs


def _parse_one(text: str, start: int, line: int) -> ImageRef | None:
    """Parse the ref beginning at `start`, or None if none does.

    Tries each candidate alt-closer nearest-first and returns the first whose
    `(destination "title")` parses — the shortest valid ref, never a runaway.
    """
    n = len(text)
    for alt_end in _alt_end_candidates(text, start + 2):
        if alt_end >= n or text[alt_end] != "(":
            continue
        alt = text[start + 2 : alt_end - 1]
        # An `![` in the alt that no `]` closes is the real opener — this
        # candidate fused a stray marker with a later ref. Skip so the caller
        # retries from the inner `![`, leaving the prose between untouched.
        nested = alt.rfind("![")
        if nested >= 0 and "]" not in alt[nested + 2 :]:
            continue
        k = alt_end + 1
        while k < n and text[k] in " \t":
            k += 1
        # Balanced parens first (`fig_(1).png`), then the plain scan that stops
        # at the first `)`. An unbalanced `(` must still parse: refusing it
        # would drop the ref entirely, and no check reports a ref that is
        # simply absent.
        tail = _scan_tail(text, k, balance_parens=True) or _scan_tail(text, k, balance_parens=False)
        if tail is None:
            continue
        target, title, end_of_ref = tail
        return ImageRef(
            alt=alt,
            target=target.strip(),
            span=(start, end_of_ref),
            line=line,
            title=title,
        )
    return None


def replace_image_refs(text: str, repl: Callable[[ImageRef], str | None]) -> tuple[str, int]:
    """Rewrite each image ref via `repl`; `None` leaves that ref untouched.

    Returns `(rewritten_text, replaced_count)`.
    """
    refs = parse_image_refs(text)
    if not refs:
        return text, 0
    out: list[str] = []
    cursor = count = 0
    for ref in refs:
        start, end = ref.span
        new = repl(ref)
        if new is None:
            continue
        out.append(text[cursor:start])
        out.append(new)
        cursor = end
        count += 1
    if not count:
        return text, 0
    out.append(text[cursor:])
    return "".join(out), count


def alt_text_by_basename(markdown: str) -> dict[str, str]:
    """Map each markdown image ref's basename → its existing alt text.

    Feeds the figure's source description into the alt-text-aware vision
    prompt. First occurrence wins (mirrors `inject_diagrams`'s basename
    matching). The alt is returned verbatim; the prompt renderer trims it.
    """
    out: dict[str, str] = {}
    for ref in parse_image_refs(markdown):
        for name in ref_file_names(ref.target):
            out.setdefault(name, ref.alt)
    return out


def stands_in_a_sentence(markdown: str, ref: ImageRef) -> bool:
    """Whether a letter stands beside `ref` on its line, every picture there taken out.

    A table row counts as one line; digits and marks alone do not make a sentence.
    """
    start = markdown.rfind("\n", 0, ref.span[0]) + 1
    end = markdown.find("\n", ref.span[1])
    line = markdown[start : end if end >= 0 else None]
    return bool(_LETTER_RE.search(replace_image_refs(line, lambda _: "")[0]))


EXTERNAL_SCHEMES = ("http://", "https://", "data:")


def ref_paths(target: str) -> tuple[str, ...]:
    """The relative paths a local ref may name, in order: as written, `%`-decoded, and
    decoded with any query or fragment dropped. Empty for a remote or data target."""
    if not target or target.lower().startswith(EXTERNAL_SCHEMES) or target.startswith("//"):
        return ()
    found = [target, unquote(target), unquote(target.split("?", 1)[0].split("#", 1)[0])]
    return tuple(dict.fromkeys(p for p in found if p))


def ref_file_names(target: str) -> tuple[str, ...]:
    """The file names a local ref may point at: the last segment of each of `ref_paths`."""
    return tuple(dict.fromkeys(p.rsplit("/", 1)[-1] for p in ref_paths(target)))


def degrade_missing_image_refs(text: str, *, base_dir: Path | None) -> tuple[str, int]:
    """Rewrite each `![alt](target)` whose local target is missing on disk.

    Non-empty alt becomes an italic caption `_alt_`; an empty-alt ref is
    dropped. External refs, refs whose target exists, and — when `base_dir`
    is None — all refs are left unchanged. Idempotent (a degraded caption
    carries no `![…](…)` to match again).

    Returns `(rewritten_text, degraded_count)`.
    """
    if base_dir is None:
        return text, 0

    def _repl(ref: ImageRef) -> str | None:
        paths = ref_paths(ref.target)
        if not paths or any((base_dir / p).exists() for p in paths):
            return None
        alt = ref.alt.strip()
        return f"_{alt}_" if alt else ""

    return replace_image_refs(text, _repl)
