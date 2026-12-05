"""Docling PDF backend.

Wraps `docling.DocumentConverter` to match the Marker backend's
contract: same signature, same `IngestResult` return shape, same
`![](images/<name>)` ref convention in the markdown output.

Three things Docling needs translated to fit our pipeline:

1. **Image refs.** Docling emits `<!-- image -->` HTML-comment placeholders
   for every picture. Pagespeak's vision pass + cleanup expect
   `![](images/<basename>)` markdown image refs. We walk
   `result.document.pictures` in document order, save each via
   `pic.get_image(doc)`, and rewrite each placeholder to a real ref.

2. **Page range.** Docling supports `convert(..., page_range=(start, end))`
   with 1-based inclusive bounds. Our common spec is 0-based and can be
   non-contiguous. We translate `0-49` → `(1, 50)`. Non-contiguous specs
   collapse to the (min, max) hull and log a WARNING — Docling's surface
   doesn't expose per-page selection.

3. **OCR / device.** `do_ocr` and `accelerator_options.device` map
   one-to-one. `force_ocr=True` additionally asks for full-page OCR
   (`ocr_options.mode`, or `force_full_page_ocr` before Docling 2.116).
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pw_foundation.log import get_logger

from ..models._models import IngestResult
from ._docling_headings import (
    clamp_heading_overflow,
    coerce_option_value,
    enable_heading_hierarchy,
    promote_headings_without_h1,
)
from ._pdf import parse_page_range

if TYPE_CHECKING:
    from docling.datamodel.document import ConversionResult

logger = get_logger(__name__)

_PLACEHOLDER = "<!-- image -->"


def _docling_page_range(
    page_range: str | list[int] | None,
) -> tuple[int, int] | None:
    """Translate our 0-based, possibly-discontiguous spec to Docling's
    1-based contiguous (start, end) tuple.

    Discontiguous input collapses to (min, max). The caller-side warning
    is the user's signal that some pages may be over-included.
    """
    if page_range is None:
        return None
    pages = parse_page_range(page_range)
    if not pages:
        return None
    first = pages[0] + 1
    last = pages[-1] + 1
    contiguous = list(range(pages[0], pages[-1] + 1))
    if pages != contiguous:
        logger.warning(
            "docling_page_range_collapsed input=%r effective=(%d-%d) "
            "Docling supports only contiguous ranges; pages in the gap "
            "will be included.",
            page_range,
            first,
            last,
        )
    return (first, last)


def _picture_filename(picture: Any, idx: int) -> str:
    """Build a Marker-style filename so existing pipeline logic
    (basename → diagram map, decoration phash dedup) Just Works."""
    page_no: int | str = "X"
    try:
        if picture.prov:
            page_no = picture.prov[0].page_no
    except (AttributeError, IndexError):
        pass
    return f"_page_{page_no}_Picture_{idx}.png"


def _replace_placeholders(
    markdown: str,
    image_refs: list[str],
) -> str:
    """Replace each `<!-- image -->` placeholder, in document order,
    with the corresponding markdown image ref. If there are more
    placeholders than refs (image extraction failed), trailing
    placeholders are dropped to keep the output clean."""
    if not image_refs:
        # No images saved — drop placeholders so they don't pollute output.
        return markdown.replace(_PLACEHOLDER, "")

    out_parts: list[str] = []
    iter_refs = iter(image_refs)
    for chunk in markdown.split(_PLACEHOLDER):
        out_parts.append(chunk)
        try:
            ref = next(iter_refs)
            out_parts.append(ref)
        except StopIteration:
            out_parts.append("")  # placeholder count exceeded refs
    # Last chunk has no trailing placeholder; trim the empty appendix.
    if out_parts and out_parts[-1] == "":
        out_parts.pop()
    return "".join(out_parts)


def _save_pictures(
    result: ConversionResult,
    images_dir: Path,
) -> tuple[list[Path], list[str]]:
    """Save every picture in document order. Returns (saved paths, in-doc
    image refs). One entry per picture, even if save failed (the ref
    stays so `<!-- image -->` count matches)."""
    images_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: list[Path] = []
    refs: list[str] = []
    for idx, pic in enumerate(result.document.pictures):
        try:
            img = pic.get_image(result.document)
        except Exception as e:
            logger.warning("docling_picture_get_image_failed idx=%d error=%s", idx, e)
            refs.append("")  # blank — placeholder will become empty string
            continue
        if img is None:
            refs.append("")
            continue
        name = _picture_filename(pic, idx)
        target = images_dir / name
        try:
            img.save(target)
        except Exception as e:
            logger.warning("docling_picture_save_failed path=%s error=%s", target, e)
            refs.append("")
            continue
        saved_paths.append(target)
        refs.append(f"![](images/{name})")
    return saved_paths, refs


def _force_full_page_ocr(ocr_options: Any) -> None:
    """OCR every page whole: `mode = OcrMode.FULL_PAGE` on a Docling that has the
    mode (2.116+), else the older `force_full_page_ocr` flag."""
    from docling.datamodel import pipeline_options

    ocr_mode = getattr(pipeline_options, "OcrMode", None)
    if ocr_mode is not None and hasattr(ocr_options, "mode"):
        ocr_options.mode = ocr_mode.FULL_PAGE
        return
    # An options class without the flag keeps `do_ocr=True` alone.
    with contextlib.suppress(AttributeError):
        ocr_options.force_full_page_ocr = True


def _build_pipeline_options(
    *,
    force_ocr: bool,
    device: str | None,
    heading_hierarchy: bool,
    backend_kwargs: dict[str, Any],
) -> Any:
    from docling.datamodel.pipeline_options import PdfPipelineOptions

    opts = PdfPipelineOptions()
    opts.generate_picture_images = True

    # OCR
    if force_ocr:
        opts.do_ocr = True
        _force_full_page_ocr(opts.ocr_options)

    # Device
    if device:
        try:
            opts.accelerator_options.device = device
        except (AttributeError, ValueError) as e:
            logger.warning("docling_device_set_failed device=%r error=%s", device, e)

    if heading_hierarchy:
        enable_heading_hierarchy(opts)

    # Free-form passthrough. Applied last so an explicit option object here
    # overrides the `heading_hierarchy` shorthand above.
    for key, value in backend_kwargs.items():
        if hasattr(opts, key):
            setattr(opts, key, coerce_option_value(getattr(opts, key), value, key=key))
        else:
            logger.warning("docling_unknown_pipeline_option key=%r ignored", key)

    return opts


def convert_pdf_docling(
    path: Path,
    *,
    output_dir: Path | None = None,
    force_ocr: bool = False,
    device: str | None = None,
    page_range: str | list[int] | None = None,
    heading_hierarchy: bool = False,
    backend_kwargs: dict[str, object] | None = None,
) -> IngestResult:
    """Convert a PDF to markdown via Docling.

    Mirrors `_pdf.convert_pdf`'s signature so callers can swap backends
    by name. Returns the same `IngestResult` shape with image refs in
    `images/<basename>` form (translated from Docling's `<!-- image -->`
    placeholders).

    Args:
        path: Source PDF.
        output_dir: Where to save extracted images (created if missing).
            Required for image extraction; if None, image refs are
            dropped from the markdown.
        force_ocr: If True, set `do_ocr=True` and full-page OCR
            (`ocr_options.mode`, or `force_full_page_ocr` before Docling 2.116).
        device: Maps to `accelerator_options.device`. Accepts `"auto"`,
            `"cpu"`, `"cuda"`, `"mps"`, `"xpu"`. `None` leaves Docling's
            default (`"auto"`).
        page_range: 0-based, inclusive. Translated to Docling's 1-based
            tuple. Discontiguous specs collapse to (min, max) with a
            WARNING.
        heading_hierarchy: Infer real heading levels (bookmarks > section
            numbering > font style) instead of Docling's default flat
            single-level output. Off by default — it helps documents with
            an embedded outline or `Section N.` / `N.M` numbering, and
            hurts documents carrying neither. Needs `docling>=2.109`;
            older versions log a WARNING and stay flat. Also promotes the
            resulting tree to start at H1 when Docling emits no title.
        backend_kwargs: Pipeline-option overrides forwarded to
            `PdfPipelineOptions`. Useful keys: `do_formula_enrichment`,
            `do_code_enrichment`, `do_picture_classification`,
            `do_chart_extraction`, `do_table_structure`, `images_scale`.
            Unknown keys log a WARNING and are ignored.
    """
    try:
        from docling.datamodel.base_models import InputFormat
        from docling.document_converter import DocumentConverter, PdfFormatOption
    except ImportError as e:
        raise ImportError(
            "Docling backend requires the docling package. "
            "Install with: pip install pagespeak[pdf-docling]"
        ) from e

    opts = _build_pipeline_options(
        force_ocr=force_ocr,
        device=device,
        heading_hierarchy=heading_hierarchy,
        backend_kwargs=dict(backend_kwargs or {}),
    )

    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)},
    )

    convert_kwargs: dict[str, Any] = {}
    docling_range = _docling_page_range(page_range)
    if docling_range is not None:
        convert_kwargs["page_range"] = docling_range

    result = converter.convert(path, **convert_kwargs)

    markdown_text = result.document.export_to_markdown()
    if heading_hierarchy:
        # Promote first: in the usual no-title case the shift alone brings a
        # seven-hash level-6 heading back inside the six-hash limit.
        markdown_text = promote_headings_without_h1(markdown_text)
        markdown_text = clamp_heading_overflow(markdown_text)
    saved_images: list[Path] = []
    image_refs: list[str] = []
    if output_dir is not None:
        saved_images, image_refs = _save_pictures(result, output_dir / "images")
    markdown_text = _replace_placeholders(markdown_text, image_refs)

    return IngestResult(
        markdown=markdown_text,
        images=saved_images,
        source_format="pdf",
    )
