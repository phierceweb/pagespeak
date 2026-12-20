# `pagespeak repair-tables` — surgical table repair

Replace a Marker-broken table in an already-converted output dir with the clean grid Docling extracts from the same PDF page — no whole-document re-ingest, no re-vision. It fixes two Marker table-detection failures: a **collapsed** table (a whole grid jammed into one `<br>`-joined mega-cell) and a **split** table (Marker emitting each wrapped line of a multi-line cell as its own row, leaving the key or value cell empty).

This is the companion *fix* for the audit's `collapsed_table` defect: [`pagespeak audit`](audit.md) **reports** a table that Marker jammed into one `<br>`-joined mega-cell; `repair-tables` **fixes** it. The split-table defect is found by `repair-tables` itself — it is not audit-flagged. It is deliberately narrower than a wholesale `--pdf-backend docling` re-ingest (see [backends.md](backends.md)) — that would move the *whole* document onto Docling, inheriting Docling's weaknesses on code blocks, formulas and scanned pages, and busting the vision cache. `repair-tables` swaps in only the one clean table and leaves the rest of the Marker output untouched.

For AI assistants: there are two ways to run the splice — **inline** during conversion (`convert --repair-tables`, an ingest sub-step that needs no propagation) or **standalone** on an already-converted dir (`repair-tables <out-dir>`, which patches the `<stem>.raw.md` checkpoint only and so must be propagated — see [Propagating the fix](#propagating-the-fix)). Both reuse the same splice logic. It grafts external (Docling) extraction into Marker output, so spot-check a spliced table on an unfamiliar document; `--dry-run` (standalone) previews which tables it touches. The splice is a targeted fix for this one failure shape; it does not move the document onto Docling.

---

## Table of Contents

- [When to use it](#when-to-use-it)
- [Prerequisites](#prerequisites)
- [Running it](#running-it)
- [How it works](#how-it-works)
- [Propagating the fix](#propagating-the-fix)
- [What it will not do](#what-it-will-not-do)

## When to use it

Use it when all of these hold:

- [`pagespeak audit`](audit.md) reports a `collapsed_table`, or a converted `<stem>.md` shows a table crushed into a single `<br>`-joined cell.
- The document was converted from a **PDF** with the Marker backend — the collapse is a Marker table-detection failure, and Docling reads the same page correctly.
- The **source PDF** is still available.

Do not reach for it on authored multi-line cells. A legitimate cell with a handful of `<br>` line breaks is faithful output, not a collapse — `repair-tables` only acts on mega-cells of **≥30 `<br>`**, the same threshold the audit uses.

It also repairs **split tables** — where Marker breaks one multi-line cell across several rows, leaving continuation rows whose key or value cell is empty (pervasive in spec-heavy key/value tables with wrapped descriptions) — or, when key and value wrap together, a row whose key is a parenthetical second line (`(lid side)` under `Power switch`) beside a value that picks up mid-sentence. These are not audit-flagged; `repair-tables` finds them by those continuation-row shapes. Over-flagging a table with a legitimately empty cell is harmless — the splice only swaps in a Docling table that scores a strong two-way content match, leaving a no-better candidate untouched.

## Prerequisites

- Docling installed beside Marker: `pip install pagespeak[pdf]`.
- The source PDF available. Pass it with `--source`, or `repair-tables` finds it under `conversions/in/` from the document's run record ([Finding the source PDF](#finding-the-source-pdf)). When the record confirms no PDF (the document came from another format, or the file there has other bytes), it changes nothing and exits 1, saying why.

## Finding the source PDF

Without `--source`, `repair-tables` looks for the source PDF in `conversions/in/` and `audit --text-coverage` in its `--in-dir`; `verify` looks in its `--in-dir` when it does not use the PDF its source map names ([verify.md](verify.md)). Each goes by the source file name and SHA-256 recorded for the document: in its run record, or for `verify` with a source map, in the map. In a run record, they are the `file` and `sha256` strings of its `source_identity` when that holds a `file` string; when that `sha256` is missing or not a string, no SHA-256 is on record, whatever else the record holds. When the `source_identity` holds no `file` string, or there is none, the name is that of the record's `input`, and the SHA-256 on record is its `input_sha256` unless the `input` name ends in `.raw.md`, in lowercase: that checkpoint's `input_sha256` is its own and is not on record. A `sha256` in a `source_identity` that holds no `file` string is not read. `<stem>` is the document's name. The lookup promises this:

- It never uses a PDF whose bytes differ from the SHA-256 on record. Any other SHA-256 a record holds is not checked against the PDF.
- It uses no PDF when the recorded name is that of another format: a name that ends neither in `.pdf`, in any letter case, nor in `.raw.md`, in lowercase. An empty name counts as another format.
- For any other document with a SHA-256 on record, it uses only a PDF with those bytes. When the recorded name ends in `.pdf`, it looks for a file of that name, leaving out any folders recorded with it; when it finds no file of that name, or the recorded name is a `.raw.md` checkpoint, or no name is recorded, it picks a PDF by the words of the document's name. A file whose name is exactly the recorded name, its folders left out, with those bytes, in the input folder or a folder below it not reached through a link, is always found.
- For any other document with no SHA-256 on record, it checks no bytes. When the recorded name ends in `.pdf`, it looks for a file of that name, leaving out any folders recorded with it, and uses one it finds; which one, when several share the name, is not promised. A file whose name is exactly the recorded name, its folders left out, in the input folder or a folder below it not reached through a link, is always found. When it finds no file of that name, or the recorded name is a `.raw.md` checkpoint, or no name is recorded, it uses only a file named `<stem>.pdf`, letter case included, directly in the input folder (a link to a file counts), and no PDF when there is none.
- When it uses no PDF, `verify` gives the reason in the check rows marked `did not run`, `repair-tables` gives it and exits 1, and `audit --text-coverage` names the document under `no source PDF`. `repair-tables`, and `audit --text-coverage` given one document's folder, take `--source <pdf>`. `verify` has no `--source`: `verify --in-dir <the folder holding the PDF>` looks there by these same rules.

## Running it

**Inline, during conversion** — pass `--repair-tables` to `convert`. The splice runs as an ingest sub-step (after Marker writes `raw.md`, before cleanup), so the corrected table flows through the rest of the pipeline with no extra step. Good as a default for spec-heavy Marker PDFs, or whenever you know a document has Marker-collapsible tables:

```bash
pagespeak convert manual.pdf -o ./out --pdf-backend marker --repair-tables --preset rag-default
```

It is off by default (it never runs Docling unless asked). It runs when the PDF is read with Marker. `convert <pdf> -o <out> --repair-tables` logs a warning and leaves the tables as they are when it reads the PDF with another reader, when it reuses the folder's earlier `raw.md` (use the standalone command below for a folder already converted), or when Docling isn't installed; a document with no collapsed tables is unchanged.

**After conversion, standalone** — fix an already-converted output dir, then propagate the change (see below):

```bash
# Find the source PDF under conversions/in/ from the run record
pagespeak repair-tables conversions/out/<doc>

# Point at the source PDF explicitly (the record finds none, or it is elsewhere)
pagespeak repair-tables conversions/out/<doc> --source path/to/original.pdf

# Report what would change, write nothing
pagespeak repair-tables conversions/out/<doc> --dry-run
```

It prints one line per collapsed table — the line number, the `<br>` count, the located PDF page, and the outcome (`repaired`, `no-page`, `no-match`, `loses-words` with the words Docling's table lacks, or `absorbs-table`):

```
3 collapsed table(s) in manual.raw.md; Docling-splicing from conversions/in/manual.pdf…
  line 412 (88 <br>), page 43: repaired
  line 905 (61 <br>), page 71: no-match
  line 1210 (34 <br>), page 96: loses-words — Docling's table lacks: fuse, spare, widgets

repaired 1/3 table(s) → patched manual.raw.md
```

With `--dry-run` the same report prints but `raw.md` is not written.

## How it works

For each broken table in `<stem>.raw.md` — a collapsed `<br>` mega-cell or a split multi-line-cell table:

1. **Locate the page.** Take the most distinctive text from the broken table — the longest `<br>`-segment of a collapsed mega-cell, or the longest cell value of a split table — and search the PDF's text layer for the page(s) that contain it.
2. **Re-read just that page with Docling.** One page, markdown only, no image side-effects.
3. **Match the table by content.** Across every candidate page, pick the Docling table whose tokens overlap the broken table's most — scored *symmetrically* (both directions), so a bigger table that merely contains the block, or a tail of it, loses to the exact one. Reject the match if nothing clears the overlap floor, if Docling *also* collapsed that table, or if Docling's grid silently **drops a value** the original had — a per-value word-pair check, because a lost row is worse than the ugly-but-complete original.
4. **Check every token.** The splice replaces the whole Marker table, including rows outside the mega-cell the match was judged on, so Docling's table must hold every token of it, as many times: words in any script, whole numbers with an attached sign or comparison (`7.4`, `-5`, `< 5`), and symbols (`✓`, `$`, `%`, `°`). Markup is not counted: `<br>`, HTML tags with quoted attributes (an inline one joins, so `m<sup>2</sup>` reads `m2`), entities, the target of a link to a page anchor or URL, `_` / `*` emphasis, thousands separators, a LaTeX span's `$`, braces, `_` / `^` and formatting commands, and a few LaTeX symbols, which read as the symbol (`\times` is `×`, `\mu` is `μ`). Any other LaTeX command counts as words, and `<LLN or >ULN` or `<input>` count as wording. A word a hyphen split at a line break — `recom-<br>mended` in a cell, or a cell ending `recom-` above the same column's `mended` — counts whole when Docling's grid has it whole. When unsure, a token counts as lost: a refused splice leaves Marker's complete table in place. If any token is missing, Marker's table stays and the outcome is `loses-words`, naming them. If Docling's table also holds at least half of a neighbouring Marker table's body — Docling read the two as one — splicing it would print that table's rows twice: Marker's tables stay and the outcome is `absorbs-table`. Both refusals are logged as `table_repair_kept_marker`.
5. **Splice.** Replace the whole broken table block (the mega-cell, or the run of split rows) with Docling's clean grid.

The rest of the Marker output — body prose, headings, images, captions — is left exactly as it was. Only `<stem>.raw.md` is rewritten.

## Propagating the fix

This step is only needed after the **standalone** command — the inline `convert --repair-tables` flag runs before cleanup, so its fix is already carried through the rest of the pipeline. The standalone `repair-tables` rewrites `<stem>.raw.md` (the backend checkpoint) only. To carry the corrected table through cleanup into the master `<stem>.md` and `sections/`, re-run the pipeline from the cleanup stage, reusing the cached vision descriptions so it costs nothing:

```bash
pagespeak convert conversions/out/<doc> --from cleanup --vision-cache-only
```

Match the split flags the original run used — read them from `<doc>/.pagespeak-run.json` `resolved_flags` (e.g. `--split-sections`, `--nested-split`, `--preset`); the run-record schema is in [presets.md](presets.md). `--vision-cache-only` guarantees no live vision call fires: the images are unchanged, so every description is a cache hit (see [caching.md](caching.md)).

## What it will not do

- **It refuses to splice a no-better table.** A `no-match` outcome means Docling's grid did not clearly correspond to the broken table, Docling collapsed it too, or Docling's grid would silently **drop a value** the original had (it keeps the complete-but-ugly Marker table over a cleaner one that loses a row). A `loses-words` outcome is the same refusal at word level: Docling read the table, but a word of Marker's table is not in its grid. An `absorbs-table` outcome means Docling's table also carries the next or previous Marker table. The original table is left in place — `repair-tables` never replaces a table with a worse one.
- **It cannot fix image-based tables.** A `no-page` outcome means the cell's text was not found in the PDF text layer (e.g. a table that is itself a scanned image). There is nothing for Docling to grid.
- **PDF + Marker only.** The fix is built around Docling re-reading a PDF page; it does not apply to DOCX, HTML, or other formats.
- **It does not judge the result.** Spot-check a spliced table on an unfamiliar document.

Prefer `--dry-run` first (standalone) on an unfamiliar document to preview which tables the splice will touch.
