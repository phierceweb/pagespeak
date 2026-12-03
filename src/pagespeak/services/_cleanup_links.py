"""Link-repair cleanup transform: rejoin a printed URL that a PDF link split.

Marker sometimes starts a PDF link annotation one or more characters into a
printed URL, so the visible URL comes out split around the link:
`h[ttps://x.com/a](https://x.com/a)` or `https://[x.](https://x.com/a)com/a`.
"""

from __future__ import annotations

from ._cleanup_regexes import INLINE_CODE_RE, INLINE_LINK_RE


def _repair_segment(text: str) -> str:
    out: list[str] = []
    pos = 0
    for m in INLINE_LINK_RE.finditer(text):
        if m.start() < pos:  # the previous repair took this link's leading characters
            continue
        label, url = m.group(1), m.group(2)
        at = url.find(label)
        while at != -1:
            head, tail = url[:at], url[at + len(label) :]
            if text.endswith(head, pos, m.start()) and text.startswith(tail, m.end()):
                out.append(text[pos : m.start() - len(head)])
                out.append(f"[{url}]({url})")
                pos = m.end() + len(tail)
                break
            at = url.find(label, at + 1)
    out.append(text[pos:])
    return "".join(out)


def repair_split_url_links(line: str) -> str:
    """Rewrite a link split out of its printed URL to `[<url>](<url>)`.

    Fires when the link's visible text, with the characters directly before
    its `[` and directly after its `)`, spells exactly the link's own target:
    those characters are taken into the link. Any other link, an image ref, a
    link with a title, and anything inside inline code are left as they are.
    Fenced code never reaches this transform (the cleanup line loop skips it).
    """
    out: list[str] = []
    pos = 0
    for m in INLINE_CODE_RE.finditer(line):
        out.append(_repair_segment(line[pos : m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(_repair_segment(line[pos:]))
    return "".join(out)
