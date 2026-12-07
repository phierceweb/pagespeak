"""Link-repair cleanup transform: rejoin a printed URL that a PDF link split.

Marker sometimes starts a PDF link annotation one or more characters into a
printed URL, so the visible URL comes out split around the link:
`h[ttps://x.example/a](https://x.example/a)` or `https://[x.](https://x.example/a)example/a`.
"""

from __future__ import annotations

from ._cleanup_regexes import INLINE_CODE_RE, INLINE_LINK_RE

_SENTENCE_PUNCTUATION = frozenset(".,;:!?")
_MARKUP = frozenset("[]*_")


def _is_split(head: str, tail: str) -> bool:
    # A whole printed URL whose target took the sentence's punctuation is not split.
    return bool(head) or not tail or not set(tail) <= _SENTENCE_PUNCTUATION


def _repair_segment(text: str) -> str:
    out: list[str] = []
    pos = 0
    for m in INLINE_LINK_RE.finditer(text):
        label, url = m.group(1), m.group(2)
        at = url.find(label)
        while at != -1:
            head, tail = url[:at], url[at + len(label) :]
            start = m.start() - len(head)
            if (
                _is_split(head, tail)
                and text.endswith(head, pos, m.start())
                and text.startswith(tail, m.end())
                and text[start - 1 : start] not in ("!", "\\")  # an image or literal text
                and not (tail[-1:] in ("!", "\\") and text.startswith("[", m.end() + len(tail)))
                and not _MARKUP & set(head + tail)
            ):
                out.append(text[pos:start])
                out.append(f"[{url}]({url})")
                pos = m.end() + len(tail)
                break
            at = url.find(label, at + 1)
    out.append(text[pos:])
    return "".join(out)


def repair_split_url_links(line: str) -> str:
    """Rejoin each link split out of its printed URL as `[<url>](<url>)`, by the rules
    in docs/cleanup.md ("Split-URL links")."""
    if "``" in line or line.count("`") % 2:
        return line  # where its code spans end is unclear
    out: list[str] = []
    pos = 0
    for m in INLINE_CODE_RE.finditer(line):
        out.append(_repair_segment(line[pos : m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(_repair_segment(line[pos:]))
    return "".join(out)
