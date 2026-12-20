# The ingest command

`pagespeak ingest` is the backend phase: it converts a source document to `<stem>.raw.md` + `images/`. Phase 3 (cleanup → normalize → repair → structure → vision → split) runs separately via `pagespeak convert`.

## When to use `ingest` directly

Most of the time you want `pagespeak convert <input>`, which runs ingest internally and then runs Phase 3 in one go. Reach for `ingest` directly when:

- **Very long PDFs** (~500+ pages) where you want chunked-parallel workers (`--workers N`) and then want to iterate on Phase 3 separately without repeating the expensive backend step.
- **Crash recovery** — if a long ingest crashes mid-run, re-invoking the same `pagespeak ingest` command resumes from completed chunks; only the unfinished chunks re-run.
- **Two-command UX** — ingest once, iterate on cleanup / normalize / split many times: `pagespeak ingest thick.pdf -o ./out --workers 4` then `pagespeak convert ./out --normalize-headings --preset rag-default`.

For single-process runs (`--workers 1`, the default), `pagespeak convert` calls ingest internally; there is no practical reason to run them separately.

## Output shape

Regardless of worker count, `pagespeak ingest` always produces:

```
<output_dir>/
  <stem>.raw.md          # complete document as raw backend markdown
  images/                # all extracted images, flat
  manifest.json          # present only when --workers > 1
  chunks/                # present only when --workers > 1
    <page_range>/
      raw.md
      images/
```

Single-process and chunked runs are identical from Phase 3's perspective: it always reads `<stem>.raw.md` and `images/`. The manifest and `chunks/` dirs are an implementation detail of the chunked path — Phase 3 reads the manifest for one thing only: to refuse an ingest that never finished (see [Partial ingest](#partial-ingest)).

## The two execution paths

### Single-process (default, `--workers 1`)

```bash
pagespeak ingest manual.pdf -o ./out
# equivalent to what convert runs internally
```

- Calls Docling (or Marker, or MarkItDown) on the full document in one shot.
- Writes `<stem>.raw.md` and `images/`.
- No `manifest.json`. No `chunks/`.
- Best output quality: the reader sees the whole document (Marker decides heading depth from full-document font statistics), so the heading hierarchy is consistent.

### Chunked-parallel (`--workers N`, PDF-only)

```bash
pagespeak ingest thick-textbook.pdf -o ./out --pdf-backend marker --workers 4 --device cpu
```

- Slices the PDF into N-page chunks (default 50 pages each) and runs the reader in a `ProcessPoolExecutor` of N workers simultaneously.
- After all chunks complete, concatenates them into `<stem>.raw.md` and flattens images into `images/` with page-range-prefixed basenames (e.g. `0-49-_page_0_Figure_1.jpeg`) to prevent collisions across chunks.
- Page-anchor IDs (`<span id="page-X-Y"></span>`) are absolutized during concatenation so chunk-local page numbers don't collide.
- Writes `manifest.json` and `chunks/<page_range>/` per chunk.
- **Heading quality trade-off:** chunking flattens Marker's heading hierarchy because Marker computes depth from local font statistics that don't agree across chunk boundaries. Use `--normalize-headings` (or `--preset textbook`) in the subsequent `convert` phase to compensate; or stay on Docling, the default, which reads levels from the PDF's bookmarks and numbering and is fast enough on CPU to run a large document without `--workers` (see [backends.md](backends.md#speed)).

## Flags

| Flag | Default | Purpose |
|---|---|---|
| `<input>` | (required) | Path to the source document |
| `--output-dir`, `-o` | (required) | Directory for `<stem>.raw.md` and `images/` |
| `--workers`, `-w` | `1` | Worker count. `1` = single-process; `N > 1` = chunked-parallel (PDF only; refused with `--pdf-backend tophat` or `layout`, which read the whole document in one pass). Override the default via `PAGESPEAK_WORKERS` (applied to PDF input only). |
| `--chunk-pages` | `50` (or `PAGESPEAK_CHUNK_PAGES`) | Pages per chunk (chunked path only). Smaller = finer-grained resume; larger = less model-load overhead per chunk. |
| `--max-pages` | (all) | PDF only — convert just the first N pages, as a trial on a slice, with any `--workers`. Not with `--pdf-backend tophat` or `layout`, which read the whole document. A later `convert` of the whole source into the same dir refuses the trial's `raw.md`. |
| `--device` | (auto) | `cpu` / `mps` / `cuda`. `cpu` avoids the surya/MPS crash on Apple Silicon. |
| `--force-ocr` | off | PDF only — force OCR even on text-bearing PDFs. |
| `--pdf-backend` | `docling` | `docling` (default), `marker`, `tophat`, or `layout` (a book read with its profile). `ingest` does not read the folder's run record: name the reader when re-ingesting a folder that was read with another one. See [docs/backends.md](backends.md). |
| `--heading-hierarchy` / `--no-heading-hierarchy` | on | Docling PDF only; the other readers ignore it. Heading levels from PDF bookmarks → section numbering → font style; `--no-heading-hierarchy` gives one flat level. Requires `docling>=2.109`. |
| `--pdf-backend-kwargs` | none | PDF backend pipeline options as a JSON object, passed to the backend as-is. Recorded and inherited like the other ingest settings. See [docs/backends.md](backends.md). |
| `--docx-backend` | `markitdown` | `markitdown` (default) or `python-docx`. `.docx`-only, single-process. See [docs/docx-backends.md](docx-backends.md). |
| `--docx-outline-heading-depth` | `0` | python-docx only. The outline→heading switch. `0` (default) keeps the whole Word outline as a nested list (only the document title is `#`); `N>0` turns the top N outline levels into headings (`1` = `ilvl0` → `#`). |
| `--force` | off | Discard the manifest and `chunks/`, then re-ingest every chunk from scratch (chunked path only). |

> **Sandbox / `ProcessPoolExecutor`:** Chunked-parallel ingest fails with `PermissionError` on restricted macOS sandboxes. See [operations.md](operations.md).

## Resume semantics

Resume is automatic on the chunked path: re-invoking the same `pagespeak ingest` command re-reads `manifest.json` and skips chunks already marked `status: completed`. Only unfinished or failed chunks run.

```bash
# First run — 8 of 10 chunks complete, process killed.
pagespeak ingest thick.pdf -o ./out --workers 4

# Second run — picks up the 2 remaining chunks.
pagespeak ingest thick.pdf -o ./out --workers 4
```

On the single-process path there is no manifest; resume means the same thing as on `pagespeak convert` — `<stem>.raw.md` exists and is fresher than the source file, so the backend step is skipped entirely.

**Changed chunk plan:** a different `--chunk-pages` or `--max-pages` produces different page ranges. Completed chunks from another plan are shelved in the manifest (logged as `chunk_plan_changed` with the ranges): they never reach `raw.md`, so a `--max-pages` trial followed by the full run cannot concatenate overlapping pages, and their flattened copies leave `images/`. A later plan with the same ranges restores them instead of reading those pages again, so a trial after a full run costs only the trial.

**Run record:** `pagespeak ingest` stamps the settings it ran with (`pdf_backend`, `pdf_backend_kwargs`, `heading_hierarchy`, `force_ocr`, `page_range`, `docx_backend`, `max_pages`, …) into the `ingest_flags` block of `<outdir>/.pagespeak-run.json`, merging into an existing record. A following `pagespeak convert <outdir>` inherits them and carries the source identity forward; a `convert` of the source into the same dir refuses a `--max-pages` trial's `raw.md` instead of building the whole document from its first pages.

**Setting mismatch:** each chunk in the manifest records the backend and the settings that read it (`force_ocr`, the backend kwargs, `heading_hierarchy` under Docling, and `page_box_clip` under Marker, so a chunk read before Marker's text was clipped to its page is not mixed with clipped ones). Resuming with another backend or other settings refuses with a message naming each difference, instead of mixing chunks read two ways. Chunks read with Marker resume with `--pdf-backend marker`, and Docling chunks read without heading levels with `--no-heading-hierarchy`; `--force` re-runs all chunks from scratch.

### Partial ingest

`pagespeak ingest` exits 2 when a chunk fails, does not finish, or finished with its markdown gone, but `<stem>.raw.md` is still written from the chunks that succeeded — it holds part of the document. In the two-command workflow the second command would otherwise accept that partial snapshot and build a finished-looking document missing those pages.

So `pagespeak convert <outdir>` reads `manifest.json` and **refuses to run while any chunk is `failed` or `in_progress`**, exiting 2 and naming the page ranges. Re-run `pagespeak ingest` (without `--force`) to retry just the failed chunks, then convert.

To build the document anyway, accepting the gap, pass `--allow-partial-ingest` (`allow_partial_ingest=True` on `to_markdown()`); the run logs `ingest_incomplete_accepted` at WARNING. `--rerun-from ingest` drops the manifest, so a full re-ingest is never held back by the previous run's failures.

**Manifest schema v3:** `manifest.json` uses schema version
3. Files written by older versions (v1 / v2) are refused with a `--force` / `rm -rf` remediation message.

## One-command vs two-command UX

```bash
# One command — ingest + Phase 3 in a single invocation.
pagespeak convert thick.pdf -o ./out --workers 4 --normalize-headings

# Two commands — ingest once, iterate Phase 3.
pagespeak ingest thick.pdf -o ./out --workers 4
pagespeak convert ./out --normalize-headings --preset rag-default
pagespeak convert ./out --normalize-headings-mode llm  # iterate
```

The two-command form is useful when the backend step is very slow (large PDF, many workers) and you want to tune cleanup, normalize, and split without re-running Marker.

## Per-chunk image handling

When `--workers N > 1`, chunk images are flattened into `<output_dir>/images/` at concatenation time. Two collision-prevention rewrites happen on the worker side before writing the consolidated `<stem>.raw.md`:

1. **Page-range basename prefix** — each chunk's image basename is prefixed with its page range: `_page_0_Figure_1.jpeg` → `0-49-_page_0_Figure_1.jpeg`. This ensures images from different chunks with the same Marker-generated basename don't overwrite each other.

2. **Page-anchor ID absolutization** — Marker emits `<span id="page-X-Y">` where X and Y are chunk-local page numbers. At concatenation, IDs are rewritten to be absolute across the full document so cross-chunk `[label](#page-X-Y)` refs resolve correctly in the consolidated text.

`cross_refs="remap"` is automatically defaulted to `True` when a manifest is present in the output dir, ensuring Phase 3's anchor-rewrite pass runs.

## Manifest schema reference

`manifest.json` is the single source of truth for chunked-parallel runs.

```json
{
  "version": 3,
  "input_path": "/abs/path/thick.pdf",
  "input_sha256": "...",
  "pdf_backend": "marker",
  "chunks": [
    {
      "page_range": "0-49",
      "status": "completed",
      "raw_md": "chunks/0-49/raw.md",
      "images": ["chunks/0-49/images/_page_0_Figure_1.jpeg"],
      "completed_at": "2026-05-13T10:23:00Z",
      "error": null
    }
  ]
}
```

Manifest writes are atomic (`os.replace` after writing to a temp file) so a crash mid-write never leaves a torn file.

## Concurrency guide

| Execution | Bottleneck | Scaling |
|---|---|---|
| Single-process | CPU/RAM | Single backend call; no concurrency. |
| Chunked (`--workers N`, `anthropic`/`claude_code`) | CPU/GPU + RAM per worker | Each worker reloads its models (Marker: ~2GB of torch + surya state). On a 16GB Mac, 3–4 workers is the sweet spot. Cap at `min(cpu_count, free_ram_gb // 2)`. |

Vision-pass concurrency is a Phase 3 concern (`--vision-concurrency`), not an ingest flag. See [usage.md](usage.md).
