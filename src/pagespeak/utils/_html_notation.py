"""Write into a web page's text what only its layout says, before markitdown drops it."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from ._html_list_letters import letter_lists
from ._html_rowspans import repeat_merged_cells
from ._html_scripts import mark_scripts

_ANY_RE = re.compile(r"<su[pb]\b|\browspan\b|<ol\b[^>]*(?:\btype\b|list-style)", re.IGNORECASE)


def write_out_notation(html: str) -> str:
    """`html` with its powers marked, its merged-down cells repeated and its lists lettered.

    Returns `html` itself when the page has nothing to rewrite. Formulas must already be
    placeholders (`_mathml.prepare_mathml_for_markdown`).
    """
    if _ANY_RE.search(html) is None:
        return html
    soup = BeautifulSoup(html, "html.parser")
    changes = repeat_merged_cells(soup) + mark_scripts(soup) + letter_lists(soup)
    return str(soup) if changes else html
