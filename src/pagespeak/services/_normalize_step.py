"""Heading normalize as the pipeline runs it: settle the mode, then level the headings."""

from __future__ import annotations

from pathlib import Path

from ._normalize_decision import NormalizeModeOption


def normalize_document(
    markdown: str,
    *,
    mode: NormalizeModeOption,
    src: Path,
    out: Path,
    pdf_backend: str,
    heading_hierarchy: bool,
    model: str | None,
    authored_in_memory: bool,
) -> str:
    """`markdown` normalized as the normalize phase does it; LLM answers are cached
    under `out/.heading-normalize-cache`."""
    from ._heading_normalize import apply_normalization, gather_normalize_levels
    from ._hierarchy_trust import authored_headings
    from ._normalize_decision import resolve_normalize_mode, route_authoritative_hierarchy

    if mode == "auto":
        mode = resolve_normalize_mode(markdown)
    # Re-leveling rewrites depths an outline-derived source stated — but only when
    # coherent, hence the markdown.
    mode = route_authoritative_hierarchy(
        mode,
        src,
        pdf_backend=pdf_backend,
        heading_hierarchy=heading_hierarchy,
        out=out,
        markdown=markdown,
    )
    handoff = gather_normalize_levels(
        markdown,
        mode=mode,
        cache_dir=out / ".heading-normalize-cache",
        model=model,
        authored_levels=authored_headings(out, in_memory=authored_in_memory),
    )
    return apply_normalization(markdown, handoff)
