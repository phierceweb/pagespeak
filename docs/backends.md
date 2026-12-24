# PDF backends

Two general PDF backends. Pick per call via `pdf_backend="docling"` (default) or `pdf_backend="marker"`. A third, special-purpose backend — `pdf_backend="tophat"` — handles **Top Hat quiz-export PDFs** only (text-layer → per-question markdown); see [tophat-quizzes.md](tophat-quizzes.md). A fourth, `pdf_backend="layout"`, reads a book from its text layer through a per-document profile; see [layout-backend.md](layout-backend.md). The rest of this page covers the two general backends.

## When to pick which

| Backend | Pick it for | Avoid it when |
|---|---|---|
| **Docling** (default) | PDFs with an embedded bookmark outline — it takes heading levels from the outline (`--heading-hierarchy`, on by default, below), on Docling 2.115 and 2.155 alike. Without an outline it levels by section numbering (below). Well-formed tables. More figures extracted (~25% more on textbooks). MPS-clean on Apple Silicon, and faster than Marker on CPU. | Code-bearing PDFs: every multi-line code block collapses to one line. Formulas: glyph codes (`n01`) unless `do_formula_enrichment=True`. Scanned PDFs. Non-contiguous page ranges (collapsed to one span). Some layouts that set prose inside figure regions (plugin-UI screenshots, print-format brochures) lose body text — see [When to pick Marker](#when-to-pick-marker). With `--no-heading-hierarchy`, every heading lands at one level. |
| **Marker** (`--pdf-backend marker`) | Formula-heavy PDFs (emits LaTeX). Code-bearing PDFs (keeps multi-line code blocks). Scanned PDFs. Non-contiguous page ranges, e.g. keeping one language of a multilingual manual. A document Docling loses body text on. | Heading hierarchy matters on a PDF with a bookmark outline — Marker guesses levels from font-size clusters, so they shift with the page range and flatten across chunks. Crashes recurrently on Apple Silicon MPS — pass `--device cpu`. Tables occasionally mangled (cell boundaries split words). |

The chunked pipeline flattens Marker's hierarchy too — Marker decides heading depth from local font statistics that don't agree across chunks. The same refit also means Marker's levels change with the **page range**: converting a slice of a document and converting the whole document produce different heading levels for the same pages. See [pipeline.md](pipeline.md) for details. Use `pagespeak convert` for any doc that fits in single-shot, or stay on Docling, which is fast enough on CPU to run most large documents single-process (see [Speed](#speed)).

### When to pick Marker

Docling is the default because it reads heading levels from the document and builds cleaner tables. Pick Marker (`--pdf-backend marker`, from `pagespeak[pdf-marker]`) when:

- **Docling loses body text.** On layouts that set prose inside figure regions, Docling files the prose with the picture and the text never reaches the markdown. `pagespeak audit <out> --text-coverage` compares the output with the PDF's text layer and flags a document that lost text (see [audit.md](audit.md)); run it on the first document of a new class.
- **The PDF carries code, formulas or scanned pages** (the table above).
- **A page is cut from a two-page spread, or a section title repeats atop every page.** The page-box clip and the repeated-text remover ([Marker](#marker), below) are Marker-only.

A folder converted before keeps the reader its run record names; see [Resume safety](#resume-safety).

## `--heading-hierarchy` (Docling only)

Docling can infer real heading levels instead of emitting one flat level. Three signals, in precedence order: **PDF bookmarks/ToC** → **section numbering** → **font style**. On by default; `--no-heading-hierarchy` (`heading_hierarchy=False`) gives Docling's flat single level. Needs `docling>=2.109`; older versions log a warning and stay flat. Marker, tophat and layout ignore the flag.

```bash
pagespeak convert manual.pdf -o ./out                          # Docling, levels inferred
pagespeak convert manual.pdf -o ./out --no-heading-hierarchy   # Docling, one flat level
```

```python
to_markdown("manual.pdf")                             # pdf_backend="docling", heading_hierarchy=True
to_markdown("manual.pdf", heading_hierarchy=False)
```

**When it helps:** documents with an embedded outline, or with `Section N.` / `N.M` numbering. With an outline, most headings that match a bookmark sit at that bookmark's level, on Docling 2.115 and 2.155 alike. On the numbered PDFs measured without an outline, once cleanup had run no section sat above its chapter on either version.

**When it does not:** a document with neither signal gets levels derived from font style alone — consistent, but not a meaningful tree. On Docling 2.115, bare-integer section numbering (`1 Introduction` alongside `1.1 Applications`) can come out inverted, subsections above their parents; on the measured PDFs pagespeak's cleanup left no section above its chapter, and Docling 2.155 did not invert it. A line Docling's layout model mistakes for a title stops the promotion below, so the whole tree sits a level or more under its bookmarks; it happens on both versions. Check the output before adopting it for a document class.

**What it does not do:** it only assigns levels. It never removes a heading, so callouts, figure captions and body labels the layout model mistook for headings stay headings — they just land deeper. The cleanup and structure phases still do that work.

Two corrections pagespeak applies on top of Docling, and they compose:

- **The tree is promoted to start at H1** when Docling emits no title. Docling reserves `#` for a `TitleItem`; a PDF that yields none would otherwise come back with everything at `##` and leave every H1-keyed downstream pass with nothing to act on. Docling renders `level=N` as **N+1** hash marks. With docling-core before 2.103.1, level 6 comes out with seven hashes (invalid markdown), and this shift brings it back inside CommonMark's six-hash limit with all six tiers kept distinct. docling-core 2.103.1 and later write levels 5 and 6 alike, with six hashes, so after the shift a document's two deepest tiers share H5. A document that does have a title is left alone.
- **Any remaining 7-hash heading is clamped to six.** Only reachable with docling-core before 2.103.1, when a title exists (so the promotion doesn't run) and the document uses level 6 — the deepest two tiers merge then, as they always do on later docling-core, rather than emitting headings no parser can see.

## Install

```bash
pip install pagespeak[pdf]              # Docling (default)
pip install pagespeak[pdf-marker]       # Marker
pip install pagespeak[pdf,pdf-marker]   # both — pick at call time
pip install pagespeak[tophat]           # Top Hat quiz backend (light; pypdfium2)
pip install pagespeak[layout]           # layout backend: a book read with its profile (light; pypdfium2)
```

`pagespeak[pdf-docling]` is a second name for `pagespeak[pdf]`.

The Docling extras take versions from 2.109 up to 2.157. On the PDFs measured, later releases put more sections under the wrong heading.

Marker requires Pillow below 11, so the `pdf-marker` extra installs Pillow 10.4. Read [SECURITY.md](../SECURITY.md#converting-untrusted-documents) before converting untrusted documents with it.

If you ask for a backend that isn't installed, pagespeak raises `ImportError` with the exact pip extra in the message. It never falls back to the other reader: with only Marker installed, a PDF needs `--pdf-backend marker`.

## Library API

```python
from pagespeak import to_markdown, chunk

# Single-shot
result = to_markdown(
    "textbook.pdf",
    output_dir="./out",
    pdf_backend="docling",            # the default
    heading_hierarchy=True,           # the default; False puts every heading at one level
)

# Pipeline
mf = chunk(
    "textbook.pdf",
    output_dir="./out",
    pdf_backend="marker",
    workers=4,
    device="cpu",
)
```

## CLI

```bash
pagespeak convert textbook.pdf -o ./out                             # Docling
pagespeak convert textbook.pdf -o ./out --pdf-backend marker        # Marker
pagespeak ingest textbook.pdf -o ./out --pdf-backend marker --workers 4   # backend phase only, chunked-parallel
pagespeak convert ./out                                             # then Phase 3 on the existing raw.md
```

## Common surface — what's identical across backends

These args do the same thing on either backend:

| Arg | What it does |
|---|---|
| `output_dir` | Where extracted images land (`<output_dir>/images/<name>`). |
| `force_ocr` | Force OCR on text-bearing PDFs. Marker: `force_ocr=True`. Docling: `do_ocr=True` + full-page OCR, `ocr_options.mode = FULL_PAGE` (`ocr_options.force_full_page_ocr=True` before Docling 2.116). |
| `device` | Marker: sets `TORCH_DEVICE`. Docling: sets `accelerator_options.device`. Accepts `"cpu"` / `"mps"` / `"cuda"`. |
| `page_range` | 0-based, inclusive. `"0-19"` / `[0,1,2,...]`. Marker accepts non-contiguous; Docling collapses to (min, max) and logs a WARNING. |

## Backend-specific surface — `pdf_backend_kwargs`

Anything past the common surface is reachable via `pdf_backend_kwargs`, a dict forwarded to the active backend's pipeline-options object. On the CLI it is `--pdf-backend-kwargs` with a JSON object, on `convert` and `ingest`:

```bash
pagespeak convert manual.pdf -o out/manual --pdf-backend marker --pdf-backend-kwargs '{"IgnoreTextProcessor_max_streak": 100000}'
```

The kwargs are part of the ingest settings: `.pagespeak-run.json` records them in `resolved_flags` and `ingest_flags`, a later `convert` into the same output dir inherits them (so `--rerun-from ingest` re-reads with them), and resuming from a `raw.md` read with other kwargs is refused. A value JSON cannot encode is recorded as its `repr`.

### Marker

`pdf_backend_kwargs` is merged into Marker's `PdfConverter(config=…)`. Anything Marker accepts in that dict works.

pagespeak runs Marker with its own repeated-text remover in place of Marker's. Marker's drops a page's first or last block when its text recurs across pages (`IgnoreTextProcessor_max_streak`, `IgnoreTextProcessor_common_element_threshold`), which takes running headers away — and with them a section title printed atop each page of its section, every copy, so the section's content lands under the one before. pagespeak's keeps the first copy of any text the remover would leave nowhere else in the document: such a title survives once, and so does a running header or footer whose text appears nowhere else (one stray line per document). A text with a copy elsewhere, and a page number, are dropped as Marker drops them. Copies are matched with Marker's own fuzzy match, so two titles a character apart (`Chapter 1 Overview`, `Chapter 2 Overview`) count as one text and only the first keeps a copy. Marker's own `IgnoreTextProcessor_*` keys still apply; `IgnoreTextProcessor_keep_sole_copy: false` restores Marker's behavior.

pagespeak also clips the text layer Marker reads to each page's visible box. pdftext, which Marker reads text with, places each character relative to the page's CropBox but keeps the characters outside it: a page cut from a two-page spread by its CropBox still carries the facing page's text, joined to its own title when the two share a baseline and font (`Own Title Facing Title`). pagespeak drops each word whose middle lies outside the box before Marker builds the page or reads its tables, and rebuilds what remains of a span; a word the box's edge runs through (a headline across the gutter) goes whole to the page its middle is on, however pdftext split it into spans, and a Chinese, Japanese or Korean character by its own middle; the box is the page's true size (pdftext rounds a page's width and height up to whole points); a page with nothing left inside is OCRed, as Marker OCRs a page without text. A page whose CropBox covers all of its text reads as Marker reads it. Under `--force-ocr` Marker reads the rendered page, which already stops at the box. `PdfProvider_clip_to_page_box: false` turns the clip off. An existing conversion picks this up on a re-ingest from its source (`pagespeak convert <source> -o <out> --rerun-from ingest`).

```python
to_markdown(
    "doc.pdf",
    pdf_backend="marker",
    pdf_backend_kwargs={"output_format": "markdown", "use_llm": False},
)
```

### Docling

`pdf_backend_kwargs` is applied to `PdfPipelineOptions` via `setattr`. Unknown keys log a WARNING and are ignored. A dict given for a nested option object (`ocr_options`, `heading_hierarchy_options`, …) replaces that object with one built from the dict alone: a setting the dict leaves out goes back to Docling's default, including one a flag had put in that object (`--force-ocr`, `--heading-hierarchy`). When the dict cannot build the object (a field the object requires is missing, or the object rejects a key it does not have, as `accelerator_options` does), `docling_option_coercion_failed` is logged. A key Docling drops while building the object is logged as `docling_unknown_pipeline_option key='<option>.<key>'` (pydantic 2.12 or later); a key inside an `engine_options` block is not checked. Docling's options change between releases, so check the log for these lines after upgrading Docling.

| Key | What it does |
|---|---|
| `do_formula_enrichment` | Detect math, output as LaTeX. Default `False`. |
| `do_code_enrichment` | Code-block-specific OCR. Default `False`. |
| `do_picture_classification` | Tag pictures by type (photo/diagram/chart). Default `False`. |
| `do_chart_extraction` | Convert bar/pie/line charts to tabular data. Default `False` (auto-enables `do_picture_classification`). |
| `do_table_structure` | Detect + reconstruct table structure. Default `True`. |
| `images_scale` | Scaling factor for extracted images. Higher = better quality, slower. Default `1.0`. |

```python
to_markdown(
    "math-paper.pdf",
    pdf_backend="docling",
    pdf_backend_kwargs={
        "do_formula_enrichment": True,
        "images_scale": 2.0,
    },
)
```

## Resume safety

Mixing two backends in one pipeline output dir is unsafe — markdown conventions and image filenames differ subtly enough to break anchor maps at stitch time.

`pagespeak convert` takes the reader from the output folder's `.pagespeak-run.json` when `--pdf-backend` is not typed, so a folder read with Marker stays on Marker ([caching.md](caching.md) § "Re-run flag inheritance"). With `--no-inherit`, or from `to_markdown()` (which does not read the record), a `raw.md` read by another reader is refused until `--rerun-from ingest` re-reads it.

`pagespeak ingest` does not read the run record. Name the reader when re-ingesting a folder that was not read with the default.

`pagespeak ingest --workers` (and the `chunk()` library API) records each chunk's backend in `manifest.json`. A second invocation with a different `--pdf-backend` raises:

```
Output dir ./out has chunks completed with backend(s) ['marker']; cannot resume
with pdf_backend='docling'. Pass --pdf-backend marker to resume them. Otherwise:
Re-run with `pagespeak ingest --force` (discards the chunks), or pick a fresh output dir.
```

Chunks an interrupted run read with Marker before Docling became the default resume with `--pdf-backend marker`.

## Speed

On CPU, Docling converted all nine PDFs measured faster than Marker on the same machine — a median of ~8×. Marker also pays a ~30s model-load on the first call in a process. Docling's speed means a large PDF can usually run single-process; the `--workers N` chunked pipeline was built for Marker's per-page cost, and skipping it also avoids Marker's chunk-boundary heading drift.

### Faster Docling on a PDF with a text layer, at a cost (Docling before 2.116)

This recipe works on Docling 2.109–2.115 only (`pip show docling` prints the installed version). Docling 2.116 removed `bitmap_area_threshold` and picks the regions to OCR from the page layout; there the setting is dropped, pagespeak logs `docling_unknown_pipeline_option key='ocr_options.bitmap_area_threshold'`, and the timings below do not apply.

Before 2.116, Docling OCRs every picture region that covers more than 5% of a page, even when the page has a text layer, and that OCR is most of its time on a screenshot-heavy manual. Raising the threshold to Docling's own full-page mark OCRs only pages a picture covers almost entirely (a scanned page), and skips figures and screenshots:

```bash
bin/run convert manual.pdf -o out \
  --pdf-backend-kwargs '{"ocr_options": {"bitmap_area_threshold": 0.75}}'
```

It is not the default because text that exists only as pixels is lost: on one plug-in manual the cover's title was in a picture, so the document lost its top heading and every heading moved up a level, and another lost a logo's letter. A scanned PDF converts the same either way. Measured on four manuals:

| Document | Pages | Time (default → 0.75) | Output |
|---|---|---|---|
| plug-in manual A | 16 | 19.2 s → 2.9 s | lost one OCRed logo letter |
| plug-in manual B | 64 | 28.7 s → 10.0 s | lost the cover title; headings shifted a level |
| plug-in manual C | 29 | 6.7 s → 5.7 s | identical |
| scanned speaker manual | 52 | 89.5 s → 82.7 s | identical |
