# Architecture

## Two entry points

```
                       ┌──────────────────────────────────────────────────────┐
    any doc  ─────────▶│  to_markdown(path)  /  pagespeak convert …           │
                       └──────────────────────────┬───────────────────────────┘
                                                  │
                       ┌──────────────────────────▼───────────────────────────┐
                       │  Ingest phase (_ingest.py + _convert_source.py)      │
                       │  Format dispatch:                                    │
                       │    PDF_SUFFIXES  → _pdf_dispatch (Docling or Marker) │
                       │    MARKITDOWN_SUFFIXES → _docx (MarkItDown)          │
                       │    MARKDOWN_SUFFIXES → _markdown (verbatim)          │
                       │                                                      │
                       │  workers=1 (default): single-process backend call    │
                       │  workers>1 (PDF only): ProcessPool of reader workers │
                       │    ↳ per-chunk page-range prefix on image basenames  │
                       │    ↳ page-anchor ID absolutization across chunks     │
                       │    ↳ concat all chunks into <stem>.raw.md            │
                       │                                                      │
                       │  → writes <stem>.raw.md + images/ (checkpoint)       │
                       └──────────────────────────┬───────────────────────────┘
                                                  │
                       ┌──────────────────────────▼───────────────────────────┐
                       │  Phase pipeline: a list of Phase objects run by      │
                       │  pw-core's sequencer (pw_core.pipeline.sequencer).   │
                       │  Each phase reads its input checkpoint, writes its   │
                       │  output one.                                         │
                       │                                                      │
                       │  ingest    → <stem>.raw.md  + images/                │
                       │  cleanup   → <stem>.cleaned.md   (frontmatter strip  │
                       │              + phash decoration dedup + cleanup)     │
                       │  normalize → <stem>.normalized.md                    │
                       │              └─▶ .heading-normalize-cache/           │
                       │  repair    → <stem>.repaired.md  ($0 heading fixes)  │
                       │  structure → <stem>.structured.md  ($0 doc-level)    │
                       │  vision    ← <stem>.structured.md                    │
                       │              gather (.vision-cache/) + inject + TOC  │
                       │              → <stem>.visioned.md                    │
                       │  split     ← <stem>.visioned.md → sections/ [opt]    │
                       │                                                      │
                       │  --from X / --stop-after X run any contiguous slice; │
                       │  X==X runs exactly one phase. See caching.md.        │
                       └──────────────────────────────────────────────────────┘
```

`to_markdown()` / `pagespeak convert <file>` runs both phases in one call. For very large PDFs, `pagespeak ingest <file> --workers N` runs the backend phase separately (resumable, parallel), then `pagespeak convert <outdir>` runs Phase 3 on the produced `<stem>.raw.md`. Both paths produce the same `IngestResult` shape downstream. See [ingest.md](ingest.md).

## Modules (under `src/pagespeak/`)

Modules are organized into role-based subpackages. All public symbols are re-exported from `pagespeak.__init__`.

### `backends/`

| Module | Responsibility | Lazy import? |
|---|---|---|
| `backends/_marker_ignoretext.py` | Marker's repeated-text remover with one change: it never deletes every copy of a text. A section title printed atop each page of its section keeps its first copy, as does a running header or footer whose text appears nowhere else; a text with a copy elsewhere, and a page number, are still dropped. `IgnoreTextProcessor_keep_sole_copy: false` restores Marker's own behavior. Swapped into Marker's processor list by `_pdf.py`. | yes — `marker`, `rapidfuzz` |
| `backends/_marker_pagebox.py` | Clips the text layer Marker reads to each page's visible box (its CropBox), so a page cut from a two-page spread loses the facing page's text. `clipped_to_page_box()` wraps the pdftext reads Marker's `PdfProvider` and table processor make, for the length of a conversion in `_pdf.py`; `clip_pages()` drops each word whose middle lies outside the page's true box (a word the box's edge runs through goes whole to one page, across spans; a CJK character by its own middle) and rebuilds a span that lost one, before Marker builds the page. A page left with no text is OCRed. `PdfProvider_clip_to_page_box: false` turns it off. | yes — `marker`, `pdftext` |
| `backends/_pdf_dispatch.py` | `convert()` routing: picks Marker, Docling, Top Hat or the layout reader based on `pdf_backend` arg. | — |
| `backends/_pdf.py` | Marker wrapper — `convert_pdf()`. | yes — `marker.*` only on first PDF call |
| `backends/_tophat.py` | Top Hat quiz-export PDF backend (`--pdf-backend tophat`): the data model (`TopHatQuiz`/`TopHatQuestion`), the `pypdfium2` text-layer reader (`extract_lines`), and the `convert_pdf_tophat` entry that wires parse + answers + figures + render. See `docs/tophat-quizzes.md`. | yes — `pypdfium2` only when `pdf_backend="tophat"` |
| `backends/_tophat_parse.py` | Text lines → `TopHatQuiz`: chrome strip, marker segmentation (gradable + bare), stem/option parsing (sequential `A,B,C…` run detection rejects a stem that starts with a capital letter; multi-line options), and fill-in-the-blank parsing (lift the answer value(s), drop the `blankN` labels). | — |
| `backends/_tophat_answers.py` | Reads the *visual* answer key from an answers-populated Top Hat export: the correct option's letter glyph is light grey (`r==g==b`), so it detects grey letters by pdfium fill color and buckets each under its question marker → `{question: [correct letters]}`. Deterministic, $0. | yes — `pypdfium2` |
| `backends/_tophat_images.py` | Extracts embedded figures (recursing into form XObjects) and binds each to its question **by page** (nested figures report form-local coords, so y is unusable). Image-only questions survive; the vision pass captions the figures. | yes — `pypdfium2` |
| `backends/_tophat_render.py` | Parsed Top Hat quiz model → markdown (`## Question N` blocks, figure refs, `✓` + `**Correct answer:**` line). Mirrors `_qti_render.py`. | — |
| `backends/_layout.py` | The layout PDF backend (`--pdf-backend layout`): `convert_pdf_layout()` loads the document's profile (`<source>.layout.yaml`, or `{"profile": …}` in the backend kwargs), reads the profile's pages, builds the markdown, cuts the crops and writes the source map; claims authoritative, authored structure. See `docs/layout-backend.md`. | `pypdfium2` |
| `backends/_layout_profile.py` | `LayoutProfile` and `load_profile()`: a document's YAML profile — page bands, body and heading faces, heading rules, caption/title/credit/list patterns, the chapter opener, title block, skipped and flow-chart pages, picture-only tables transcribed, crop overrides, left-out text. | — |
| `backends/_layout_fields.py` | `Section`: one mapping of a profile read strictly — an unknown key refused, each value's type checked, the field named in the error. | — |
| `backends/_layout_profile_checks.py` | `check_profile()`: a loaded profile's values checked against each other — pages named inside the pages read, bands in order, heading levels 1–6, heading templates, crop and picture boxes with area, transcribed-table rows as wide as their header. | — |
| `backends/_layout_pages.py` | `read_page()`: one page's record — size, crop box, text lines, drawn geometry; `render_page()`: the page as an image in the space it was read in (a page rotation undone). | `pypdfium2` |
| `backends/_layout_chars.py` | A page's characters from pdfium's text layer: hidden (clipped-out) text dropped, glyphs drawn twice kept once, spacing accents folded into their letter (a free-standing acute left as printed, or read as a stress prime where the profile says so). | `pypdfium2` |
| `backends/_layout_lines.py` | Characters into text lines with font runs, per-character x, cap and x-height; superscripts, ion charges, ligature codes, and text set at a right angle. | — |
| `backends/_layout_geometry.py` | `page_geometry()`: picture areas (tiles joined on a grid over the page's crop box), fills with colour, rules, strokes (writing-line candidates), line-art and slim line-art areas. | `pypdfium2` |
| `backends/_layout_tables.py` | Ruled tables read from their drawn grid: connected rule sets, cells (merged where a rule is missing), the lines each cell holds, drawn writing lines as blanks. | — |
| `backends/_layout_page.py` | `classify()`: one page's reading items — furniture (running head, page number, furniture faces, a chapter opener's display type) dropped, tables and figures taken out as floats, writing lines found; `flow_chart()` for a page that is one chart. | — |
| `backends/_layout_figures.py` | `page_figures()`: picture areas matched to their captions (cut at an inner caption, sideways captions, loose pictures grouped); a caption-shaped line no picture takes stays text. | — |
| `backends/_layout_labels.py` | `claim_labels()`: the labels and keys printed around a figure claimed as its text (a key above the art, labels on it, a numbered key below, an instruction line printed over it). | — |
| `backends/_layout_boxes.py` | Boxes in PDF page space: union, nearness, containment, overlap. | — |
| `backends/_layout_text.py` | Running text into markdown: `Doc` (the output being built), `heading_level()` from the profile's rules, `emit_text()` for headings, list items, paragraph continuation; bold and italic runs. | — |
| `backends/_layout_cells.py` | A ruled table's cells: items within a cell, header text with reference lines in parentheses, sideways tables turned. | — |
| `backends/_layout_table_rows.py` | A ruled table's rows: title, header, notes and group columns found; body rows read (sub-rows, ticked items, spanning rows). | — |
| `backends/_layout_table_md.py` | `render_table()`: a ruled table into a pipe table, or a list where the table is one (fill-in terms, terms set in columns, one column, numbered blanks); one picture per row's drawings. | — |
| `backends/_layout_pictures.py` | Pictures: `PageSource` (the open PDF, page records, pages rendered with text painted out), crop naming, a figure's crop box and turn, a cell drawing's ink box; figures, boxes and transcribed picture-only tables rendered. | `Pillow` |
| `backends/_layout_figure_text.py` | A figure's printed text as its label list: a key's letters joined to their names, labels set on two lines joined, numbered labels in number order, marks on the art and credits dropped. | — |
| `backends/_layout_document.py` | `build()`: the profile's pages read in order into one markdown text with its crops (crop overrides applied); the title block, numbered stops for trace headings, section nesting under topic heads. | — |
| `backends/_layout_output.py` | `render_crops()` (each crop at 2× the page, turned upright when printed sideways) and `write_layout_source_map()` (pages read, crops, body band, what is left out on purpose). | `Pillow` |
| `backends/_pdf_docling.py` | Docling wrapper — `convert_pdf_docling()`. | yes — `docling` only on first call |
| `backends/_docling_headings.py` | Docling heading-hierarchy inference for `--heading-hierarchy`: builds the `HeadingHierarchyOptions` instance at full 6-level depth plus `generate_parsed_pages`, coerces dict-valued nested options into their real models, promotes the tree to start at H1 when Docling emits no title (which also pulls level-6's 7-hash render back to valid markdown), and clamps any residual 7-hash heading to six. See `docs/backends.md`. | yes — `docling` only when enabled |
| `backends/_docx_dispatch.py` | DOCX backend selection (`markitdown` vs `python-docx`) — mirrors `backends/_pdf_dispatch.py`. | — |
| `backends/_archive.py` | Zip reads with a decompressed-size cap (`PAGESPEAK_MAX_ARCHIVE_BYTES`, counted as bytes inflate): `copy_member()` for office/EPUB media, `extract_zip()` for Canvas exports (refuses a member path outside the folder, skips symlinks). | — |
| `backends/_docx.py` | MarkItDown wrapper + `zipfile` image extraction for office formats; dispatches EPUB → `_extract_epub_media` and HTML → `_remote_images.download_remote_images`. | yes — `markitdown` only on first non-PDF call |
| `backends/_html_decode.py` | `read_html()` — an HTML file's text for conversion: UTF-8 when it starts with a UTF-8 byte-order mark or its bytes are UTF-8 with few NUL bytes and no escape byte; otherwise decoded exactly as MarkItDown decodes the file (the charset of its first stream guess, or its charset_normalizer guess on a MarkItDown without that method). | — |
| `backends/_remote_images.py` | HTML ingest: download remote `<img>` URLs into `images/<name>` + retarget refs so the vision pass sees them (`download_remote_images`). Thin policy wrapper — the download / naming / retarget / SSRF mechanics are `pw_core.fetch.images.localize_images`; this module owns the `PAGESPEAK_*` knobs (passed in as explicit kwargs) and the pipeline entry points. On by default; gated by `PAGESPEAK_DOWNLOAD_REMOTE_IMAGES`. See `docs/format-support.md` § HTML. | `pw_core.fetch` (core dep) |
| `backends/_image_names.py` | On-disk names for downloaded pictures: the 200-byte cap (`capped_name`), applied by `_remote_images._local_name`. | stdlib only |
| `backends/_local_images.py` | The local half of the same gap: copy sibling-image refs (an HTML bundle's `images/` dir next to the source) into `<out>/images/` + retarget non-canonical refs (`localize_local_images_in_markdown`). Traversal-guarded; on by default; gated by `PAGESPEAK_COPY_LOCAL_IMAGES`. | — |
| `backends/_markdown.py` | Markdown / plain-text passthrough — `convert_markdown()` reads a `.md`/`.markdown` source **verbatim** into `raw.md` (no MarkItDown round-trip, which would re-emit lists/headings lossily). No image extraction; remote refs are localized later in the cleanup phase. Lets an upstream ingester hand off clean markdown. See `docs/format-support.md` § Markdown. | — |
| `backends/_docx_table.py` | GFM table rendering for the python-docx backend. `render_table()` converts Word tables to `\|` rows + `<br>`-joined multi-para cells; called by `_docx_structured.py`. | yes |
| `backends/_docx_structured.py` | python-docx structure-faithful reader. `render_markdown()` walks the body, maps `numPr`/heading-styles to ATX headings + nested lists, coalesces runs, promotes a headless title, runs the heading-quality pass. | yes — `docx` only when `docx_backend="python-docx"` |
| `backends/_docx_walk.py` | Body-order traversal for the structure-faithful DOCX backend: `iter_body()` yields paragraphs and tables in document order, entering content controls. | yes |
| `backends/_docx_para.py` | What the structured reader reads off a paragraph: its `Heading N` level, its style, its own left indent, the indent-driven list depth; and whether the document has any heading. | yes |
| `backends/_docx_images.py` | Inline Word images (DrawingML and VML) as positional `![alt](images/…)` refs for the structured reader, writing the image bytes under `images/`. | yes |
| `backends/_docx_numbering.py` | Word list numbering for the structured reader: `build_level_defs()` reads each level's `numFmt` / `lvlText` / start / legal flag / indent, following a `w:numStyleLink` list style to its definition (the reader nests lists by the format and indent too), and `WordNumbering` counts the way Word does — instances over one definition share a count, a level's use restarts every deeper level, a `startOverride` restarts its level on its instance's first use — to render `1.1.`, `II.`, `b)`: the section numbers on headings numbered through their style. | yes |
| `backends/_docx_numpr.py` | Which Word list and level a paragraph is numbered on: `paragraph_numbering()` resolves `numId` and `ilvl` separately from the paragraph's own `numPr`, then up its style's `w:basedOn` chain, and reports the style chain's own `numId` so the reader can tell a heading continuing its style's list from one numbered on another; `numId` 0 is numbering off. | yes |
| `backends/_docx_runs.py` | One paragraph's inline content → markdown for the structured reader. `render_runs()` coalesces adjacent same-format runs (the `**CO****2**` shatter guard), renders hyperlinks, and recurses into the containers Word nests visible text in — tracked insertions (`w:ins`), fields, content controls, smart tags — plus OMML math and intra-run separators (`w:tab` / `w:br`). `w:del` is deliberately not emitted: that text is struck from the document. | yes |
| `backends/_docx_quality.py` | Heading-quality normalization for the structured reader (pure text, no docx deps): `strip_heading_emphasis`, `is_junk_heading`, `emit_heading`, `demote_nonsection_h1` (bodyless + list-continuation shells). Split out to stay under the file-size budget. See `docs/docx-backends.md`. | — |
| `backends/_qti.py` | Canvas QTI quiz-export backend: `is_qti_export()` (detection), `enumerate_quizzes()` (resolve export + per-exam XML + media map), `convert_qti_exam()` (one exam → raw markdown + its figures), `split_quiz_into_questions()` (per-question docs + frontmatter). See `docs/canvas-quizzes.md`. | — |
| `backends/_qti_parse.py` | QTI + `assessment_meta` XML → normalized `Quiz`/`QuizQuestion` model; per-type correct-answer extraction (`<varequal>` not under `<not>`, read from score-awarding `<respcondition>`s). | — |
| `backends/_qti_render.py` | Normalized quiz model → markdown: exam title as the only `#` H1, each question a `## Question N` heading, answer key marked. | — |
| `backends/_qti_split.py` | Per-question split of a quiz/exam markdown → `sections/Question NNN.md` (rich frontmatter) + master-doc frontmatter. Drives the QTI fan-out (`split_quiz_into_questions`, `exam_frontmatter`) AND the generic pipeline's Top Hat quizzes (`split_quiz_doc`, `quiz_master_frontmatter`); `title_field` selects the `exam:` vs `quiz:` key so both share one schema. | — |

### `models/`

| Module | Responsibility | Lazy import? |
|---|---|---|
| `models/_models.py` | `Diagram`, `IngestResult` dataclasses. No logic. | — |
| `models/_pipeline.py` | `Manifest` dataclass (schema v3) + atomic JSON read/write + per-chunk state helpers (`ChunkState`, each with the backend and settings that read it); `set_plan` shelves completed chunks from another chunk plan. | — |
| `models/_quiz.py` | `Quiz`, `QuizQuestion`, `QuizOption` frozen dataclasses — the QTI parse→render intermediate model. No logic. | — |

### `prompts/`

Versioned LLM-facing prompts: each YAML (`diagram.yaml`, `heading_normalize.yaml`, `heading_normalize_full.yaml`) carries an `agent` slug, a `version`, and a changelog; a sibling `_<agent>.py` renders it at import time. See `docs/diagrams.md` § The prompt.

| Module | Responsibility | Lazy import? |
|---|---|---|
| `prompts/_loader.py` | `load_pagespeak_spec()` — prompt-spec loading via pw-core's `load_prompt` (override chain: `$PAGESPEAK_PROMPTS_DIR` → CWD `config/prompts/` → bundled default). Shared by all per-agent stub modules. | — |
| `prompts/_diagram.py` | Diagram-extraction prompt — renders `diagram.yaml`; exports `DIAGRAM_PROMPT` / `DIAGRAM_PROMPT_VERSION`. | — |
| `prompts/_heading_normalize.py` | Heading-normalize (`llm` mode) prompt — renders `heading_normalize.yaml`. | — |
| `prompts/_heading_normalize_full.py` | Heading-normalize `llm_full` prompt — renders `heading_normalize_full.yaml`. | — |
| `prompts/_heading_normalize_dehead.py` | Heading-normalize `llm_dehead` prompt — renders `heading_normalize_dehead.yaml`. Same headings+anchors payload as `llm_full`, but asks only KEEP/DROP per heading; levels are never reassigned. | — |

### `utils/`

| Module | Responsibility | Lazy import? |
|---|---|---|
| `utils/_phash.py` | `compute_phash`, `cluster_phashes`, `detect_decoration_basenames`, `hamming_distance_hex`. Shared by single-shot and pipeline paths. | `imagehash`/`PIL` only inside `compute_phash` |
| `utils/_caption_key.py` | `caption_key()` — the name a picture's caption is saved under in `.vision-cache/`: its perceptual hash, or for an SVG `svg-` and a hash of the file. Shared by the vision pass, `verify`, `pagespeak pictures` and the web console. | — |
| `utils/_mathml.py` | Presentation-MathML → LaTeX pre-pass for the HTML ingest path (prevents body-text equation flattening). | — |
| `utils/_hash_escape.py` | HTML ingest: text that starts with `#` (`<p># comment</p>`) is marked before markitdown and backslash-escaped where it lands at a line start, so it never becomes a heading; code keeps its `#`. | `bs4` |
| `utils/_html_notation.py` | `write_out_notation()` — HTML ingest: writes into the text what only the page's layout says (the next three modules), between the formula placeholders and the `#` marks. A page with nothing to rewrite passes through unchanged. | `bs4` |
| `utils/_html_scripts.py` | `mark_scripts()` — marks powers and numbers in another base: `10^5`, `*x*^2`, `4_6`. | `bs4` |
| `utils/_html_rowspans.py` | `repeat_merged_cells()` — a table cell that covers several rows is written in each of them; one at the right edge, such as a note beside the whole table, can stay in the first. | `bs4` |
| `utils/_html_list_letters.py` | `letter_lists()` — a list the page letters becomes bullets that open with the letter: `* b) mitosis`. | `bs4` |
| `utils/_html_inline.py` | `INLINE_TAGS`, `block_of()` — which tags run inside a line of text, and the block a piece of text stands in. | `bs4` |
| `utils/_prompts.py` | Re-export shim for `prompts/_diagram.py`'s `DIAGRAM_PROMPT` (stable import path). | — |
| `utils/_html.py` | `html_fragment_to_markdown()` — sanitize + convert an inline HTML fragment to markdown (drop hidden/editor cruft, equation-image→LaTeX, media-token resolve, heading→bold, sub/sup flatten). Used by the QTI backend; available to any caller with inline HTML. | — |
| `utils/_alt.py` | `flatten_alt` — image alt text as one line. A blank line inside alt voids the whole `![alt](target)` ref for `parse_image_refs`; applied at every site that constructs a ref. | — |
| `utils/_pdfium.py` | `object_bounds()` / `outline()` — the pypdfium2 calls named differently in 4.30 (which Marker pins) and 5: a page object's bounds and the bookmark outline. Used by verify's PDF reader and the Top Hat figure reader. | — (callers import `pypdfium2`) |
| `utils/_jsonl.py` | `append_record()` / `read_numbered()` — append-only JSON-lines logs: add one line, read every line with its number. A line that is not a JSON object raises with the file and line. | — |

### `services/`

| Module | Responsibility | Lazy import? |
|---|---|---|
| `services/_diagrams.py` | Vision backends (Anthropic / Claude Code / OpenRouter) + JSON parsing + markdown rewriting. | `anthropic` / `httpx` imported lazily inside the relevant backend |
| `services/_vision_cache.py` | `load()` / `write()` / `diagram_from_cache()` — atomic per-image JSON cache for the single-shot vision pass. Keyed by `caption_key()` ONLY; reused regardless of which backend/model produced it (engine/model recorded as provenance, not a reuse gate). | — |
| `services/_vision_backends.py` | The three `analyze(image) -> Diagram` LLM clients (`Anthropic` / `ClaudeCode` / `OpenRouter`), the `VisionBackend` protocol, and the `build_backend` factory. | `anthropic` inside the Anthropic backend |
| `services/_vision_backend_openrouter.py` | OpenRouter vision backend — `analyze(image) -> Diagram` via the chat-completions endpoint. | `httpx` at call time |
| `services/_vision_inject.py` | Markdown-injection half of the vision pass: `inject_diagrams` (caption + Mermaid rewrite of matching image refs). Re-exported by `_diagrams.py`, with `alt_text_by_basename`. | — |
| `services/_picture_name.py` | The text one use of a picture reads: `text_per_use` puts the source's own name for a small picture in a sentence before the saved caption, in the place of any other name the caption opens with. `is_name` and `named_text` hold the wording rules, `is_icon` the size test (`PAGESPEAK_ICON_MAX_PX`). | — |
| `services/_vision_media.py` | Image media-type lookup shared by the API vision backends. | — |
| `services/_vision_parse.py` | Vision response parsing: model output (raw / fenced / preamble-wrapped JSON) → `Diagram`. | — |
| `services/_vision_validate.py` | Registers the `vision` validator pipeline; records a signal per reply on `llm_run_validations` (empty caption, `is_diagram` with no mermaid). Observability only — never changes what ships. | — |
| `services/_cleanup.py` | Cleanup pipeline (`off` / `basic` / `aggressive`). Each per-line transform exposed as a named function. | yes — only imported when `cleanup != "off"` |
| `services/_cleanup_diagnose.py` | Detect→correct dispatch for whole-document heading cleanup: each demotion pass registers a diagnosis; passes fire only when their defect is present. | — |
| `services/_cleanup_transforms.py` | Per-line cleanup transforms: garbage/HTML/whitespace stripping, numbered-heading promotion + depth-locking, emphasis stripping, list-bullet normalization, cross-ref repair, page-span/ref stripping, Marker-pollution removal. | — |
| `services/_cleanup_links.py` | Per-line split-URL link repair: a link whose visible text and touching characters spell its own target URL becomes `[<url>](<url>)`. | — |
| `services/_cleanup_html.py` | Raw-HTML blocks in prose: line-anchored well-formed `<table>`/`<figure>`/`<img>` blocks → markdown via `utils/_html.py`; `<script>`/`<style>` blocks dropped; closed `<pre>`/`<textarea>` blocks flagged so cleanup leaves them as written. Tag soup and fenced code untouched. | — |
| `services/_cleanup_structure.py` | Structural cleanup passes: heading-slug + anchor-map building, page-ref remapping, recurring-scaffold-heading demotion, consecutive-heading dedup. | — |
| `services/_cleanup_front_matter.py` | Demotes the table-of-contents and title-page lines a PDF backend promoted to headings: TOC entries carrying a printed page number, headings before a book's first chapter, a detailed TOC's chapter labels. | — |
| `services/_cleanup_regexes.py` | Shared regex + constant table for the cleanup passes. | — |
| `services/_table_cells.py` | `split_table_row()` — the pipe-table row → cells splitter shared by cleanup's table normalization, the audit's table checks and `repair-tables`. A backslash-escaped pipe is cell content, not a cell boundary. | — |
| `services/_frontmatter.py` | Template-frontmatter strip for DOCX sources (`strip_template_frontmatter`) — strips *input* boilerplate; distinct from `_provenance.py`, which emits *output* frontmatter. | — |
| `services/_decorations.py` | Decoration phash dedup: `detect_and_strip_decorations()` clusters repeated page-headers / footers / watermarks. A near-exact repeat is dropped unless it is large and used at most 50 times; in a sentence its source text stands in for it, in italics; a merely similar ref with a description degrades to an italic caption, and one without is left alone. | — |
| `services/_outline.py` | Word multilevel-list → heading/list reconstruction. `promote_outline()` runs as cleanup pre-pass before per-line normalizations. | — |
| `services/_fences.py` | `fence_flags()` / `fenced_blocks()` / `apply_outside_fences()` — a `#` inside a fenced block is a comment, never a heading. Every line-scanning heading pass routes through this so fenced code is never rewritten. A language-tagged fence always opens a block (inside one, the block above lost its closer); a definition-list fence (`:   ```` ) opens one. | — |
| `services/_heading_sanity.py` | `demote_prose_heading()` — heuristic post-promote pass that demotes prose-shaped numbered titles back to list items. | — |
| `services/_hierarchy_trust.py` | `hierarchy_is_trusted()` / `record_structured()` / `structure_authoritative()` / `record_hierarchy_source()` / `outline_promoted()` — did the heading depth come from the source (PDF bookmark outline, Word `w:ilvl` / Heading styles, an HTML page's heading tags, a reconstructed outline) or from inference? Gates the cleanup and structure phases' level-rewriting passes, which damage a tree that is already correct. State persists in `.pagespeak-hierarchy.json`. | — |
| `services/_structure_passes.py` | `apply_structure_passes()` — the structure phase's pass sequence (enumerated-item nesting, then flat-H1 demote + orphan-H1 rebalance unless the hierarchy is trusted). | — |
| `services/_heading_normalize.py` | `gather_normalize_levels()` / `apply_normalization()` — opt-in LLM pass that fixes flattened chapter+subsection levels via Claude Code. | yes — only imported when `normalize_headings=True` |
| `services/_normalize_llm.py` | LLM heading-normalize helpers: prompt building, response parsing, the de-headify guards, model/token resolution, response cache key. | yes |
| `services/_normalize_llm_gather.py` | The LLM modes of `gather_normalize_levels()`: one question for a short heading list, chunks stitched on shared headings for a long one (`PAGESPEAK_NORMALIZE_CHUNK_HEADINGS`), then parsing, the de-headify guards and the coverage check. | — |
| `services/_normalize_ask.py` | One heading-normalize question: the response cache (a file per chunk), the mode's prompt, and the call through `invoke_agent`. | `_agent_runtime` at call time |
| `services/_normalize_coverage.py` | Warns when an LLM level response covers too few of the headings it was given — a short response leaves the rest at their extracted level. | — |
| `services/_normalize_heuristic.py` | Deterministic heuristic heading-level assignment + the structural filter (`heuristic` mode). | — |
| `services/_normalize_decision.py` | `resolve_normalize_mode()` — auto-select the heading-normalize engine per document from a $0 no-LLM heading-shape signal (`auto` mode). | — |
| `services/_normalize_step.py` | `normalize_document()` — heading normalize as the normalize phase runs it: settles `auto`, stands a re-leveling mode down on a coherent stated hierarchy, passes the authored-headings claim, then levels the headings. | — |
| `services/_normalize_repair.py` | `repair_headings()` — $0 deterministic post-LLM heading repair (detect→correct, no-op on a clean doc): numbered-depth lock, span-strip, number-only / doubled-text / spaced-divider demotes. | — |
| `services/_fragments.py` | `demote_orphan_fragments()` — demotes short page-margin-junk headings (`EN`, `FR`) at the document's deepest level; a cleanup demotion pass (outline-skipped, registered in `_cleanup_diagnose`). | — |
| `services/_listish_headings.py` | `demote_listish_bare_int_headings()` + `demote_listish_dotted_int_headings()` — document-relative demotion of integer-prefixed list items Marker promoted to headings (`# 19 Pair`, `#### 1. Click.`); fires only when the doc uses the integer prefix as a list, not as its section spine. Cleanup demotion passes (outline-skipped, registered in `_cleanup_diagnose`). | — |
| `services/_toc.py` | `regenerate_toc()` — replaces Marker's structurally-broken pipe-table TOC with a generated bullet list. | — |
| `services/_split.py` | `split_into_sections()` — per-section file writer with optional nested folders + `INDEX.md`. Empty-body filter, chapter-shell preservation, parent breadcrumbs, Chapter-N pattern detection, stale-file cleanup. With `provenance=`, emits **rich** per-section frontmatter — source tags + `doc_title` + derived `section_title` / `section_path` (ancestor breadcrumb, via `_section_path`) / `section_number` / `heading_level`; or a uniform `frontmatter=` block. `authored_levels=True` nests by heading level and keeps a leading number as title text. | yes |
| `services/_split_parse.py` | Markdown → `_Section` tree parsing for the splitter. | — |
| `services/_split_heading.py` | Heading-line parsing for the splitter (level, section number, title) + the document numbering that decides whether a bare-integer prefix (`## 404 Handling`) is a section number or title text; `_parse_authored_heading` reads every heading as unnumbered when the headings are the author's. | — |
| `services/_split_filter.py` | Section-set filtering for the splitter: TOC-phantom dropping, empty-body selection (with chapter-shell preservation), filename-collision dedup. | — |
| `services/_split_pack.py` | Size-targeted section packing (`--split-target-kb`): per-branch fit-or-descend + part-splitting of oversized flat sections. | — |
| `services/_split_identity.py` | Per-section identity frontmatter (`doc_id` / `section_id` / `parent_id` / `order` + the provenance merge). | — |
| `services/_split_paths.py` | Where the splitter writes each section: `handelize`-compatible filename slugs and nested folder paths. | — |
| `services/_split_write.py` | Section file writing for the splitter: image + in-doc-ref rewriting, breadcrumbs, section files and `INDEX.md`. | — |
| `services/_language.py` | Conservative section-language classification for the opt-in `--english-only` split filter (subtree-aggregate + foreign-evidence signals). | — |
| `services/_provenance.py` | `build_frontmatter()` (ordered dict → YAML, JSON-encoded values, skips None) + `build_provenance_frontmatter()` (the opt-in base `source_type` / `source_label` / `source_file` triple). The multi-source RAG tag enabler; the split phase builds the rich per-section block on top of these. Distinct from `_frontmatter.py` (which strips *input* frontmatter). | — |
| `services/_staging.py` | `resolve_staged()` / `staged_sources()` — a `conversions/in` entry is either a file or a *bundle* (a directory holding one deliverable plus its sidecars, so images stay beside the document). Always resolves a bundle to the inner deliverable: a directory input triggers dir-mode, which requires out == in. Used by the web scan. | — |
| `services/_source_pdf.py` | `locate_source_pdf()` — the PDF a document was converted from, by the file name and SHA-256 recorded for the document; `verify`, `repair-tables` and `audit --text-coverage` all ask it. | — |
| `services/_deliver.py` | `strip_for_delivery()` — mirror a converted output dir into a parallel delivery dir keeping only the master `.md` + `sections/` + `images/`; drops stage checkpoints (suffixes derived from the stage registry), dot-files, run records, content caches, chunks, manifests. Handles a single doc or a fan-out export; rebuilds the destination on each run; refuses a destination that overlaps the source, a source holding a folder link that leads back into itself, and a source holding a link that leads to the destination. `REFUSALS` names what the command line and the console show as the message alone, without a traceback. `deliver()` is the same behind the verify gate (`_verify.require_deliverable`), which runs after the path checks; `pagespeak deliver` and the web console call it. | — |
| `services/_deliver_paths.py` | Where `deliver` may write: the folder a destination written with `..` names (`named_folder()`), the destination against the source (`_require_disjoint`), the source's links against the destination (`_require_no_link_into`), `make_destination()` / `remove_made()`, which make a destination not made yet before that check and remove what they made on a refusal, and `_empty()`, which empties an existing destination before a refill. | — |
| `services/_verify_finding.py` | `VerifyFinding` (blocking or note, with a content-derived `key` that survives rebuilds) and `CheckResult` (findings, or why the check did not run). | — |
| `services/_verify_doc.py` | `VerifyDoc` (an out-dir's master, sections, images, run record) and `find_documents()` — the same walk as `deliver`, so verify checks what deliver hands off; `delivery_dir()` mirrors `out` → `delivery`, and `default_in_dir()` is the `in` folder beside `out`, where the source PDF is looked for. | — |
| `services/_verify_output.py` | Picture-file checks for `verify`: `image_links` (a missing file, or one `deliver` leaves behind — outside the document folder, outside `images/` and `sections/`, or a dot-file; master and sections), `orphan_images` (files nothing shows: a picture the source map says the build cut fails, any other is a note), and each shown picture's caption key for the caption checks. | — |
| `services/_verify_captions.py` | Caption checks for `verify`: `captions` (no vision caption and an alt that does not describe the picture, or a failed call's words where the caption goes), `shared_captions` (one cached caption naming the wrong figure/table number), `doubting_captions` (notes: a caption that seems to contradict the description it was given). | — |
| `services/_image_files.py` | `image_files()` — the files at the top of `images/` that vision may send (no dot-files, no folders); one rule for the vision phase, the web console's counts and cost gate, and `pagespeak pictures`. | — |
| `services/_pictures.py` | `picture_report()` for `pagespeak pictures`: every file in `images/` with its label from the last checkpoint before vision, whether the text references it, its size, whether a caption is cached, and whether its label says nothing (verify's `describes_picture`); plus verify's `picture_coverage` and `printed_titles` source checks. `render_report()` is the terminal summary. | — |
| `services/_pictures_sheet.py` | The `pagespeak pictures` contact sheet: one self-contained HTML page (`.pagespeak-pictures.html`, beside the master) of every picture, grouped into silent labels, labelled pictures and files the text does not use. | — |
| `services/_verify_delivery.py` | `delivery_match` for `verify`: the delivered copy equals the out-dir's master, `sections/` and `images/` byte for byte. | — |
| `services/_verify_split.py` | `split_conservation` for `verify`: every master line in exactly one section file, allowing for what the splitter adds (frontmatter, breadcrumb, Subsections list, rewritten paths and links) and drops on purpose (contents entries, a quiz title block, English-only branches). | — |
| `services/_verify_structure.py` | `structure` notes for `verify` (skipped heading levels, headings with no body or subheadings, table rows wider than their header) and `outline` notes (bookmarks no heading carries, matched with spacing set aside). Never blocking. | — |
| `services/_source_map.py` | `SourceMap` + `read_source_map()` / `write_source_map()` — `<doc>/.pagespeak-source-map.json`, written by the build that cut the pictures: pages read, body band, each picture's page and box, what it leaves out on purpose, art behind text it does not keep, and fonts whose stand-in letters show symbols. | — |
| `services/_pdf_glyphs.py` | `page_glyphs()` / `clipped_text()` — a PDF page's glyphs as a reader sees them: double strikes once, ligature halves both, loose accents, sideways text and text its clip path hides dropped, unmapped glyphs marked. | yes — `pypdfium2` |
| `services/_pdf_lines.py` | `read_pages()` / `read_outline()` — the source PDF's own text lines (those inside what the page shows) and bookmarks, built from `_pdf_glyphs` by glyph position rather than content-stream order (super- and subscripts kept with their line), and how far each page is turned. | yes — `pypdfium2` |
| `services/_pdf_layout.py` | `layout_boxes()` — which parts of a PDF page are layout, not drawing: hairlines and thin bars, rectangles, frames drawn in level and upright strokes with rounded corners (stroked, or filled as a thin ring), and runs of type; placed on the page through any form they are drawn in. | yes — `pypdfium2` |
| `services/_pdf_ink.py` | `ink_blobs()` — a page rendered unturned at a pixel per point, without annotations, with its text and layout (`_pdf_layout`) painted out, plus the caller's areas; what ink is left, gathered into blobs on a 6-pixel grid, each small one with the size and look of the whole drawing it is part of. | yes — `pypdfium2` |
| `services/_verify_source.py` | `locate_pdf()` (the source map's PDF while its SHA-256 matches, else `locate_source_pdf()`'s answer under the input folder) and `source_checks()` — reads the PDF once and runs the checks that compare against it. | yes — `pypdfium2` |
| `services/_verify_titles.py` | `printed_titles` for `verify`: printed figure and table titles that never arrive, repeat, sit pages away from their neighbours, or (a figure) have no picture near the caption. | — |
| `services/_verify_lines.py` | `line_coverage` (every body line of the PDF of five words or more near where its neighbours landed, one differing word tolerated) and `line_joins` (consecutive body lines of a column still joined) for `verify`; a turned page or one that shows nothing is noted. Need a source map. | — |
| `services/_verify_line_place.py` | `OutputWords` — a converted document's words indexed for `line_coverage`, and placing one PDF line among them: its words read one by one where its 4-word runs point (one may differ, if the place is near the line before and on no words another line holds exactly), one output copy per printing except along a run of consecutive pages; `tokens()`. | — |
| `services/_verify_pictures.py` | `picture_coverage` for `verify`: ink no cut picture holds (dropped art) or touching a picture's edge (cut short), and a picture's edge running through a label (a short line in another face than the document's body text); a small drawing found on three or more pages (running head and foot and left-out art included) is an icon, a note. Needs a source map. | — |
| `services/_verify_verdict.py` | `Verdict` (PASS/FAIL after the accept list), `load_accepted()` (`.pagespeak-accepted.json`), `render_verdict()` / `render_summary()`, and the `.pagespeak-verdict.md` / `.json` files. | — |
| `services/_verify.py` | `verify_paths()` / `verify_document()` run every check and write each verdict; `fingerprint()`; `require_deliverable()` — the deliver gate, reusing an unchanged document's verdict and ignoring `delivery_match`. Powers `pagespeak verify`. See `docs/verify.md`. | — |
| `services/_audit_finding.py` | `AuditFinding` — the finding every detector returns. Its own module so detector modules share it without importing each other. | — |
| `services/_audit_checks.py` | Pure text-defect detectors for `pagespeak audit` (one `text -> findings` function per observed defect shape: collapsed and misaligned tables, HTML debris, U+FFFD, entities, shattered emphasis, duplicate headings). Fence-aware; detectors report, never fix. | — |
| `services/_audit_lost_column.py` | `lost_table_column` for `audit --text-coverage`: a one-column table, or one whose first column is empty on most rows, flagged when its source page has word pairs that reached the file nowhere (running headers, footers and page numbers aside). | — |
| `services/_audit_extraction.py` | Whole-document extraction-damage checks for `audit`: `collapsed_code_blocks`, `unclosed_code_fence`, `formula_glyph_codes`. Run on the master file only. | — |
| `services/_audit_coverage.py` | `text_coverage` for `audit --text-coverage`: the share of the source PDF's distinct text-layer words that reached `raw.md`, plus the pages whose words mostly never arrived. | yes — `pypdfium2` |
| `services/_audit_image_refs.py` | The image-ref integrity detector (`broken_image_ref`): a ref whose alt voids it for `parse_image_refs`, so no later pass can see the figure. Split out because it reasons about the ref parser rather than prose shapes. | — |
| `services/_audit.py` | `audit_paths()` / `render_report()` — walks final artifacts (skips checkpoints, `chunks/`, dot-dirs), adds file-context checks (orphan-shell sections, dangling image refs), aggregates an `AuditReport`. Powers `pagespeak audit`. See `docs/audit.md`. | — |
| `services/_image_refs.py` | `parse_image_refs()` / `replace_image_refs()` / `ImageRef` — the shared `![alt](target "title")` parser every ref-scanning pass uses instead of its own regex, so bracketed alt text and CommonMark titles are handled identically everywhere. `alt_text_by_basename()` maps each picture to its first source text (feeds the alt-aware prompt); `stands_in_a_sentence()` says whether words stand beside a ref on its line. Also `degrade_missing_image_refs()` — rewrites an image ref whose local target is missing on disk into its alt text (an italic caption); external `http`/`data` refs untouched. The complementary FIX to the audit's `dangling_image_ref` check; runs in the vision phase so a broken `![alt](missing)` link becomes the RAG-usable description. | — |
| `services/_vision_audit.py` | `audit_vision()` / `check_identity_divergence()` — flags likely-confabulated vision captions by comparing each generated caption (`.vision-cache`) to the author's source alt (`structured.md`): a caption that keeps none of the alt's subject words is a candidate. Domain-agnostic (generic figure/English filter only), $0, no LLM. Powers `pagespeak vision-audit`. See `docs/audit.md`. | — |
| `services/_table_repair.py` | `repair_collapsed_tables()` / `repair_split_tables()` — splice the clean grid Docling extracts from a broken table's PDF page in place of Marker's (a `<br>` mega-cell, or a cell split over rows). Pure splice logic (find broken tables, refuse a splice that loses words or carries a neighbouring table; matching is `_table_match`) + injected I/O helpers (`locate_pages_in_pdf`, `docling_page_md`). Powers `pagespeak repair-tables`. | yes (`pypdfium2` / Docling backend imported lazily in the I/O helpers) |
| `services/_table_match.py` | Markdown table blocks (`_markdown_table_blocks`, outside fences) and `match_table`: the Docling table on a page that matches a Marker one, by token overlap scored both ways, skipping a candidate that is collapsed itself or drops a value the original had. | no |
| `services/_convictions.py` | The conviction log (`convictions.jsonl` in the conversions folder): `new_record()`, `append()`, `read_lines()`, `fold()` by id, `find_open()` / `resolve()` to close a record with a second line, and `gold_fixture()` for `qmd bench`. Appended, never rewritten. | — |
| `services/_qmd_search.py` | `search()` — runs `qmd query … --format json --full-path` and returns the hits in rank order with on-disk paths. The only module that runs `qmd`; `QmdNotInstalledError` when the command is missing. | — |
| `services/_scalpel.py` | `edit()` — one heading raised, lowered or made a plain line by its exact text: markdown in, markdown and one `Change` per heading out; only the heading lines moved are rewritten. `replay()` makes logged edits again and reports each as applied, already in place or no longer matching. | — |
| `services/_scalpel_log.py` | The scalpel log (`.pagespeak-scalpel.jsonl` in the document's folder): `append()` one line per heading changed, `read()` every entry or raise on one `replay` cannot apply. Appended, never rewritten. | — |
| `services/_table_words.py` | The tokens a table splice must keep, counted: `lost_words` (words, whole numbers with their sign, symbols; tags, entities, anchor/URL link targets, emphasis and LaTeX span markup read through; a word a hyphen split at a line break rejoined when the replacement has it whole) and `absorbs_other_table`. | no |
| `services/_chunk_rewrite.py` | Chunk-worker output rewriting: per-chunk image-basename prefixing + page-anchor ID absolutization, so concatenated chunks don't collide. | — |
| `services/_presets.py` | Curated config presets for `to_markdown` / `pagespeak convert` (`rag-default`, `flat`, `textbook`, `archival`, `qti`). | — |
| `services/_rerun.py` | Cache invalidation for `--rerun-from <stage>` / `pagespeak invalidate`: `RERUN_STAGES` + the `PAGESPEAK_REGISTRY` stage→file registry; `refuse_reingest_of_output_folder` (an output folder holds no source to re-ingest); `require_checkpoint_stem` (a document name the folder's checkpoints do not carry is refused before anything is deleted). | — |
| `services/_run_record.py` | Writes `<output_dir>/.pagespeak-run.json` (resolved flags + counts + source identity) after every successful run. | — |
| `services/_baseline.py` | Baseline snapshots — `save_baseline()` preserves a run's deliverables under `.baselines/<label>/` for later comparison. | — |
| `services/_baseline_diff.py` | Baseline diff — run-record field diff, section-set add/remove/rename detection, per-section line-count rollup. | — |

### `orchestrators/`

| Module | Responsibility | Lazy import? |
|---|---|---|
| `orchestrators/_dispatch.py` | `to_markdown()` impl: thin adapter — preamble (preset/flag resolution, dir-mode, cache invalidation, run-record) builds a `PipelineContext`, calls `run_pipeline`, then teardown. No inline stage logic. Detects a QTI export (`is_qti_export`) and delegates to `_qti_export.run_qti_export` (fan-out). | — |
| `orchestrators/_dispatch_setup.py` | `to_markdown` setup helpers: preset/flag resolution, the `workers > 1` flag guard, dir-mode input resolution. | — |
| `orchestrators/_dispatch_finish.py` | `write_final_outputs()` — `to_markdown`'s last step: writes the master `<stem>.md` (unless stopped before `vision`) and `.pagespeak-run.json`. | — |
| `orchestrators/_resume.py` | Resume helpers for the single-shot dispatcher (`_try_resume_from_checkpoint` / `_try_resume_from_cleaned`); `recorded_ingest_flags` / `assert_ingest_flags_match` refuse a `raw.md` ingested with other settings. | — |
| `orchestrators/_qti_export.py` | `run_qti_export()` — fan-out: one independent full-pipeline document per exam (per-exam ingest → dir-mode `to_markdown` for cleanup/vision/checkpoints → master doc → per-question split). | — |
| `orchestrators/_phase.py` | The `Phase` protocol: `name`, `is_fresh(ctx)`, `run(ctx)`. A phase's on-disk checkpoint is its sole interface to its neighbours. | — |
| `orchestrators/_phases.py` | The seven concrete phases (`Ingest`/`Cleanup`/`Normalize`/`Repair`/`Structure`/`Vision`/`Split`) + `build_phases()`. Each `run()` reads its input checkpoint and writes its output one; `_load_input` hydrates a phase's input checkpoint when started mid-pipeline (no-op in the full run). | — |
| `orchestrators/_split_output.py` | `SplitPhase`'s section-writing + master frontmatter, extracted to stay under budget: quiz docs (`source_type=="quiz"`) split with rich per-question frontmatter via `backends/_qti_split`; everything else gets the rich per-section provenance (`doc_title` + breadcrumb locators) when source flags are set, and splits by heading level when ingest recorded `authored_headings`. | — |
| `orchestrators/_context.py` | `PipelineContext` — resolved config + derived checkpoint paths + mutable `IngestResult`; `do_normalize`/`do_vision` props. Data only. | — |
| `orchestrators/_ingest.py` | `ingest()` — unified backend phase. `workers=1` runs single-process; `workers>1` runs `_chunk.py` workers then concatenates. A QTI export is rejected here (it fans out per exam — use `convert`). Writes `<stem>.raw.md` + `images/`, and stamps its ingest flags into `.pagespeak-run.json` (merged into an existing record). | yes (delegates to `backends._pdf_dispatch` per chunk) |
| `orchestrators/_ingest_table_repair.py` | `maybe_repair_tables()` — the ingest phase's `--repair-tables` sub-step: runs `services/_table_repair.py` on a freshly read Marker PDF, and warns when the PDF was read with another reader or its `raw.md` was reused. | — |
| `orchestrators/_ingest_chunks.py` | `assemble_chunks()` — a chunked ingest's completed chunks concatenated into `<stem>.raw.md` + a flat `images/`; `PartialIngestError` and `assert_ingest_complete()`, which refuses to build a document from an ingest that left chunks unfinished. | — |
| `orchestrators/_convert_source.py` | `convert_source()` — the format → backend dispatch shared by `ingest()` and the ingest phase. Canonical `PDF_SUFFIXES` / `MARKITDOWN_SUFFIXES` / `MARKDOWN_SUFFIXES` format-suffix sets live here. | yes (backends imported lazily per format) |
| `orchestrators/_chunk.py` | `chunk()` — ProcessPoolExecutor of reader workers, page-range slicing, max-pages cap, resume via manifest. Used internally by `_ingest.py` when `workers>1`. Per-chunk output rewriting lives in `services/_chunk_rewrite.py`. | yes |
| `orchestrators/_chunk_sizing.py` | `resolve_chunk_pages()` / `resolve_workers()` / `resolve_cli_workers()` — pages per chunk and worker count (explicit value > `PAGESPEAK_CHUNK_PAGES` / `PAGESPEAK_WORKERS` > default), and whether the CLI chunks at all. | — |

### `cli/`

| Module | Responsibility | Lazy import? |
|---|---|---|
| `cli/__init__.py` | Typer app, validators, `--version`, `main()` entry point. | — |
| `cli/_backend_kwargs.py` | `--pdf-backend-kwargs` for `convert` and `ingest`: the JSON object parsed and refused unless it is one. | — |
| `cli/_convert.py` | `convert` subcommand — accepts a file path (runs ingest + Phase 3) or an output dir with `<stem>.raw.md` (Phase 3 only). | — |
| `cli/_convert_options_source.py` | `convert`'s option declarations for what to read and how: the input and output folder, the preset, PDF reading (backend, its kwargs, heading hierarchy, OCR, device, page range), the HTML base URL, cleanup and cross-refs, decorations, table repair, frontmatter stripping, DOCX and QTI switches. | — |
| `cli/_convert_options_run.py` | `convert`'s option declarations for what the run does: vision, normalize, splitting, provenance, inheritance, re-runs and phases, workers. | — |
| `cli/_convert_report.py` | What `convert` echoes after a run — the master path plus format/image/diagram/section counts, or the per-quiz summary for a QTI export, or the checkpoint notice for an early `--stop-after`. | — |
| `cli/_inherit.py` | Run-record flag inheritance for `convert` — output-shaping flags not passed explicitly default to the dir's `.pagespeak-run.json` `resolved_flags`; `--no-inherit` disables. Engine/spend flags never inherit. | — |
| `cli/_manifest_seed.py` | First-conversion defaults for `convert` from a pagespring `manifest.json` beside the input: `provenance` on and `source_label` from its `title`, only while the output dir has no run record. Typed flags and an explicit `--preset` win; `--no-inherit` disables. | — |
| `cli/_help_text.py` | Help strings derived from live config rather than restated — `--normalize-headings-model` names each mode's routed model, so the text cannot drift from `model_router.yaml`. Falls back to a claim-free sentence when the config is unreadable. | — |
| `cli/_ingest.py` | `ingest` subcommand — backend phase only (`--workers` flag for chunked-parallel PDF). | — |
| `cli/_invalidate.py` | `invalidate` subcommand — bust caches at a stage (plus downstream structural files) without re-running. | — |
| `cli/_baseline.py` | `baseline` subcommand (`save` / `list` / `diff`) — snapshot a run's deliverables; compare runs. | — |
| `cli/_deliver.py` | `deliver` subcommand — strip an output dir to delivery-ready files (master `.md` + `sections/` + `images/`); refuses a document that fails verify. | — |
| `cli/_verify.py` | `verify` subcommand — PASS/FAIL per converted document, verdict written beside each master; exit 1 on any FAIL. | — |
| `cli/_pictures.py` | `pictures` subcommand — settle a document's pictures before captions are paid for: prints the picture summary and writes the contact sheet; never fails. | — |
| `cli/_audit.py` | `audit` subcommand — output-defect scan over converted output dirs / files; exit 1 on errors. | — |
| `cli/_repair.py` | `repair-tables` subcommand — Docling-splice fix for collapsed tables in an existing out-dir; patches `<stem>.raw.md`, `--dry-run` previews. | — |
| `cli/_convict.py` | `convict add` / `list` / `export-gold` subcommands — record a search that missed its section, list the records, write them as a `qmd bench` fixture. | — |
| `cli/_scalpel.py` | `scalpel promote` / `demote` / `dehead` / `replay` subcommands — change one heading by hand in `<stem>.structured.md`, log the edit, print the rebuild command; `replay` makes the logged edits again. | — |
| `cli/_vision_audit.py` | `vision-audit` subcommand — flag likely-confabulated vision captions; `--summary-only` for totals, `--strict` exits 1 on findings. | — |

### `web/`

Optional layer, behind the `pagespeak[web]` extra (FastAPI + uvicorn + jinja2). Never imported by the core library or CLI; consumers of `to_markdown` pay zero weight for it.

| Module | Responsibility | Lazy import? |
|---|---|---|
| `web/__init__.py` | `create_app()` — app factory; mounts `pw_core.web.llm_admin` + routers. | yes — `fastapi` only when the extra is installed |
| `web/__main__.py` | `python -m pagespeak.web` — run the console under uvicorn. | — |
| `web/_config.py` | `WebConfig` — reads `PAGESPEAK_CONVERSIONS_DIR` / `PAGESPEAK_WEB_HOST` / `PAGESPEAK_WEB_PORT` / `PAGESPEAK_WEB_CONCURRENCY`. | — |
| `web/_command.py` | Builds the `pagespeak convert` argv + per-job paths for the worker subprocess. | — |
| `web/_db.py` | One-call DB initialization for the web console. | — |
| `web/_security.py` | Request middleware: refuses a `Host` outside the allowlist (DNS rebinding), a write a browser marks as cross-site, and a body over `PAGESPEAK_WEB_MAX_UPLOAD_BYTES` (`BodyLimit` counts a body with no `Content-Length` as it arrives); sets a nonce-based Content-Security-Policy and `nosniff` on every page. | — |
| `web/_upload.py` | `upload_target` / `save_upload` — an upload lands in `conversions/in/` only as a plain file name, never through a staged symlink or folder, streamed to a temp file under the size cap and swapped in when complete. | — |
| `web/_scan.py` | `conversions/in` + `conversions/out` scanner and reconciler → Conversion list/detail. Reuses `orchestrators._dispatch.resolve_dir_mode_stem` to extract the checkpoint stem. | — |
| `web/_cost.py` | Cache-miss pre-flight: counts images in `images/` vs captions saved in `.vision-cache/`; produces a grounded cost estimate for the confirm dialog. | — |
| `web/_jobs.py` | Registers the `pagespeak_convert` pw_core job kind (inputs/outputs schema); `options_from_form` turns the run form into its options. | — |
| `web/_reader.py` | `reread_on_reader_change` — a run choosing another PDF reader than the one behind `raw.md` gets `--rerun-from ingest` (refused with workers > 1). | — |
| `web/_worker.py` | In-process background worker: `JobRepo.claim_next(kinds=["pagespeak_convert"])` → phase-driver subprocess loop (`pagespeak convert <out_dir> --from P --stop-after P <options>`). Passes `PAGESPEAK_JOB_ID` env so pw_core attributes LLM rows to the job. | — |
| `web/api/pages.py` | HTML routes: home/queue, new-conversion form, detail cockpit. | — |
| `web/api/actions.py` | Action routes: submit job, cancel, retry, upload source file. | — |
| `web/api/partials.py` | HTMX partial routes: live queue table, phase strip, log tail. | — |

**Worker → subprocess → checkpoint data flow:** the worker spawns `pagespeak convert <out_dir> --from <phase> --stop-after <phase>` as a subprocess per job (not one subprocess per phase — the CLI slice covers the full requested range). Subprocess isolation keeps Marker/torch and the macOS `ProcessPoolExecutor` quirks out of the web process. On phase completion, the checkpoint is written to `conversions/out/<dir>/`; the HTMX phase strip reads checkpoint presence on every poll. See [docs/web.md](web.md).

### Root

| Module | Responsibility |
|---|---|
| `__init__.py` | Re-exports public API: `to_markdown`, `ingest`, `chunk`, dataclasses, type aliases. |
| `_agent_runtime.py` | Thin seam over pw-core's LLM stack: `invoke_agent` (routes via `pw_core.llm.router`, records via `tracked_messages_call`), `agent_option`, recording re-exports, and the packaged-`model_router.yaml` bootstrap. |
| `_db.py` | Pagespeak DB configuration — thin wrapper over pw-core's connection helpers (`DATABASE_URL`). |

Lazy imports matter: a consumer that only ever processes DOCX never pays the cost of installing or importing torch / surya.

## Data flow

1. **Ingest phase** (`orchestrators/_ingest.py`) reads the file extension — canonical suffix sets `PDF_SUFFIXES`, `MARKITDOWN_SUFFIXES`, and `MARKDOWN_SUFFIXES` live in `_convert_source.py` — and routes to `backends/_pdf_dispatch.py` (Docling by default, or Marker), `backends/_docx.py` (MarkItDown), or `backends/_markdown.py` (verbatim passthrough for `.md`/`.markdown`). Unknown extensions raise `ValueError`. With `workers=1` (default), a single backend call processes the full document. With `workers>1` (PDF only), a `ProcessPoolExecutor` runs the reader on N-page chunks in parallel; `_chunk_rewrite.py` prefixes each chunk's image basenames with the page-range and absolutizes page-anchor IDs before concatenation. Either way the phase concludes by writing `<stem>.raw.md` + `images/` as a checkpoint.
2. **MarkItDown side-effect.** For office zip formats (DOCX/PPTX/XLSX), `_docx.py` extracts everything under `word/media/`, `ppt/media/`, or `xl/media/` into `output_dir/images/`. For EPUB it pulls embedded images out of the zip by extension; for HTML (where images are remote `<img>` URLs) it downloads each one via `_remote_images.py` and retargets the ref to `images/<name>` — both so the vision pass has local files to process. Local sibling refs (a saved-webpage bundle's `images/` dir next to the source) are copied into `output_dir/images/` by `_local_images.py` at the end of ingest (and again idempotently at cleanup for resume paths). If MarkItDown's markdown lacks image refs but images were extracted, an "Extracted Images" section is appended so the diagram pass has anchors.
3. **Phase pipeline — sequential, deterministic.** `to_markdown()` builds a `PipelineContext` and calls `pw_core.pipeline.sequencer.run_pipeline()` over the ordered `Phase` list from `orchestrators/_phases.build_phases()` (resume freshness is injected as a `skip_fresh` closure over each phase's `is_fresh`). Each phase reads its input checkpoint and writes its output checkpoint, so the sequencer can run any contiguous slice — `--from <phase>` (begin there, hydrating from the on-disk checkpoint), `--stop-after <phase>` (halt after), `--from X --stop-after X` (exactly one phase). The default run executes every phase in this order, which preserves correctness:
   - **Cleanup** (`services/_cleanup.py`) — begins with an outline reconstruction pre-pass (`services/_outline.promote_outline`) that converts Word multilevel-list indentation to heading/list structure; then per-line normalizations; numbered headings run through `_heading_sanity.demote_prose_heading` to undo wrong promotions. Snapshot to `<stem>.cleaned.md`.
   - **Strip decoration refs** (`services/_decorations.py`) — runs at the start of the cleanup phase, before the line transforms: perceptual-hash clustering identifies repeated page headers / footer logos. A near-exact repeat is removed unless it is large and used at most 50 times, and inside a sentence its source text stays in italics; a merely similar picture with a description degrades to an italic caption, one without is left alone.
   - **Gather + apply normalize** (`services/_heading_normalize.py`, opt-in) — heuristic computation OR one LLM call. Snapshot to `<stem>.normalized.md`.
   - **Repair** (`services/_normalize_repair.py`) — $0 deterministic detect→correct heading fixes on the frozen `normalized.md` (numbered-depth lock, span-strip, number-only / doubled / spaced-divider demotes); no-op by diagnosis on a clean doc. Snapshot to `<stem>.repaired.md`. Being its own phase lets `--from repair --stop-after repair` iterate the fixes for free without re-paying normalize.
   - **Structure** (`services/_enumerated_nest.py` + `services/_flat_source_demote.py` + `services/_h1_ratio_rebalance.py`) — $0 holistic doc-level passes on the frozen `repaired.md` (enumerated-item nesting, flat-H1-run demote, orphan-H1 rebalance); no-op on docs with a healthy heading pyramid. Snapshot to `<stem>.structured.md`.
   - **Gather diagrams** (`services/_diagrams.gather_diagrams`, opt-in): per-image fanout — caption key → cache lookup → backend call on miss → cache write. Vision reads `<stem>.structured.md` and runs on the cleaned, normalized, repaired, structurally-rebalanced heading shape.
   - **Inject diagrams** — embed captions + mermaid blocks into the markdown.
   - **Regenerate TOC** (replace Marker's broken pipe-table TOC with a generated bullet list).
   - **Degrade missing image refs** (`services/_image_refs.degrade_missing_image_refs`) — any `![alt](target)` whose local target is missing on disk becomes its alt text (an italic caption), so a broken link is preserved as the RAG-usable description instead of a dead `![alt](missing)`. Runs regardless of whether vision was enabled (vision resolves refs whose images exist; this handles the rest). Vision's phase concludes by snapshotting the post-inject + post-TOC + post-degrade markdown to `<stem>.visioned.md` — its structural checkpoint, so `split` is independently runnable from the true post-vision state.
   - **Split sections** (opt-in) — reads `<stem>.visioned.md` (in a full run, the in-memory result, byte-identical) and writes `<output_dir>/sections/` with `INDEX.md` and breadcrumb headers; the consolidated `result.markdown` is unchanged.

The cache layers and re-test ergonomics around these stages are documented in [caching.md](caching.md).

## Why two format backends

Docling and Marker are purpose-built for PDF (Docling is the default; [backends.md](backends.md) says when to pick Marker). MarkItDown is purpose-built for "give the LLM something readable" across the office formats and the misc bag (CSV/JSON/XML/EPUB/HTML). Using each for what it's strongest at means we don't compromise on either path.

The cost is a single dispatch-by-extension function. That's it.

## Why two execution models within ingest

`workers=1` (default) is right for any document that fits in memory. Below ~50 pages the chunked-parallel overhead (manifest writes, image flattening, page-range rewriting) buys nothing.

`workers>1` buys three things for very large PDFs (~500+ pages):

- **Resume across crashes.** Each chunk's output is a checkpoint.
- **Parallel workers.** `ProcessPoolExecutor`, up to N workers.
- **Separation of backend and Phase 3.** Run the reader once; iterate on cleanup / normalize / split many times against the same `<stem>.raw.md`.

The trade-off — chunking flattens Marker's heading hierarchy because Marker decides depth from local font statistics that don't agree across chunks — is documented in [ingest.md](ingest.md).

## Error contract

| Failure | Behavior |
|---|---|
| Sandbox blocks `ProcessPoolExecutor` startup (chunked ingest) | `PermissionError` pointing at [operations.md](operations.md) |
| Unsupported file extension | `ValueError` |
| File doesn't exist | `FileNotFoundError` |
| Backend not installed | `ImportError` with the pip extra in the message |
| `ANTHROPIC_API_KEY` missing during diagram pass | `anthropic.AuthenticationError` surfaces to caller |
| Single diagram extraction fails | WARNING logged; caption-only `Diagram` returned; processing continues |

A flaky network on image 47 doesn't kill an ingest of 50 images. The non-fatal contract for single-image vision failures is deliberate.
