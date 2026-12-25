# Usage

## Two API entry points

| Entry point | When |
|---|---|
| **`to_markdown()`** / `pagespeak convert <file>` | **Default.** One call, full backend + Phase 3, full heading hierarchy preserved. Works on any format and any doc that fits in memory. |
| **`pagespeak ingest <file> --workers N`** then **`pagespeak convert <outdir>`** | Opt-in for very large PDFs (~500+ pages) where resume-on-crash matters and you want to iterate on Phase 3 without repeating the backend. PDF-only for chunked path (`workers>1`). See [docs/ingest.md](ingest.md). |

## Library

```python
from pathlib import Path
from pagespeak import to_markdown

result = to_markdown(
    "manual.pdf",
    output_dir=Path("./out"),
    diagrams=True,
    vision_cache_only=False,        # True → vision reads only .vision-cache/; zero LLM calls; skips uncached images
    vision_model=None,             # None → the backend's model in the router file (Sonnet on claude_code)
    force_ocr=False,               # PDF-only; force OCR even on text-bearing PDFs
    cleanup="basic",               # "off" | "basic" | "aggressive"
    cross_refs="keep",             # "keep" | "strip" | "remap" — [label](#page-X-Y) refs
    split_sections=False,          # write per-section files under out/sections/
    nested_split=False,            # with split_sections, nest files in folders by heading hierarchy
    split_min_level=None,          # None → default 1 (split on EVERY heading); higher = coarser
    min_body_chars=None,           # with split_sections, drop sections shorter than N chars (None → 1: heading-only shells)
    regenerate_toc=True,           # replace Marker's broken pipe-table TOC with a generated bullet list
    decoration_threshold=None,     # phash dedup threshold (None → 5; 0 disables)
    decoration_hamming_distance=None,  # Hamming-distance threshold (None → 12)
    device=None,                   # PDF only: "cpu" / "mps" / "cuda" or None for auto
    page_range=None,               # PDF only: "0-19" / "0-3,5,7-9" / list[int] or None
    html_base_url=None,            # HTML only: base URL so relative <img> refs (../Storage/..) download
    pdf_backend="docling",         # PDF only: "docling" (default) | "marker" | "tophat" | "layout" — see docs/backends.md
    pdf_backend_kwargs=None,       # PDF only: dict forwarded to the backend's pipeline options; recorded + compared on resume
    heading_hierarchy=True,        # Docling PDF only: infer heading levels (bookmarks > numbering > style); False = one flat level
    repair_tables=False,           # Marker PDF only: splice Docling's clean grid over <br>-collapsed AND split multi-line-cell tables — see docs/repair-tables.md
    provenance=None,               # emit provenance frontmatter (doc + sections); preset-controlled (on for rag-default)
    source_type=None,              # provenance tag (e.g. "textbook"); omitted from the block when None
    source_label=None,             # human source title; auto-derived from the cleaned filename when omitted
)

# result.markdown   → str
# result.images     → list[Path]
# result.diagrams   → list[Diagram]
# result.source_format → "pdf"
# result.structure_authoritative → bool
# result.authored_headings → bool
```

`structure_authoritative` is True only when the backend read the heading
structure out of the source's own format — the python-docx DOCX reader
(`w:ilvl` / Heading styles) and HTML ingest (the page's `<h1>`–`<h6>` tags). It is set by the backend that *produced* the
markdown, never by the one that was requested: `convert_structured` falls back
to MarkItDown on any parse failure, and that output's structure is inferred.
Cleanup reads it to stand its heading-repair passes down; those passes exist to
fix inferred structure and delete real sections when run against read structure.
`authored_headings` (HTML ingest) goes further: every heading is the author's,
so no heading-demote or numbered-heading re-leveling pass runs, except the table-row syntax fix.

The result includes the final markdown string (with Mermaid blocks already embedded). With `output_dir` set, `to_markdown()` also writes it to `<output_dir>/<stem>.md` — the same master the CLI reports — so a library consumer gets the finished document on disk without writing it themselves. (An early `stop_after` skips the write; the phase checkpoint is the deliverable there.)

## CLI

| Subcommand | Purpose |
|---|---|
| `pagespeak convert <input>` | Convert a document (ingest + Phase 3) in one command. Given a directory with `<stem>.raw.md`, runs Phase 3 only (skips backend). |
| `pagespeak ingest <input>` | Backend phase only: produces `<stem>.raw.md` + `images/`. Use `--workers N` for chunked-parallel PDF. See [ingest.md](ingest.md). |
| `pagespeak invalidate <out> <stage>` | Bust caches at this stage and downstream. See [caching.md](caching.md). |
| `pagespeak baseline save \| list \| diff <out>` | Snapshot, inspect, and diff prior runs. See [caching.md](caching.md). |
| `pagespeak deliver <out> [-o <dir>] [--in-dir <dir>]` | Strip a converted output dir to delivery-ready files: copy only the master `.md`, `sections/`, and `images/` (dropping stage checkpoints, run records, caches) into a parallel dir. Defaults to `conversions/out/<name>` → `conversions/delivery/<name>`; re-runnable (an existing destination folder, or a symlink to one, is emptied and refilled to match the source; a broken symlink or a file there is refused, and so is a destination that is the source folder, holds it or sits inside it, a source holding a link that leads to the destination, into it or to a folder above it, and a source holding a folder link that leads back into the source). These checks run before verify, so a refusal writes no verdict file. Each of these refusals prints one line and exits 1, with nothing emptied or copied. A destination that does not exist yet is made before the source's links are checked against it, and removed again on a refusal. A destination written with `..` is the folder that path names: `delivery/doc/zz/..` is `delivery/doc`. One that goes through a file or a broken link is refused. A delivery that stops partway (an unreadable file, a full disk) leaves the destination incomplete, since it is emptied first. Refuses, naming each verdict file, while any document fails `pagespeak verify` (it runs verify after the path checks, or reuses an unchanged document's last verdict); `--in-dir` is where verify looks for source PDFs (default: the `in` folder beside the document's `out` folder, else `conversions/in`). |
| `pagespeak verify <paths…> [--no-delivery] [--in-dir <dir>]` | PASS or FAIL for each converted document as a whole, written beside its master as `.pagespeak-verdict.md`: missing picture files and pictures `deliver` would leave behind, pictures with no caption or sharing one, section files that lose or repeat part of the master, a stale delivered copy, and notes on captions that seem to contradict their label; with the source PDF, printed figure and table titles; with a build's source map, every body line of five words or more, line joins, and ink no cut picture holds. A finding read and accepted in `.pagespeak-accepted.json` stops failing. `--in-dir` is where to look for source PDFs (default: the `in` folder beside the document's `out` folder, else `conversions/in`). Read-only apart from the verdict files, $0, no LLM. Exit 1 if any document fails. See [verify.md](verify.md). |
| `pagespeak pictures <paths…> [--in-dir <dir>]` | Settle a document's pictures before paying for captions: how many pictures the text uses and how many already have a cached caption, each picture whose label says nothing about it (and those with none), and verify's `picture_coverage` and `printed_titles` checks against the source PDF. Writes a contact sheet of every picture to `.pagespeak-pictures.html` beside the master. Read-only apart from the sheet, $0, no LLM; never fails. See [verify.md](verify.md#before-paying-for-captions-pagespeak-pictures). |
| `pagespeak audit <paths…> [--summary-only] [--text-coverage [--source <pdf>] [--in-dir <dir>]]` | Scan converted output (dirs or single `.md` files; `--text-coverage` takes document folders only) for known conversion defects — collapsed tables, HTML debris, encoding damage, undecoded entities, shattered emphasis, orphan-shell sections, dangling and unparseable image refs, duplicated junk headings, collapsed or unclosed code blocks, formula glyph codes. `--text-coverage` also checks each document against its source PDF's text layer for body text that never arrived and for tables that lost their label column. Read-only, $0, no LLM. Exit 1 on errors; warnings alone exit 0. See [audit.md](audit.md). |
| `pagespeak vision-audit <paths…> [--summary-only] [--strict]` | Flag likely-confabulated vision captions for human review: compares each figure's generated caption to the author's source alt text and flags a caption keeping none of the alt's subject words (a squirrel captioned as a lemur). Deterministic, $0, no LLM; only figures with a clear source alt are assessable, figures without alt are skipped. Exit 0 by default; `--strict` exits 1 on findings. See [audit.md](audit.md). |
| `pagespeak repair-tables <out> [--source <pdf>] [--dry-run]` | Fix Marker-broken tables (collapsed `<br>` mega-cells and split multi-line cells) by splicing in the clean grid Docling extracts from just the broken-table page — no whole-doc re-ingest, no re-vision. Patches `<stem>.raw.md`; propagate with `convert <dir> --from cleanup --vision-cache-only`. Needs the source PDF: `--source`, or the one found under `conversions/in/` from the run record; when the record confirms none it changes nothing and exits 1. See [repair-tables.md](repair-tables.md). |
| `pagespeak convict add "<query>" --expected <section file> [--collection <name>] [-k 10] [--cause <tag>] [--note "<text>"] [--no-search]` · `convict list [--doc <name>] [--all]` · `convict export-gold <file>` | Record a search that did not return the section holding the answer. `add` runs the query through `qmd query`, prints the results with the expected file's rank, and appends one record to `conversions/convictions.jsonl` (`--no-search` records without running qmd). `list` shows open records. `export-gold` writes the records as a `qmd bench` fixture and never overwrites a file. See [convict.md](convict.md). |
| `pagespeak scalpel promote\|demote\|dehead <out> "<heading text>" [--occurrence N \| --line N \| --all] [--dry-run] [--conviction <id>]` · `promote`/`demote` also take `[--levels N] [--subtree]` · `scalpel replay <out>` | Change one heading by hand in `<stem>.structured.md`: raise it, lower it, or make it a plain line. Each edit is logged in `<out>/.pagespeak-scalpel.jsonl` and prints the rebuild command (`pagespeak convert <out> --from vision --vision-cache-only`); `replay` makes the logged edits again after the checkpoint is written afresh. No LLM call. See [scalpel.md](scalpel.md). |
| `pagespeak --version` | Print the installed version (`pagespeak <version>`) and exit. |

### `pagespeak convert`

```bash
pagespeak convert <input-or-outdir> [--output-dir DIR] [--workers N]
                                    [--no-diagrams] [--vision-model MODEL] [--force-ocr]
                                    [--cleanup LEVEL] [--split-sections] [--nested-split]
```

Two input modes:
- **File path** — runs ingest (backend) + Phase 3 in one command.
- **Output directory** — if the directory contains `<stem>.raw.md`, skips ingest and runs Phase 3 only against the existing raw file. Useful after `pagespeak ingest --workers N`.

Either way, when the target output dir holds a `.pagespeak-run.json` from a previous run, flags you don't pass default to that record's `resolved_flags` (explicit flags win; `--no-inherit` opts out) — see [caching.md](caching.md) § "Re-run flag inheritance".

| Flag | Default | Purpose |
|---|---|---|
| `<input>` | (required) | Path to the source document OR an existing output dir with `<stem>.raw.md` |
| `--output-dir`, `-o` | `./out` | Directory for the markdown file and extracted images (file-input mode only) |
| `--workers`, `-w` | `1` (or `PAGESPEAK_WORKERS`) | Worker count for the ingest phase (file-input mode only). `1` = single-process; `N > 1` = chunked-parallel (PDF only), which re-ingests from its own manifest. It is refused with `--pdf-backend tophat` or `layout`, which read the whole document in one pass. It refuses `--page-range` and `--repair-tables` (Phase 3 re-enters over the concatenated `raw.md`, so neither can be honoured); `--english-only` and the other Phase-3 options are carried. An env-derived worker count clamps to 1 rather than erroring. See [ingest.md](ingest.md). |
| `--allow-partial-ingest` | off | Build the document even though a chunked ingest left failed chunks — the output will be missing those pages. Without it, `convert` refuses such an output dir and exits 2. See [ingest.md](ingest.md#partial-ingest). |
| `--diagrams` / `--no-diagrams` | enabled | Run the vision LLM on each picture the document references (`--vision-all-images`: every file in `images/`) |
| `--vision-backend` | `claude_code` | `claude_code` (local `claude --print`, $0 per call — the default), `anthropic` (API), or `openrouter` (multi-provider via `OPENROUTER_API_KEY`) |
| `--vision-model` | from `config/model_router.yaml` (`agents.vision.backends.<backend>.model`) | Override the model. For `claude_code`, always fires as `--model` to `claude --print` (never falls through to the user's session model). The legacy `$PAGESPEAK_VISION_MODEL` env var is no longer consulted — edit the YAML for non-CLI overrides. |
| `--vision-concurrency` | `6` (`$PAGESPEAK_VISION_CONCURRENCY`) | Per-image worker pool size. Lower for `claude_code` on small boxes; higher when network-bound. |
| `--vision-all-images` | off | Caption every file in `images/`, including pictures cleanup removed from the text. By default vision captions only the pictures the document references. Use it to fill `.vision-cache/` so a later cleanup re-run that keeps more pictures (a tighter `--decoration-hamming-distance`) runs `--vision-cache-only` at no cost. Never inherited. |
| `--vision-cache-only` | off | Vision uses only the existing `.vision-cache/`; zero LLM calls. Uncached images are skipped and keep their source text, with a `vision_cache_only_skipped` warning naming them. No vision backend is started, so it needs no `claude` command and no API key. Incompatible with `--no-diagrams`. Guarantees $0/zero-quota on re-ingest of a doc whose images are unchanged. |
| `--preserve-alt` | off | Faithful mode: keep each figure's existing alt text **verbatim** and only append a Mermaid block (for diagrams). The caption is still computed and cached but not injected, so the same run can be re-emitted enriched with no re-vision. Use to add structure without modifying a source's alt text (e.g. contributing back to a publisher). Composes with `--diagrams`; a no-op under `--no-diagrams`. See [diagrams.md](diagrams.md#faithful-mode---preserve-alt). |
| `--force-ocr` / `--no-force-ocr` | off | PDF only — force surya OCR even on text-bearing PDFs |
| `--device` | (auto) | PDF only — `cpu` / `mps` / `cuda`. Set to `cpu` to dodge the surya/MPS crash on Apple Silicon (see below). |
| `--page-range` | all pages | PDF only — convert only these 0-based pages, e.g. `"0-19"` or `"0-3,5,7-9"`. Useful for iterating on big PDFs. |
| `--html-base-url` | None | HTML only — base URL of the source page so relative `<img src="../Storage/…">` refs (typical of saved web-help exports) resolve and download. Pass the page's own URL. None = leave relative refs as-is. |
| `--cleanup` | `basic` | Cleanup level: `off` / `basic` / `aggressive`. See [docs/cleanup.md](cleanup.md). |
| `--decoration-threshold` | `5` | Look-alike pictures that occur at least this many times are page furniture: a near-identical copy is removed, leaving its text in italics where it stands in a sentence; another with a description loses the picture but keeps the description as a caption, unless it is at least 200×200 and used at most twice under its own description, when it stays; one with no description is left alone. `0` turns it off. Recorded in the run record and inherited. See [pipeline-decorations.md](pipeline-decorations.md). |
| `--decoration-hamming-distance` | `12` | How alike pictures must be, in perceptual-hash bits, to count as one piece of furniture. `2` = only near-identical copies: use it on screenshot-heavy help sites whose screens share one frame. Recorded in the run record and inherited. |
| `--cross-refs` | `keep` | How to handle `[label](#page-X-Y)` refs: `keep` (preserve), `strip` (rewrite to plain text), or `remap` (rewrite to point at the next heading's slug). Pair with `--cleanup aggressive` for orphan-free output. |
| `--split-sections` / `--no-split-sections` | off | Also write per-section files under `<output_dir>/sections/` plus an `INDEX.md` |
| `--nested-split` / `--no-nested-split` | off | With `--split-sections`, nest section files in folders that mirror the heading hierarchy. Numbered sections use number prefixes (`1/1-4/1-4-1-title.md`); semantic sections use their heading titles (`quick-start/foot-switches-1.md`). A document whose headings are all the author's (HTML, the `layout` backend) nests by heading level instead and keeps a leading number in the title. Every path component is slugified — see [docs/pipeline-split.md](pipeline-split.md). |
| `--split-min-level` | `1` | With `--split-sections`, split on semantic headings at this depth or deeper. Default `1` splits on **every** heading (numbered + un-numbered) for small RAG sections; pass a higher depth (e.g. `--split-min-level 2`) for coarser sections |
| `--split-max-level` | none | With `--split-sections`, cap section depth — headings deeper than this stay **inline** as content of their enclosing section. `--split-max-level 2` gives one file per H2 with subsections inline (textbook section-level chunks: one file per `## N.M` section and per unnumbered back-matter H2, `### `+ deeper inline). Pairs with `--split-min-level` for an exact band. Default: no cap. |
| `--split-target-kb` | none | With `--split-sections`, pack sections to a **size target** instead of splitting on every heading: a branch of the heading tree that fits N KB becomes one file (subsections inlined), an oversized branch splits one level deeper (same rule per child), and an oversized section with no sub-headings is partitioned at paragraph/block boundaries into `Title (part i of k)` files that share its identity (`part_index`/`part_count` frontmatter, parts parented to part 1; fenced code + tables are never cut). Off unless passed, and **never inherited** from a run record: a re-run splits on headings unless you pass it again. Mutually exclusive with `--split-max-level`. |
| `--min-body-chars` | `1` | With `--split-sections`, drop sections whose body has fewer than N characters. The default drops only heading-only shells left by an extractor (page-anchor lines and `---` rules don't count as text); a section with any text is kept. Pass `0` to keep **every** section, empty ones included — the right choice for a document you intend to edit forward, where an empty heading is a placeholder the author wrote and a dropped one is silently lost work. |
| `--english-only` / `--no-english-only` | off | With `--split-sections`, drop a multilingual manual's translated branches (a multilingual manual: EN/DE/ZH/IT/FR/ES/RU, or a 24-language warranty block), keeping the English. Judged by **subtree** — a branch's aggregated text, recursing into kept English branches — so a translation fragmented into terse sections, or nested under an English chapter, is still caught. Dropped only on a strong signal: >30% non-Latin script, OR sparse English **and** a real density of distinctively-foreign function words (the latter keeps stopword-poor English specs tables that sparse-English alone would wrongly flag). Removes the major Latin languages + all non-Latin; a 24-EU-language boilerplate block is the known gap. Off by default. |
| `--pdf-backend` | `docling` | `docling` (default; requires `pagespeak[pdf]`), `marker` (requires `pagespeak[pdf-marker]`; for code, formulas, scans, or a document Docling loses text on), `tophat` (Top Hat quiz-export PDFs → per-question markdown, requires `pagespeak[tophat]`), or `layout` (a book read from its text layer through its profile, `<source>.layout.yaml` or `{"profile": …}` in `--pdf-backend-kwargs`; requires `pagespeak[layout]`; cleanup and decorations default off). A folder converted before keeps the reader its run record names unless the flag is typed; a missing reader is an error naming the install, never a switch to the other one. See [docs/backends.md](backends.md) / [docs/tophat-quizzes.md](tophat-quizzes.md) / [docs/layout-backend.md](layout-backend.md). |
| `--heading-hierarchy` / `--no-heading-hierarchy` | on | Docling PDF only; the other readers ignore it. Infer real heading levels from PDF bookmarks → section numbering → font style. `--no-heading-hierarchy` gives Docling's flat single level. Helps documents with an outline or `Section N.`/`N.M` numbering; a document with neither gets levels from font style alone. Requires `docling>=2.109`. See [docs/backends.md](backends.md). |
| `--pdf-backend-kwargs` | none | PDF backend pipeline options as a JSON object, passed to the backend as-is (e.g. `'{"IgnoreTextProcessor_max_streak": 100000}'` for Marker). Recorded in `.pagespeak-run.json` and inherited by a later `convert` into the same output dir; resuming from a `raw.md` read with other kwargs stops with an error. See [docs/backends.md](backends.md). |
| `--repair-tables` / `--no-repair-tables` | off | Marker PDF only. After ingest, splice Docling's clean grid over Marker-broken tables — both `<br>`-collapsed mega-cells (a multi-column table jammed into one cell) and split multi-line-cell tables (one row per wrapped line). Requires Docling (`pagespeak[pdf]`) beside Marker; off by default (no Docling cost unless asked). Same fix as the standalone `pagespeak repair-tables` command, run inline. See [docs/repair-tables.md](repair-tables.md). |
| `--docx-backend` | `markitdown` | `markitdown` (default) or `python-docx` (structure-faithful, requires `pagespeak[docx-structured]`). Ignored for non-`.docx`. |
| `--docx-outline-heading-depth` | `0` | python-docx only. The outline→heading switch. `0` (default) = the ENTIRE Word outline is retained as a nested list (only the document title is `#`). `N>0` overrides the top N outline levels into headings (`1` = `ilvl0` → `#` section spine; higher promotes more). |
| `--answer-key` / `--no-answer-key` | on | Canvas QTI quiz exports only. Mark each correct answer — a `✓` on the option and a `**Correct answer:**` line. `--no-answer-key` renders a blank quiz. See [docs/canvas-quizzes.md](canvas-quizzes.md#output-shape). |
| `--preset` | none | Curated config bundle: `rag-default` / `flat` / `textbook` / `archival` / `qti`. Per-flag CLI args win over preset values. See [docs/presets.md](presets.md). |
| `--normalize-headings` / `--no-normalize-headings` | off | Fix flattened chapter+subsection levels (textbook-style PDFs). See [docs/normalize-headings.md](normalize-headings.md). |
| `--normalize-headings-mode` | `heuristic` | `heuristic` (default — fast, free, deterministic), `llm` (headers-only LLM), `llm_full` (LLM with body anchors — for badly-flattened textbooks), `llm_dehead` (same payload; drops junk headings but never changes a level — for a doc whose hierarchy is already correct), or `auto` (pick `heuristic`/`llm_full` per-document from a $0 heading-shape signal; see [normalize-headings.md](normalize-headings.md#auto-mode)). |
| `--normalize-headings-model` | from `config/model_router.yaml` (`agents.heading_normalize{,_full,_dehead}.backends.<backend>.model`) | LLM-mode only. The legacy `$PAGESPEAK_NORMALIZE_HEADINGS_MODEL` env var is no longer consulted — edit the YAML for non-CLI overrides. |
| `--normalize-headings-backend` | `claude_code` (or the `PAGESPEAK_HEADING_NORMALIZE_*_BACKEND` env vars) | LLM-mode only. Backend for the heading-normalize calls: `claude_code`, `anthropic` or `openrouter`. Sets `PAGESPEAK_HEADING_NORMALIZE_BACKEND`, `_FULL_BACKEND` and `_DEHEAD_BACKEND` for the run, so it applies to every normalize mode. Never inherited from a run record. |
| `--strip-frontmatter` / `--no-strip-frontmatter` | preset-controlled | DOCX template-frontmatter strip (TOC anchors, revision-history table, `<Project Name>` placeholders). |
| `--provenance` / `--no-provenance` | preset-controlled (on for `rag-default`) | Emit **rich** output provenance frontmatter on the whole-doc markdown **and every section file**: source tags (`source_type` / `source_label` / `source_file`) + `doc_title` + per-section locators `section_title`, `section_path` (the ancestor-heading breadcrumb), `section_number`, `heading_level` — so a multi-source RAG DB can tag and locate each chunk. With no `--source-label`, the label is auto-derived from the cleaned filename stem; `source_type` is omitted from the block unless `--source-type` is given. Off → output is byte-for-byte frontmatter-free. Setting `--source-type`/`--source-label` also turns it on. Re-tag an existing conversion cheaply with `--from split --preset rag-default`. Distinct from `--strip-frontmatter` (which strips *input* frontmatter). On by default for a first conversion of a file staged beside a pagespring `manifest.json` ([caching.md](caching.md) § "First-conversion defaults from a pagespring manifest"). |
| `--source-type` | none | Provenance tag (e.g. `textbook` / `lab_manual` / `lecture_notes` / `manual`). Omitted from the block when unset (never auto-classified). Also turns frontmatter on (see `--provenance`). |
| `--source-label` | auto-derived | Human source title for the frontmatter, e.g. `"Quick Start Guide"`. When omitted (and frontmatter is on), auto-derived from the cleaned filename stem (`_`/`-` separators → spaces). Pass it to override a cryptic stem. Also turns frontmatter on. A first conversion of a file staged beside a pagespring `manifest.json` defaults it to the manifest's `title`. |
| `--inherit` / `--no-inherit` | on | When the output dir holds a `.pagespeak-run.json`, flags you don't pass default to that record's `resolved_flags` (explicit flags and an explicit `--preset` win; LLM/engine flags and `--split-target-kb` never inherit). `--no-inherit` ignores the record — bare defaults, the pre-0.6 behavior — and a pagespring `manifest.json` beside the input. See [docs/caching.md](caching.md) § "Re-run flag inheritance". |
| `--rerun-from <stage>` | none | Bust caches at this stage and downstream, then run. Deleted downstream outputs (`sections/`, `INDEX.md`) are rebuilt with the record-inherited flags (see `--inherit`). `ingest` needs the source document as the input; on an output folder it is refused before anything is deleted. See [docs/caching.md](caching.md). |
| `--from <phase>` | none | Begin at this phase using the existing upstream checkpoint as input (does **not** bust caches — that's `--rerun-from`). Phases: `ingest \| cleanup \| normalize \| repair \| structure \| vision \| split`. Errors if the input checkpoint is absent. |
| `--stop-after <phase>` | none | Halt after this phase — its checkpoint is written, nothing downstream runs. Same phase names as `--from`. Run one phase at a time to validate the pipeline methodically. `--from X --stop-after X` runs exactly phase X. `--from split` splits the post-vision `visioned.md` checkpoint. |

Conversion writes `<output_dir>/<stem>.md` (from the library layer, so `to_markdown()` consumers get it too) plus `<output_dir>/images/`. With `--split-sections`, also `<output_dir>/sections/`.

Side files for re-test ergonomics: the stage checkpoints (`<stem>.raw.md`, `.cleaned.md`, `.normalized.md`, `.repaired.md`, `.structured.md`, `.visioned.md`), `.vision-cache/<key>.json` (per-image vision cache), `.heading-normalize-cache/<hash>.json` (LLM-mode normalize cache), `.pagespeak-run.json` (resolved config + counts). See [docs/caching.md](caching.md).

## Project script wrappers

`bin/<command>` so commands are stable across venv recreations and so `.env` auto-loads:

```bash
bin/setup                            # venv + editable install (+ scaffolds .env from .env.example)
bin/setup --pdf                      # also pull in Docling, the default PDF reader
bin/setup --marker                   # also pull in marker-pdf (~2GB)
bin/run convert manual.pdf -o ./out     # convert a document (ingest + Phase 3)
bin/run ingest thick.pdf -o ./out -w 4  # backend phase only, 4 parallel workers
bin/run convert ./out --normalize-headings  # Phase 3 on existing raw.md
bin/run pytest [args]                # venv pytest
bin/run python [args]                # venv python (one-off scripts)
bin/run pip [args]                   # venv pip
bin/run ruff [args]                  # venv ruff
bin/run mypy [args]                  # venv mypy
bin/test                             # ergonomic shortcut for `bin/run pytest`
bin/lint                             # ergonomic shortcut for ruff + mypy via `bin/run`
```

`bin/run` auto-sources the project's `.env` if present. Anything already in the environment **wins** over `.env`: an inline `PAGESPEAK_VISION_BACKEND=openrouter bin/run convert ...` and parent-shell exports both take precedence — `.env` only fills vars that are otherwise unset.

## Environment variables

| Var | Default | Notes |
|---|---|---|
| `ANTHROPIC_API_KEY` | (required for `vision_backend="anthropic"`) | Anthropic API auth |
| `OPENROUTER_API_KEY` | (required for `vision_backend="openrouter"`) | OpenRouter API auth |
| `OPENROUTER_DATA_COLLECTION` | (unset) | `deny` keeps OpenRouter calls away from providers that may keep the data sent; `allow` names OpenRouter's default. Any other value stops a `convert` set to caption with OpenRouter, before a call; on the heading pass it logs a warning and the headings keep their levels. Read by pw-core. |
| `OPENROUTER_CONNECT_TIMEOUT_S` | `10` | Whole seconds allowed to connect to OpenRouter, within the request timeout; `0` or less sets no separate bound. Read by pw-core. |
| `PAGESPEAK_VISION_BACKEND` | `claude_code` | Per-task backend for vision (`claude_code` / `anthropic` / `openrouter`). |
| `PAGESPEAK_HEADING_NORMALIZE_BACKEND` | `claude_code` | Per-task backend for heading-normalize `llm` mode. |
| `PAGESPEAK_HEADING_NORMALIZE_FULL_BACKEND` | `claude_code` | Per-task backend for heading-normalize `llm_full` mode. |
| `PAGESPEAK_HEADING_NORMALIZE_DEHEAD_BACKEND` | `claude_code` | Per-task backend for heading-normalize `llm_dehead` mode. |
| `PAGESPEAK_VISION_CONCURRENCY` | `6` | Per-image worker pool size for the vision pass. |
| `PAGESPEAK_WORKERS` | `1` | Default `--workers` for `pagespeak ingest` / `pagespeak convert`. An explicit `--workers` always wins over it and is never clamped. An env-derived value > 1 is clamped to 1 unless the run is one the chunked-parallel path can serve faithfully: PDF **file** input (not a directory, not QTI), not `--pdf-backend tophat` or `layout`, and none of `--from` / `--stop-after` / `--rerun-from` / `--page-range` / `--english-only` / `--repair-tables` — that path re-ingests from its own `manifest.json` instead of resuming from `<stem>.raw.md`, and does not carry those options. A clamp logs `cli_workers_env_clamped` at INFO. The clamp means an ambient value never silently drops a typed option, but it does still change the **shape** of a fresh PDF ingest: image basenames gain a page-range prefix (`0-49-…`) and the output dir keeps `manifest.json` + `chunks/`, so a document re-converted with it set will not match a copy delivered without it. Prefer the flag per run. |
| `PAGESPEAK_LOG_LEVEL` | `INFO` | CLI logger verbosity. `DEBUG` reveals per-image vision progress, cache stats, normalize details. Library consumers configure their own logging. |
| `LOG_TRACEBACK_LOCALS` | (unset) | `1` adds each frame's local variables to console tracebacks. They can hold secrets such as an API key. Read by pw-foundation's logging. |
| `PAGESPEAK_CLAUDE_CODE_TIMEOUT_S` | `1800` | Subprocess timeout (seconds) for `claude --print` invocations during heading-normalize. Bump if a very large `llm_full` payload (≥~400K tokens) hits the default. |
| `PAGESPEAK_DEHEAD_GUARD_MIN_BODY_WORDS` | `10` | De-headify guard: a heading followed by at least this many words of its own body is treated as a section boundary and is never de-headified. Raise to let the LLM drop more aggressively. |
| `PAGESPEAK_DEHEAD_GUARD_MAX_RECURRENCE` | `25` | De-headify guard: a heading whose exact text recurs more than this many times in one document counts as running page furniture and is exempt from the body guard, so it can still be dropped. |
| `PAGESPEAK_NORMALIZE_MIN_COVERAGE_PCT` | `90` | The `llm` and `llm_full` modes ask for one line per heading. A response that levels fewer than this percentage of them is **not applied** — every heading keeps its extracted level — and a `heading_normalize_low_coverage` warning names the shortfall. Applying it would re-level part of the tree and leave the rest as extracted. Most often a very large document whose response was cut off. The refused response stays cached — later runs replay it (`source=cache` in the warning); `--rerun-from normalize` asks again. Not applied to `llm_dehead`, where an absent verdict means keep. |
| `PAGESPEAK_NORMALIZE_CHUNK_HEADINGS` | `1500` | The LLM normalize modes ask a longer heading list in chunks of at most this many headings and stitch the answers: past ~2,000 headings the model answers a few hundred and stops. Each chunk after the first repeats the previous chunk's last headings (up to 50) to put its levels on the same scale; in `llm` / `llm_full` one chunk answering too few headings refuses the whole document, and in every mode a failed call for any chunk does. Each chunk is cached on its own, so changing this re-asks. See [normalize-headings.md](normalize-headings.md). |
| `PAGESPEAK_VISION_CLAUDE_CODE_TIMEOUT_S` | `120` | Subprocess timeout (seconds) for `claude --print` per vision image. Bump for large diagrams or slow networks. |
| `PAGESPEAK_CHUNK_PAGES` | `50` | Pages per chunk in `--workers > 1` parallel ingest. Smaller = finer-grained resume; larger = fewer model-loads but more per-worker RAM. |
| `PAGESPEAK_DOWNLOAD_REMOTE_IMAGES` | `1` | HTML ingest: download remote `<img>` URLs into `images/<name>` + retarget refs so the vision pass can process them. `0` = leave as external URLs. Already-downloaded files are reused. |
| `PAGESPEAK_COPY_LOCAL_IMAGES` | `1` | HTML/markdown ingest: copy local sibling-image refs (a saved-webpage bundle's `images/` dir next to the source) into `<out>/images/` so the vision pass can see them. Refs outside the source's dir or pointing at missing files are left untouched. `0` = leave refs pointing at the source tree. |
| `PAGESPEAK_REMOTE_IMAGE_TIMEOUT_S` | `30` | Per-request HTTP timeout (s) when downloading a remote HTML image. Bump on slow networks / large figures. |
| `PAGESPEAK_REMOTE_IMAGE_MAX_BYTES` | `26214400` | Max bytes for one downloaded remote image (25 MiB). A larger image is skipped (ref kept remote, nothing written). Raise for legitimately large figures. |
| `PAGESPEAK_DEFAULT_DEVICE` | (unset → backend autodetects) | Default torch device for PDF backends (`cpu` / `mps` / `cuda`). Applies to Docling and Marker. Set to `cpu` on Apple Silicon when reading with Marker, to avoid the surya/MPS crash. Explicit `--device` still wins. |
| `PAGESPEAK_DECORATION_KEEP_MIN_PX` | `200` | Decorations: a look-alike picture at least this many pixels wide and tall, used at most `PAGESPEAK_DECORATION_KEEP_MAX_USES` times, stays in the text. `0` (or less) means any size. |
| `PAGESPEAK_DECORATION_KEEP_MAX_USES` | `2` | Decorations: how many times the document may use a large look-alike picture (counting every near-identical copy) and still keep it. `0` turns the rule off. |
| `PAGESPEAK_ICON_MAX_PX` | `200` | Vision: a picture at most this many pixels wide and tall that stands in a sentence reads the source's own name for it, then the saved caption ([diagrams.md](diagrams.md#the-sources-own-name-for-a-small-picture)). `0` (or less) writes the saved caption everywhere. |
| `PAGESPEAK_FLAT_H1_THRESHOLD` | `5` | `structure` phase: minimum number of consecutive H1s (no H2 between) before the flat-source-demote pass fires. Conservative; tune lower to catch shorter clusters. |
| `PAGESPEAK_ORPHAN_H1_RATIO_THRESHOLD` | `70` | `structure` phase: percent of H1s (excluding the title) that must be "orphan" (no H2 child) for the orphan-H1 rebalance to fire. Catches machine-flattened HTML-export PDFs while sparing authored-flat docs. |
| `PAGESPEAK_TRUSTED_OUTLINE_MIN_DEPTH` | `2` | Minimum PDF bookmark-outline depth before the outline is treated as an authoritative heading hierarchy (standing the structure phase's level-rewriting passes down). A depth-1 outline is a bare chapter list, so 2 is the floor. |
| `PAGESPEAK_OUTLINE_TRUST_MAX_SKIP_RATE` | `0.10` | Share of headings that may skip a tier before an outline-derived hierarchy is judged incoherent and re-levelled anyway. Raise to trust outlines more, lower to rebuild more. |
| `DATABASE_URL` | `sqlite:///~/.pagespeak/llm_tracking.db` | pw-core `llm_runs` tracking DB. Point at postgres / mysql to share with other pw-core consumers. A postgres URL needs the driver: `bin/setup --postgres` (or `--all`). |
| `PAGESPEAK_DB_DEFAULT_DIR` | `~/.pagespeak` | Parent directory for the default sqlite tracking DB. Ignored when `DATABASE_URL` is set explicitly. |
| `PAGESPEAK_CONVERSIONS_DIR` | `<cwd>/conversions` | Web console: root directory holding `in/` (sources) and `out/` (per-doc output dirs). `pagespeak convict` keeps its log (`convictions.jsonl`) in the same folder. |
| `PAGESPEAK_WEB_HOST` | `127.0.0.1` | Web console bind host. |
| `PAGESPEAK_WEB_PORT` | `8810` | Web console bind port. |
| `PAGESPEAK_WEB_CONCURRENCY` | `1` | Web console concurrent conversion jobs. Default 1 avoids parallel vision quota stampedes. |
| `PAGESPEAK_WEB_ALLOWED_HOSTS` | (empty) | Web console: comma-separated host names accepted in the `Host` header besides loopback and the bind host (case-insensitive); others get a 403. |
| `PAGESPEAK_WEB_MAX_UPLOAD_BYTES` | `536870912` | Web console: largest accepted request body (512 MiB); larger uploads get a 413, counted as the body arrives when it has no `Content-Length`. |
| `PAGESPEAK_MAX_ARCHIVE_BYTES` | `1073741824` | Cap on the bytes one zip-based input (DOCX/PPTX/XLSX/EPUB media, a Canvas `.imscc` export) may decompress to, counted as they inflate (1 GiB). Past it the conversion stops with an error. |
| `PAGESPEAK_AUDIT_MIN_TEXT_COVERAGE_PCT` | `90` | `pagespeak audit --text-coverage` flags a document when fewer than this percentage of its source PDF's distinct text-layer words reached `raw.md`. |
| `PAGESPEAK_VERIFY_MIN_DROPPED_INK` | `150` | `pagespeak verify` (`picture_coverage`): dark pixels, at a pixel per point, that ink away from every cut picture needs before it is reported as dropped art. Ink touching a picture's edge is reported from 15 dark pixels; a long thin mark (a writing line, a table's heavy rule) is never dropped art. |

Per-task **model + sampling kwargs** (model, max_tokens, temperature, etc.) live in `config/model_router.yaml` — not in env. The file is read by pw-core's model router (`pw_core.llm.router`); a copy ships **inside the package** as the default, so a `pip install`ed pagespeak has the tuned models out of the box. It is resolved (highest first) from the `MODEL_ROUTER_CONFIG` env var, then a `config/model_router.yaml` in the working directory, then the bundled default; an explicitly-set `MODEL_ROUTER_CONFIG` pointing at a missing or malformed file is a hard `ConfigurationError` (fail-fast, no silent model fallback). Edits hot-reload within `MODEL_ROUTER_RELOAD_SECONDS` (default 60) without a restart. The legacy `PAGESPEAK_VISION_MODEL` / `PAGESPEAK_NORMALIZE_HEADINGS_MODEL` env vars are no longer read, and a `PAGESPEAK_<TASK>_BACKEND` value that isn't one of the declared backends now falls back to the default (`claude_code`) instead of raising. Edit the YAML (or point `MODEL_ROUTER_CONFIG` at your own file) to change which model runs per task per backend; per-call CLI flags (`--vision-model`, `--normalize-headings-model`) still win as the highest-precedence override.

`.env.example` lives in the repo root. `bin/setup` copies it to `.env` on first run (gitignored); `bin/run` auto-sources it.

## Common patterns

### Skip diagrams (no API key needed)

```python
to_markdown("scan.pdf", output_dir="./out", diagrams=False)
```

### Override the vision model for higher accuracy

```python
to_markdown(
    "architecture-diagrams.pdf", output_dir="./out",
    vision_backend="anthropic",
    vision_model="claude-sonnet-5-6",   # ~20× the default's cost, better on dense diagrams
)
```

### Tune vision-pass parallelism

The pass parallelizes per image via `ThreadPoolExecutor`. Sensible ceilings:

- `claude_code`: **4–8**. Each `claude --print` is its own Python + model load — too many concurrent subprocesses thrash a laptop's RAM.
- `anthropic`: **16–32**. Network-bound, rate-limited by tier.
- `openrouter`: **8–16**.

```bash
bin/run convert textbook.pdf -o ./out --vision-concurrency 16
```

### Iterate cost-free with Claude Code as the vision backend

```bash
pagespeak convert manual.pdf -o ./out --vision-backend claude_code
```

Caveats: several seconds per image (vs ~500ms direct Anthropic). A model is always passed to `claude --print` as `--model`: Sonnet, unless `--vision-model` or your router file names another; never your interactive session's model. The `claude` binary must be on PATH.

### Route through OpenRouter for unified billing

```bash
OPENROUTER_API_KEY=sk-or-v1-... pagespeak convert manual.pdf -o ./out \
  --vision-backend openrouter \
  --vision-model anthropic/claude-haiku-5.5
```

Or:

```python
result = to_markdown(
    "manual.pdf",
    output_dir="./out",
    vision_backend="openrouter",
    vision_model="google/gemini-3.8-flash",   # OpenRouter model-id format
)
```

Trade-offs vs direct Anthropic: ~5–10% credit markup, extra ~100 ms hop, no Anthropic prompt-caching exposure. Useful when consumer projects already standardize on OpenRouter for cross-provider billing — pagespeak's vision calls then ride the same auth + invoicing lane.

### Fix flattened heading hierarchy on a textbook PDF

When Marker emits chapter headings and their subsections at the same depth, the splitter loses the chapter ancestor. Opt into renormalization:

```bash
bin/run convert textbook.pdf -o ./out --normalize-headings
```

Default is heuristic mode (`Chapter N` → L1, `N.M` → L2, …), which leaves the author's own heading levels alone (HTML, the `layout` backend). For unusual front-matter or non-numbered chapters, use `--normalize-headings-mode llm`. Full doc: [docs/normalize-headings.md](normalize-headings.md).

### Iterate on a big PDF without paying full conversion each time

```bash
pagespeak convert thick-textbook.pdf -o ./out --page-range "0-19" --device cpu
```

`page_range` accepts `"0-19"`, `"0-3,5,7-9"`, or a list of ints (Docling collapses to (min, max) and logs a WARNING).

### Split a manual into per-section files

```python
result = to_markdown(
    "user-manual.pdf",
    output_dir="./out",
    cleanup="aggressive",
    cross_refs="remap",        # rewrite [label](#page-X-Y) to [label](#heading-slug)
    split_sections=True,
    nested_split=True,
    split_min_level=2,         # coarser than the default 1: split on ## but bundle deeper headings
)
# ./out/sections/INDEX.md + nested per-section files
```

For RAG-shaped output, prefer `--preset rag-default` — it bundles sensible defaults for cleanup + split + normalize. See [docs/presets.md](presets.md).

### Convert a Canvas quiz export

```bash
# Point at the unzipped export directory or the .imscc archive.
pagespeak convert bio-101-quiz-export/ -o ./out --preset qti
```

This writes one full-pipeline document per exam under `./out/<Exam>/` — each with its own stage checkpoints, master doc, `images/`, and a `sections/` per-question split (rich provenance frontmatter), so each exam ingests into a RAG DB like any other document. Pass `--no-answer-key` for blank quizzes. Vision is off by default for QTI (figures copied + linked with alt text); pass `--diagrams` to opt in. See [docs/canvas-quizzes.md](canvas-quizzes.md).

### Tag a source for a multi-source RAG DB

```bash
# rag-default turns provenance on; the label auto-derives from the filename.
pagespeak convert textbook.pdf -o ./out --preset rag-default \
    --source-type textbook

# Override the auto-derived label for a cryptic filename:
pagespeak convert "quick-start-guide.pdf" -o ./out \
    --preset rag-default --source-type textbook \
    --source-label "Quick Start Guide"
```

Stamps a YAML frontmatter block (`source_type` / `source_label` / `source_file` + `doc_title` + per-section locators) on the whole-doc markdown **and every section file**, so a downstream RAG DB combining several books, labs, and lectures can tag and locate each retrieved chunk by origin. The label auto-derives from the cleaned filename when `--source-label` is omitted; `source_type` is omitted from the block unless supplied (it's never guessed). `INDEX.md` is left untagged (it's navigation, not a chunk). Provenance is on under `--preset rag-default` (or the bare `--provenance` flag); without either, the **master doc** is byte-for-byte unchanged. Re-tag an already-converted doc at zero LLM cost with `--from split --preset rag-default` (re-uses the `visioned.md` checkpoint).

Independently of the provenance flags, **every section file always carries structural identity frontmatter**: `doc_id` (the conversion/out-dir name), `source_id` + `source_sha256` (a stable slug of the source filename and the SHA-256 of its exact bytes — which source work, which version; omitted when unrecoverable rather than guessed), `section_id` (the section's relative path — a stable join key), `parent_id` (nearest written ancestor's `section_id`), `section_title` / `section_path` / `section_number` / `heading_level`, `depth`, and `order` (1-based document order). Provenance source fields merge into the same block when enabled. This is what lets a consumer scope a query to one document (`doc_id`) or one source work across re-conversions (`source_id`), and walk parent/sibling sections without another retrieval round-trip. See [docs/pipeline-split.md](pipeline-split.md).

### Re-test a downstream stage without re-running upstream

```bash
pagespeak convert manual.pdf -o ./out --rerun-from cleanup
```

Busts the cleanup snapshot and everything downstream (normalize, vision, split), then re-runs from there. The `ingest` cache (`<stem>.raw.md`) is preserved. See [docs/caching.md](caching.md).

## Sandboxes and process pools

Some sandboxes block `os.sysconf("SC_SEM_NSEMS_MAX")`, which prevents `ProcessPoolExecutor` from starting. Marker uses one during PDF conversion; `pagespeak ingest --workers N` uses one for parallel chunk workers. If you hit `PermissionError` with text pointing at `docs/operations.md`, see [operations.md](operations.md).

## Marker / surya on Apple Silicon

Marker's surya layout model crashes on MPS (`AcceleratorError: index … is out of bounds`) on the majority of real PDFs. Workarounds:

```bash
# Force CPU for the run (slower but reliable)
pagespeak convert manual.pdf -o ./out --device cpu

# Or try MPS with CPU fallback for unsupported ops
PYTORCH_ENABLE_MPS_FALLBACK=1 pagespeak convert manual.pdf -o ./out
```

This is an upstream Marker/surya bug.

> **`--device` is sticky:** Marker caches its model artifacts globally per process on the first call. Subsequent calls with a different `device` are silently ignored (a WARNING is logged). To switch devices, restart the process.

## Web console

The web console is a localhost FastAPI app that puts every pagespeak operation behind a browser UI. It requires the `pagespeak[web]` extra.

### Install and launch

```bash
bin/setup --web           # install FastAPI + uvicorn + jinja2 into the project venv
bin/start                 # start the console in the background at http://127.0.0.1:8810
bin/stop                  # stop it   (bin/restart = stop + start)
```

`bin/start` runs detached (`nohup`) — it returns your prompt and writes its PID + log to `logs/.pagespeak-web.{pid,log}`; there is no foreground process.

Or run it in the foreground (e.g. for one-off debugging):

```bash
pip install -e ".[web]"
uvicorn pagespeak.web:create_app --factory --host 127.0.0.1 --port 8810
```

Environment variables controlling the console: `PAGESPEAK_WEB_HOST` (default `127.0.0.1`), `PAGESPEAK_WEB_PORT` (default `8810`), `PAGESPEAK_WEB_CONCURRENCY` (default `1`), `PAGESPEAK_CONVERSIONS_DIR` (default `<cwd>/conversions`), `PAGESPEAK_WEB_ALLOWED_HOSTS` (default empty), `PAGESPEAK_WEB_MAX_UPLOAD_BYTES` (default 512 MiB).

### The `conversions/` store

The console adopts the existing `conversions/` convention:

- `conversions/in/<name>.<ext>` — source documents.
- `conversions/out/<dir>/` — per-document output (phase checkpoints, `images/`, `.vision-cache/`, `.pagespeak-run.json`).

**Dropping a file into `conversions/in/` via Finder is identical to uploading via the web form** — both surface the same Conversion in the queue. Web upload writes the file into `conversions/in/`; nothing else differs. The console scans both directories on every page load to build the Conversion list.

### Home / queue

The home page lists all Conversions (not-yet-converted / running / done / failed) and shows a live HTMX-polled queue of active and recent jobs with current phase, progress, elapsed time, and cancel/retry controls.

### Conversion detail cockpit

The detail page for each conversion shows:

- **Phase strip** — `ingest ✓ · cleanup ✓ · normalize – · repair ✓ · structure ✓ · vision ✓ · split –`, derived from which phase checkpoints exist on disk. Each phase offers run / re-run from here / view this checkpoint.
- **Checkpoint viewer** — rendered markdown for any checkpoint (`raw`, `cleaned`, `normalized`, `repaired`, `structured`, `visioned`, final).
- **Image gallery** — thumbnails from `images/` with vision captions, Mermaid previews, and diagram type.
- **Run record** — `resolved_flags` from `.pagespeak-run.json`, pre-filled into the options form for re-runs (rerun-safety: a re-run carries the same `split_sections` / `nested_split` / `preset` flags as the original).
- **LLM summary** — calls, cost, and cache hits/misses for this Conversion's jobs, with links into the `/admin/llm` dashboards.

### Cost gate

Before any job that includes vision with `--diagrams` (and not `--vision-cache-only`), the console computes the cache-miss count — images in `images/` minus those with a caption in `.vision-cache/` — and shows it explicitly:

> *"40 images · 31 cached · up to 9 live calls on claude_code → up to 9 Max-quota calls ($0)."*

An explicit confirm is required before the job starts. The count is an upper bound: vision captions only the pictures the text references.

- **Vision backend defaults to `claude_code` ($0)**. Selecting a paid backend (anthropic / openrouter) shows a grounded $ estimate (~3–5K tokens/image) with a louder warning. There is no silent switch to a paid backend.
- The **cache-only toggle** (`--vision-cache-only`) makes cost provably zero: uncached images are skipped and keep their source text.
- If the cache state cannot be determined, the UI says so rather than quoting "cheap".

### LLM observability

The `/admin/*` routes mount `pw_core.web.llm_admin` as-is — dashboard, LLM run log, cost by model/agent, job queue, cache stats, and budget caps. Per-conversion LLM summary on the detail page is a filtered view of the same data, keyed by `job_id`.

Full doc: [docs/web.md](web.md).
