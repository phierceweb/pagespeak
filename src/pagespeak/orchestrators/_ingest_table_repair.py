"""The `--repair-tables` ingest sub-step: whether the repair runs, and what a
run that skips it is told."""

from __future__ import annotations

import shlex

from pw_foundation.log import get_logger

from ._context import PipelineContext
from ._convert_source import PDF_SUFFIXES

logger = get_logger(__name__)


def maybe_repair_tables(c: PipelineContext, markdown: str, *, reused: bool = False) -> str:
    """Opt-in (`--repair-tables`) ingest sub-step: replace `<br>`-collapsed
    mega-cells with Docling's grid for the same PDF page. Marker-PDF only,
    and only on a read: a `reused` raw.md is left alone with a warning."""
    if not c.repair_tables or c.suffix not in PDF_SUFFIXES:
        return markdown
    if c.pdf_backend != "marker":
        logger.warning(
            "repair_tables: --repair-tables repairs Marker's tables only and this PDF was "
            "read with %s; leaving tables as-is (read it with --pdf-backend marker to repair them)",
            c.pdf_backend,
        )
        return markdown
    if reused:
        logger.warning(
            "repair_tables: %s was reused, so --repair-tables did not run (it runs when the "
            "PDF is read); `pagespeak repair-tables %s` repairs a folder already converted",
            c.raw_md_path.name if c.raw_md_path else "raw.md",
            shlex.quote(str(c.out)),
        )
        return markdown
    from ..services._table_repair import repair_tables_in_markdown

    try:
        repaired, records = repair_tables_in_markdown(markdown, str(c.src))
    except ImportError:
        logger.warning(
            "repair_tables: collapsed table(s) found but Docling is not installed "
            "(`pip install pagespeak[pdf]`); leaving tables as-is"
        )
        return markdown
    if records:
        n = sum(1 for r in records if r.status == "repaired")
        logger.info("repair_tables: repaired %d of %d collapsed table(s)", n, len(records))
    return repaired
