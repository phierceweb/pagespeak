"""PDF-backend selection: pick `marker`, `docling`, `tophat` or `layout` per call.

Pagespeak's PDF backends:

- **Docling** (`_pdf_docling.convert_pdf_docling`) — the default. Levels from
  PDF bookmarks / numbering / font style with `heading_hierarchy`, one flat
  level without it. TableFormer-grade tables, MPS-clean, faster on CPU.
  Collapses multi-line code blocks; formulas become glyph codes unless
  `do_formula_enrichment`.
- **Marker** (`_pdf.convert_pdf`) — heading levels come from font-size
  clusters, so they shift with the page range and flatten across chunks;
  keeps LaTeX formulas and multi-line code; surya can crash on MPS.
- **Top Hat** (`_tophat.convert_pdf_tophat`) — special-purpose, for Top Hat
  quiz-export PDFs only. Reads the text layer (no layout/ML), promoting each
  `Question N` marker to a `## Question N` heading so the pipeline splits one
  file per question; marks the correct answer (grey-letter signal) and extracts
  embedded figures for the vision pass. Lightweight (`pypdfium2`).
- **Layout** (`_layout.convert_pdf_layout`) — reads a book from its text layer
  with a per-document profile (`<source>.layout.yaml`): fonts to heading levels,
  ruled tables from their grid, figures matched to captions. Lightweight
  (`pypdfium2`); see docs/layout-backend.md.

The `convert(name)` factory returns the right callable. Both convert
functions accept the same kwargs and return the same `IngestResult`
shape, so callers (`_dispatch.to_markdown`, `_chunk._run_one_chunk`)
need only forward arguments.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pw_foundation.utils.env import resolve_str

from ..models._models import IngestResult

PdfBackendName = Literal["marker", "docling", "tophat", "layout"]
DEFAULT_PDF_BACKEND: PdfBackendName = "docling"

DOCLING_MISSING = (
    "PDFs are read with Docling unless --pdf-backend names another reader, and the "
    "docling package is not installed. Install it with: pip install pagespeak[pdf] — "
    "or read with Marker: --pdf-backend marker (pip install pagespeak[pdf-marker])."
)

# Type for any backend's convert callable.
PdfConverter = Callable[..., IngestResult]

# Operational tunable (env-configurable): lets the user pin
# a default torch device (`cpu` / `mps` / `cuda`) in `.env` rather than
# typing `--device cpu` on every call. Use case: Apple Silicon machines
# that hit the surya/MPS crash
# can set `PAGESPEAK_DEFAULT_DEVICE=cpu` once and forget. Explicit
# `--device` / `device=` still wins.
_DEFAULT_DEVICE_ENV_VAR = "PAGESPEAK_DEFAULT_DEVICE"


def _resolve_device(explicit: str | None) -> str | None:
    """Resolve the torch device: explicit arg > `PAGESPEAK_DEFAULT_DEVICE` env > None.

    `None` means "leave the torch device unset and let the backend pick".
    """
    value: str | None = resolve_str(explicit, _DEFAULT_DEVICE_ENV_VAR, default=None)
    return value


def get_pdf_converter(name: PdfBackendName) -> PdfConverter:
    """Return the convert function for the named PDF backend.

    Raises `ImportError` (with the exact pip extra) if the backend's
    package isn't installed. Raises `ValueError` for unknown names.
    """
    if name == "marker":
        from ._pdf import convert_pdf

        return convert_pdf
    if name == "docling":
        try:
            from ._pdf_docling import convert_pdf_docling
        except ImportError as e:
            raise ImportError(DOCLING_MISSING) from e
        return convert_pdf_docling
    if name == "tophat":
        try:
            from ._tophat import convert_pdf_tophat
        except ImportError as e:
            raise ImportError(
                "The Top Hat PDF backend requires pypdfium2. "
                "Install with: pip install pagespeak[tophat]"
            ) from e
        return convert_pdf_tophat
    if name == "layout":
        try:
            import pypdfium2  # noqa: F401
        except ImportError as e:
            raise ImportError(
                "The layout PDF backend requires pypdfium2. "
                "Install with: pip install pagespeak[layout]"
            ) from e
        from ._layout import convert_pdf_layout

        return convert_pdf_layout
    raise ValueError(
        f"Unknown pdf_backend: {name!r}. Valid: 'marker' | 'docling' | 'tophat' | 'layout'."
    )


def convert(
    name: PdfBackendName,
    path: Path,
    *,
    output_dir: Path | None = None,
    force_ocr: bool = False,
    device: str | None = None,
    page_range: str | list[int] | None = None,
    heading_hierarchy: bool = False,
    backend_kwargs: dict[str, Any] | None = None,
) -> IngestResult:
    """Single entry point for both PDF backends. Routes to the right
    converter and forwards the common args. `backend_kwargs` is the
    backend-specific escape hatch (e.g. `docling_kwargs` /
    `marker_kwargs` from `to_markdown`).

    `heading_hierarchy` is honoured by Docling only; the other backends
    accept and ignore it."""
    converter = get_pdf_converter(name)
    return converter(
        path,
        output_dir=output_dir,
        force_ocr=force_ocr,
        device=_resolve_device(device),
        page_range=page_range,
        heading_hierarchy=heading_hierarchy,
        backend_kwargs=backend_kwargs or {},
    )
