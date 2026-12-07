"""Cleanup pipeline for normalizing raw backend markdown: `cleanup_markdown(text, level)`
runs the passes the `_cleanup_*` modules define."""

from __future__ import annotations

import re
from typing import Literal

from pw_foundation.log import get_logger

from ._cleanup_front_matter import (
    demote_front_matter_headings as demote_front_matter_headings,
)
from ._cleanup_front_matter import (
    demote_toc_outline_headings as demote_toc_outline_headings,
)
from ._cleanup_front_matter import (
    demote_toc_phantom_headings as demote_toc_phantom_headings,
)
from ._cleanup_html import (
    convert_embedded_html_blocks,
    preformatted_block_flags,
    strip_script_style_blocks,
)
from ._cleanup_links import (
    repair_split_url_links as repair_split_url_links,
)
from ._cleanup_regexes import (
    EMPTY_HEADING_RE,
    IMAGE_ONLY_RE,
    LEADING_WS_RE,
    LIST_ITEM_BODY_RE,
    PAGE_SPAN_RE,
    TABLE_DIVIDER_RE,
)
from ._cleanup_structure import (
    _dedupe_heading_lines,
)
from ._cleanup_structure import (
    build_anchor_map as build_anchor_map,
)
from ._cleanup_structure import (
    dedupe_consecutive_headings as dedupe_consecutive_headings,
)
from ._cleanup_structure import (
    demote_recurring_scaffold_headings as demote_recurring_scaffold_headings,
)
from ._cleanup_structure import (
    heading_slug as heading_slug,
)
from ._cleanup_structure import (
    remap_page_refs as remap_page_refs,
)
from ._cleanup_transforms import (
    collapse_multi_space as collapse_multi_space,
)
from ._cleanup_transforms import (
    collapse_shattered_emphasis as collapse_shattered_emphasis,
)
from ._cleanup_transforms import (
    decode_html_entities as decode_html_entities,
)
from ._cleanup_transforms import (
    lock_numbered_section_depth as lock_numbered_section_depth,
)
from ._cleanup_transforms import (
    normalize_list_bullet as normalize_list_bullet,
)
from ._cleanup_transforms import (
    promote_numbered_heading as promote_numbered_heading,
)
from ._cleanup_transforms import (
    repair_broken_cross_ref as repair_broken_cross_ref,
)
from ._cleanup_transforms import (
    strip_emphasis_from_heading as strip_emphasis_from_heading,
)
from ._cleanup_transforms import (
    strip_garbage_chars as strip_garbage_chars,
)
from ._cleanup_transforms import (
    strip_html_inline_tags as strip_html_inline_tags,
)
from ._cleanup_transforms import (
    strip_marker_pollution as strip_marker_pollution,
)
from ._cleanup_transforms import (
    strip_page_refs as strip_page_refs,
)
from ._cleanup_transforms import (
    strip_page_spans as strip_page_spans,
)
from ._cleanup_transforms import (
    unescape_underscores as unescape_underscores,
)
from ._fences import fence_flags
from ._outline import promote_outline
from ._table_cells import split_table_row

logger = get_logger(__name__)

CleanupLevel = Literal["off", "basic", "aggressive"]
CrossRefs = Literal["keep", "strip", "remap"]


def is_image_only_line(line: str) -> bool:
    """A bare `![](path)` with empty alt text, which aggressive cleanup drops as page
    decoration; an image with alt text is content."""
    return IMAGE_ONLY_RE.match(line.strip()) is not None


def is_table_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and stripped.endswith("|")


def _split_table_cells(line: str) -> list[str]:
    return [c.strip() for c in split_table_row(line)]


def _join_table_cells(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _trim_trailing_empty(cells: list[str]) -> list[str]:
    while cells and cells[-1] == "":
        cells.pop()
    return cells


def normalize_table_block(block_lines: list[str]) -> list[str]:
    """Normalize a contiguous run of pipe-table lines.

    - Promote a single-cell first row + divider to a `**caption**` paragraph.
    - Pad / truncate rows to the table's max column count.
    - Insert `|---|` divider after the first row when missing.
    """
    if not block_lines:
        return block_lines

    work_lines = list(block_lines)
    rows = [_trim_trailing_empty(_split_table_cells(line)) for line in work_lines]

    caption: str | None = None
    if len(rows) >= 3:
        first_non_empty = [c for c in rows[0] if c]
        second_is_divider = TABLE_DIVIDER_RE.match(work_lines[1].strip()) is not None
        third_non_empty = [c for c in rows[2] if c]
        if len(first_non_empty) == 1 and second_is_divider and len(third_non_empty) > 1:
            caption = first_non_empty[0]
            rows = rows[2:]
            work_lines = work_lines[2:]

    non_divider_rows = [
        rows[i] for i, raw in enumerate(work_lines) if not TABLE_DIVIDER_RE.match(raw.strip())
    ]
    if not non_divider_rows:
        return work_lines

    target_cols = max(max(len(r) for r in non_divider_rows), 2)

    out: list[str] = []
    if caption:
        # Backends often emit the caption cell already emphasised; wrapping it
        # again makes `****text****`, which no later pass undoes.
        bare = caption.strip()
        wrapped = bare.startswith("**") and bare.endswith("**") and len(bare) > 4
        out.append(bare if wrapped and "**" not in bare[2:-2] else f"**{bare.replace('**', '')}**")
        out.append("")

    has_divider = any(TABLE_DIVIDER_RE.match(raw.strip()) for raw in work_lines)
    header_emitted = False
    for i, raw in enumerate(work_lines):
        if TABLE_DIVIDER_RE.match(raw.strip()):
            out.append(_join_table_cells(["---"] * target_cols))
            continue
        cells = _trim_trailing_empty(rows[i])
        if len(cells) < target_cols:
            cells = cells + [""] * (target_cols - len(cells))
        elif len(cells) > target_cols:
            cells = cells[:target_cols]
        out.append(_join_table_cells(cells))
        if not has_divider and not header_emitted:
            out.append(_join_table_cells(["---"] * target_cols))
            header_emitted = True

    return out


def _preserve_list_indent(original: str, normalized: str) -> str:
    """``normalized``, with ``original``'s leading indent put back on a list item, where
    the indent encodes nesting depth."""
    m = LEADING_WS_RE.match(original)
    indent = m.group(0) if m else ""
    body = normalized.lstrip()
    if indent and LIST_ITEM_BODY_RE.match(body):
        return indent + body
    return normalized


# The line must BE the TOC heading, not merely mention it: a substring test
# discards prose such as "The Table of Contents on page 3 lists every chapter".
_TOC_HEADING_LINE_RE = re.compile(r"^\s*#{0,6}\s*table of contents\s*:?\s*$", re.I)


def cleanup_markdown(
    text: str,
    level: CleanupLevel = "basic",
    *,
    cross_refs: CrossRefs = "keep",
    stats: dict[str, int] | None = None,
    structure_authoritative: bool = False,
    authored_headings: bool = False,
) -> str:
    """Run the cleanup pipeline at the requested level.

    `off`        - return text unchanged (useful for debugging raw backend output).
                    `cross_refs` is ignored at this level.
    `basic`      - generic transformations safe across documents.
    `aggressive` - additionally drop image-only lines, drop TOC table rows,
                    strip page-anchor spans.

    `cross_refs="keep"` (default): leave `[label](#page-X-Y)` references intact.
    `cross_refs="strip"`: rewrite to plain `label`, dropping the broken anchor.
    Pair with `aggressive` to avoid orphan refs after page-span targets are
    stripped.

    `structure_authoritative=True` stands the heading-demote passes down: they
    fix *inferred* structure, and against read structure they delete real
    sections. See `IngestResult.structure_authoritative`. `authored_headings=True`
    goes further: no heading-demote pass runs except the table-row syntax fix.
    """
    if level == "off":
        return text

    # Before entity decoding, while the HTML is still pristine for the parser.
    text, scripts_stripped = strip_script_style_blocks(text)
    if scripts_stripped:
        logger.info("cleanup_stripped_script_style_blocks count=%d", scripts_stripped)
    text = convert_embedded_html_blocks(text)

    # Before every other pass, so they all see `<` rather than `&lt;`.
    text = decode_html_entities(text)

    # `****word****` → `**word**` before the line loop, so the heading branch sees
    # repaired markers.
    text = collapse_shattered_emphasis(text)

    aggressive = level == "aggressive"

    # Before the line loop, whose `.strip()` loses the indent that encodes outline depth.
    # An outline doc, or one whose structure was read, skips the prose-heading demote.
    text, outline_promoted = promote_outline(text)
    is_outline_doc = outline_promoted > 0 or structure_authoritative
    if stats is not None:
        stats["outline_promoted"] = outline_promoted
    if outline_promoted:
        logger.info("cleanup_promoted_outline_to_headings count=%d", outline_promoted)

    anchor_map: dict[str, str] = {}
    if cross_refs == "remap":
        anchor_map = build_anchor_map(text)

    out: list[str] = []
    table_buf: list[str] = []
    blank_run = 0
    empty_headings = 0

    _src_lines = text.splitlines()
    _fenced = fence_flags(_src_lines)
    _preformatted = preformatted_block_flags(_src_lines, _fenced)
    for _li, raw_line in enumerate(_src_lines):
        line = raw_line.rstrip()

        # A `#` inside a fenced or `<pre>` block is code, never a heading — emit
        # it untouched so no heading transform can rewrite it.
        if _fenced[_li] or _preformatted[_li]:
            if table_buf:
                out.extend(normalize_table_block(table_buf))
                table_buf = []
            out.append(raw_line)
            continue

        # The heading-promote step would title an empty heading `#`; it carries
        # no text, so it stays only as the paragraph break it made.
        if EMPTY_HEADING_RE.match(line):
            empty_headings += 1
            line = ""

        if aggressive:
            if _TOC_HEADING_LINE_RE.match(line):
                # A TOC table after the heading may be the doc's only TOC, so it stays.
                out.append("## Table of Contents")
                blank_run = 0
                continue
            if is_image_only_line(line):
                continue

        line = strip_garbage_chars(line, aggressive=aggressive)
        if aggressive:
            line = strip_page_spans(line)
        line = strip_html_inline_tags(line)
        # Only the ends are trimmed: a leading run would make an indented code block.
        # A list item's indent is put back; inner spacing stays as written.
        line = _preserve_list_indent(line, line.strip())
        line = repair_broken_cross_ref(line)
        if cross_refs == "strip":
            line = strip_page_refs(line)
        elif cross_refs == "remap":
            line = remap_page_refs(line, anchor_map)
        line = unescape_underscores(line)
        # After the unescape, so a visible `a\_b` reads as the target's `a_b`.
        line = repair_split_url_links(line)
        line = promote_numbered_heading(line)
        # A heading's `<span id="page-X-Y">` would leak into split file names; with
        # `cross_refs="keep"` it is re-emitted below the heading so refs still resolve.
        preserved_anchors: list[str] = []
        if line.lstrip().startswith("#"):
            if not aggressive and cross_refs == "keep":
                preserved_anchors = [f'<span id="{m}"></span>' for m in PAGE_SPAN_RE.findall(line)]
            line = strip_page_spans(line).rstrip()
            # Heading lines only: in body text a page cross-ref is real navigation.
            hash_match = re.match(r"^(\s*#{1,6}\s+)(.*)$", line)
            if hash_match:
                prefix, body = hash_match.group(1), hash_match.group(2)
                line = prefix + strip_marker_pollution(body)
            # Heading-level decisions are made after the loop, in `_cleanup_diagnose`.
        line = normalize_list_bullet(line)
        # A trailing run is a stray hard break.
        line = _preserve_list_indent(line, line.rstrip())

        if is_table_line(line):
            table_buf.append(line)
            # Without the reset the blanks before and after the table count as one
            # run, and the next table glues onto this one.
            blank_run = 0
            continue
        if table_buf:
            out.extend(normalize_table_block(table_buf))
            table_buf = []

        if not line:
            blank_run += 1
            if blank_run <= 1:
                out.append("")
            continue

        blank_run = 0
        out.append(line)
        if preserved_anchors:
            out.extend(preserved_anchors)

    if table_buf:
        out.extend(normalize_table_block(table_buf))

    if empty_headings:
        logger.info("cleanup_dropped_empty_headings count=%d", empty_headings)
    out = _dedupe_heading_lines(out)

    # Lazy: `_cleanup_diagnose` imports this module's passes.
    from ._cleanup_diagnose import apply_heading_demotions

    out_text = "\n".join(out)
    out_text, demote_counts = apply_heading_demotions(
        out_text, is_outline_doc=is_outline_doc, authored_headings=authored_headings
    )
    for event, n in demote_counts.items():
        if n:
            logger.info("%s count=%d", event, n)

    return out_text.strip() + "\n"
