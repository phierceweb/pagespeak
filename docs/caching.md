# Caching & re-test ergonomics

pagespeak persists every expensive intermediate so a re-run only re-does the work that's actually under test. This doc is the canonical map of cache layers, invalidation rules, and the knobs for picking which layers to bust.

## Layout — what's cached, where, and how it invalidates

| Stage | Cache file(s) | Auto-invalidated by | `--rerun-from <stage>` busts |
|---|---|---|---|
| `ingest` | `<stem>.raw.md`, `images/`, `chunks/`, `manifest.json`, `.pagespeak-hierarchy.json` | source mtime > raw.md mtime (for a `layout` build, its profile's too); a recorded ingest-setting mismatch refuses the resume (see [pipeline-ingest.md](pipeline-ingest.md)) | own structural |
| `cleanup` | `<stem>.cleaned.md` | content+flags hash | own structural |
| `decorations` | (in-memory; no persistent file) | always re-runs | — |
| `normalize` | `.heading-normalize-cache/<hash>.json` (LLM mode), `<stem>.normalized.md` (snapshot) | content+model hash (cache); cascade (snapshot) | own (cache content-keyed, snapshot mtime-gated) |
| `repair` | `<stem>.repaired.md` (snapshot; $0 deterministic — no content-keyed cache) | cascade (snapshot) | own structural |
| `structure` | `<stem>.structured.md` (snapshot; $0 deterministic — no content-keyed cache) | cascade (snapshot) | own structural |
| `vision` | `<stem>.visioned.md` (structural snapshot, post-inject + TOC), `.vision-cache/<phash>.json` (content-keyed; `svg-<sha256>.json` for an SVG) | image content change (cache; **engine-independent** — a description is reused regardless of which backend/model made it); cascade (snapshot) | own structural + own content-keyed cache; `.vision-cache` preserved **and reused** across *upstream* cascade |
| `split` | `sections/`, `INDEX.md` | always | structural |

The pipeline order is:

```
ingest → cleanup → decorations → normalize → repair → structure → vision → split
```

### Why content-keyed caches survive the cascade

Two caches — `.vision-cache/<phash>.json` and `.heading-normalize-cache/<hash>.json` — are keyed by content hash, not mtime. The phash for an image and the content hash for a heading list both encode validity directly: same image → same phash → cache hit; same heading list → same hash → cache hit. They self-invalidate when the input changes, regardless of upstream re-runs. An SVG has no perceptual hash, so its key is `svg-` and the SHA-256 of the file: the same file is a cache hit, and any edit to it is a miss.

**The vision cache is engine-independent.** A cached description is keyed by the image alone — it is reused whenever the same image reappears, *regardless of which backend or model produced it* (`claude_code` / `anthropic` / `openrouter`). The `backend`/`model` recorded in each entry are provenance only, never a reuse gate: a description is a function of the image, so switching engines must not silently re-spend on images already analysed. Re-ingesting or tinkering with cleanup/normalize/repair therefore reuses every already-analysed image for free. To force fresh descriptions, delete the cache explicitly (`--rerun-from vision` / `pagespeak invalidate <dir> vision`). (The heading-normalize cache differs deliberately: its hash *includes* the model + mode, so a model/mode change re-runs it.)

So the cascade rule is: `--rerun-from <stage>` busts the target stage's OWN cache (whether structural or content-keyed) plus every downstream stage's STRUCTURAL files. Downstream content-keyed caches are PRESERVED.

Concrete: `--rerun-from ingest` invalidates raw.md + images + chunks + manifest.json + `.pagespeak-hierarchy.json` (the heading-provenance marker — a stale copy would keep the repair passes gated off after a re-ingest switches backends) + the downstream snapshot files (cleaned.md, normalized.md, repaired.md, structured.md, visioned.md) + the split output, but **leaves `.vision-cache/` and `.heading-normalize-cache/` intact**. On re-run, Marker may produce identical-by-phash images that hit the vision cache for free, and the normalize LLM call may hit the heading-normalize cache if the heading list is unchanged. It reads the source document again, so run it on the source (`pagespeak convert <source> -o <out> --rerun-from ingest`); on an output folder `convert` refuses it before deleting anything.

To force a brand-new run with all caches gone, use `rm -rf <output_dir>` or chain `--rerun-from vision` after `--rerun-from ingest` (each invalidation is composable).

## Cleanup-affecting flags

A flag change on any of these invalidates `<stem>.cleaned.md`:

- `cleanup` (level)
- `cross_refs`
- `strip_frontmatter`
- `decoration_threshold`
- `decoration_hamming_distance`

The previous run's resolved flags are read from `<output_dir>/.pagespeak-run.json`.

## Two ways to bust caches

### Inline: `--rerun-from <stage>`

Valid stage names: `ingest`, `cleanup`, `decorations`, `normalize`, `repair`, `structure`, `vision`, `split`.

```
pagespeak convert manual.pdf -o ./out --rerun-from cleanup
```

Deletes the cleanup cache and everything downstream, then runs from the start. Useful when you've changed code and want to re-test the affected phase against the existing upstream caches.

> **Destructive, but self-healing by default.** `--rerun-from <stage>` removes that stage's cache **plus every downstream structural artifact**, including `sections/` and `INDEX.md`. Re-run flag inheritance (below) rebuilds them with the original run's flags, so a bare `--rerun-from` no longer strands you without `sections/`. The one way to reproduce the old trap is `--no-inherit` (or deleting the run record) — with bare defaults, deleted outputs are **not regenerated** because `--split-sections` defaults to off.

### Re-run flag inheritance

When `pagespeak convert` targets an output dir that holds a `.pagespeak-run.json`, every flag you don't pass on the command line defaults to that record's `resolved_flags` — a re-run reproduces the original run's shape without re-typing `--split-sections --nested-split --split-min-level …`. One notice line names everything taken: `defaults inherited from .pagespeak-run.json: split_sections=True, … (explicit flags win; --no-inherit for bare defaults)`.

Precedence per flag: **explicit CLI flag** > **explicit `--preset`** (for the preset-controlled flags) > **recorded `resolved_flags`** > built-in default. The inheritable single-form switches have `--no-` forms (`--no-split-sections`, `--no-nested-split`, `--no-english-only`, `--no-repair-tables`, `--no-force-ocr`, `--no-heading-hierarchy`) so an inherited `true` is overridable per flag; `--no-inherit` disables the mechanism wholesale.

What inherits: the deterministic, $0, output-shaping flags — cleanup/cross-refs, the splitter family except `split_target_kb` (including `english_only`, `min_body_chars`, and the library-level `regenerate_toc` / decoration knobs), `pdf`/`docx` backend selection and `pdf_backend_kwargs`, `repair_tables`, `force_ocr`, `page_range`, `html_base_url`, normalize on/off + mode, and the provenance flags. What never inherits: LLM/engine/spend selection (`diagrams`, `vision_backend`/`vision_model`/`vision_concurrency`/`vision_cache_only`/`vision_all_images`, `preserve_alt`, `normalize_headings_model`, `normalize_headings_backend`), machine-specific runtime (`device`, `--workers`), and size packing (`split_target_kb`), which applies only to a run that passes it — engine choice stays a per-invocation decision, so a record can never silently select a paid backend.

A missing or unreadable record inherits nothing (a warning is logged); a recorded value the CLI would reject (e.g. an unknown cleanup level) fails loudly naming the record. The record itself survives `--rerun-from` and `pagespeak invalidate` — invalidation never deletes `.pagespeak-run.json`.

### First-conversion defaults from a pagespring manifest

pagespring stages each document beside a `manifest.json`. When `pagespeak convert <file>` finds one in the file's folder with a `pagespring_version` key, and the output folder holds no `.pagespeak-run.json`, the run defaults `--provenance` on and `--source-label` to the manifest's `title`. One notice line names what was taken: `defaults inherited from <folder>/manifest.json: provenance=True, source_label='…' (explicit flags win; --no-inherit for bare defaults)`.

- **Only a first conversion.** An output folder that holds a run record takes nothing from the manifest, whether `convert` or `pagespeak ingest` wrote the record and whether or not it can be read.
- **Only those two values.** No other key is read: never `--source-type`, never a flag that shapes the output. A manifest with no `title`, a blank one or one that is not text turns provenance on and leaves the label to be made from the file name.
- **Precedence per flag:** explicit CLI flag > explicit `--preset` (it decides `provenance`) > run record > manifest > built-in default. The title is taken only when `provenance` comes out on, since a label alone turns frontmatter on: `--no-provenance`, or a preset with provenance off, takes nothing.
- A `manifest.json` that is unreadable, not JSON, or has no `pagespring_version` key is ignored and the run goes on. `--no-inherit` turns this off together with record inheritance.

CLI only, like record inheritance: `to_markdown()` reads no manifest.

### Out-of-band: `pagespeak invalidate`

```
pagespeak invalidate ./out cleanup
```

Same invalidation logic, no re-run. It takes the document's name from the folder's `<stem>.raw.md`, else from the input `.pagespeak-run.json` names; pass `--source-stem <stem>` for a folder with neither, or with more than one `<stem>.raw.md`. `invalidate`, and `convert --rerun-from`, refuse a document name that none of the folder's checkpoints carries, and a name that is empty, `.`, `..` or holds a path separator, before deleting anything. A folder with no stage checkpoint is not checked for a matching name. Useful for:

- Staging a fresh re-test before running multiple `convert` invocations.
- Scripted batch operations (invalidate across a fleet of output dirs, then trigger CI).

## Running phases independently (`--from` / `--stop-after`)

The pipeline is a list of phases run by a sequencer; each phase reads its input checkpoint and writes its output checkpoint. Two flags slice which phases run, so you can validate one phase at a time:

- `--stop-after <phase>` — run normally but halt after `<phase>` (its checkpoint is written; nothing downstream runs). Always safe; needs no special setup.
- `--from <phase>` — begin at `<phase>`, hydrating its input from the existing upstream checkpoint on disk (does **not** bust caches — that's `--rerun-from`). Errors if the input checkpoint is absent.

Phase names: `ingest | cleanup | normalize | repair | structure | vision | split` (no `decorations` — it is a sub-step of `cleanup`, not a standalone phase). Input checkpoint per phase: cleanup←`raw.md`, normalize←`cleaned.md`, repair←`normalized.md`, structure←`repaired.md`, vision←`structured.md`, split←`visioned.md`. Output checkpoint per phase: ingest→`raw.md`, cleanup→`cleaned.md`, normalize→`normalized.md`, repair→`repaired.md`, structure→`structured.md`, vision→`visioned.md` (post-inject + TOC), split→`sections/`+`INDEX.md`.

`--from X --stop-after X` runs **exactly one phase**. Examples:

```
# produce/inspect ONLY the cleaned phase, then stop
pagespeak convert ./out --from cleanup --stop-after cleanup
# re-do just heading-normalize against the frozen cleaned.md
pagespeak convert ./out --from normalize --stop-after normalize
```

`--from` vs `--rerun-from`: `--from` *trusts* upstream checkpoints and starts there; `--rerun-from` *invalidates* the stage (+downstream structural) then runs to the end. Use `--from`/`--stop-after` for methodical phase-by-phase iteration; `--rerun-from` to force a stale stage to recompute.

All seven phases write a structural checkpoint, so any one runs standalone from its real input — `--from split` splits the true post-vision `visioned.md`. (`decorations` deliberately has no standalone checkpoint: it is a `cleanup` sub-step, not a phase, and promoting it to a reordered standalone phase would be behaviour- changing — see `_rerun.py`.)

### A hand edit to a checkpoint

[`pagespeak scalpel`](scalpel.md) edits `<stem>.structured.md` by hand. The edit is lost when a run writes the checkpoint afresh: a plain `convert` of the folder, `--from` at `structure` or a stage before it, and `--rerun-from` at any stage; `--from vision` and `--from split` keep it. `pagespeak scalpel replay <output>` makes the logged edits again. The log (`<output>/.pagespeak-scalpel.jsonl`) is not a cache: no `--rerun-from` or `invalidate` stage removes it.

## Resume-from-cleaned

A re-run with no `--rerun-from` flag will resume from `<stem>.cleaned.md` IFF:

1. `<stem>.cleaned.md` exists.
2. Its mtime ≥ `<stem>.raw.md` mtime.
3. The cleanup-affecting flags in the previous run.json match the current resolved flags.
4. The run did not explicitly start at cleanup. `--from cleanup` forces a fresh cleanup re-run — the shortcut is for the normal full run, not an explicit per-stage start, otherwise per-stage iteration on cleanup would silently reuse the stale cache and never run the code under test.

When resume hits, the log includes `resume_from_cleaned path=...`. The ingest and cleanup phases are skipped — including the decorations sub-step, since `cleaned.md` is already post-decoration. Normalize, repair, structure, vision (with TOC regen), and split run.

## `<stem>.raw.md` is truly raw

The DOCX `_strip_template_frontmatter` step runs in Phase 3 (cleanup), not inside `convert_with_markitdown`. So raw.md is the unmodified backend output; toggling `--strip-frontmatter` invalidates `<stem>.cleaned.md` (it's a cleanup-affecting flag) but leaves raw.md untouched.

## Baselines

A baseline preserves a result for later comparison — useful when you want to re-run after changing pipeline code and see what changed.

```
.baselines/<label>/
├── <stem>.md           # consolidated
├── INDEX.md
├── sections/           # full tree
└── .pagespeak-run.json # snapshot of resolved config + counts
```

What's NOT in a baseline (cheap to rebuild from caches; would bloat storage): the stage checkpoints (`raw.md`, `cleaned.md`, `normalized.md`, `repaired.md`, `structured.md`, `visioned.md`), vision-cache, heading-normalize-cache, images.

### Two ways to baseline

**Explicit:**

```
pagespeak baseline save ./out --label pre-change
```

Default label is `<version>-<YYYYMMDD-HHMMSS>` so multiple unlabeled saves don't collide.

**Automatic on version change:**

When `to_markdown()` runs after `__version__` changed since the previous successful run, the previous output is auto-baselined into `.baselines/<previous-version>/` before the new run touches anything. Skipped on first run, when previous output had no sections, or on write failure (logged as WARNING, never fatal).

### Inspecting baselines

```
pagespeak baseline list ./out
```

Prints a fixed-width table with label, version, preset, saved-at, section count, image count. Sorted by saved-at descending.

### Diffing baselines

```
pagespeak baseline diff ./out pre-change
```

Default output is a structured summary in three parts:

1. **Run record diff** — field-level diff of `.pagespeak-run.json`. Only changed fields shown. Unchanged → `Run record: unchanged`.
2. **Section filename set** — added / removed / renamed paths. Renames detected by either body sha256 match (similarity 1.0) or same-folder + Levenshtein basename ≤ 4 + body similarity ≥ 0.8.
3. **Per-section line-count rollup** — `+N -M` per file in both, sorted by total change descending. Top 30 by default; everything excluded from rename pairs.

Drill-in:

```
pagespeak baseline diff ./out v1 --show-section "Intro.md"
pagespeak baseline diff ./out v1 --show-consolidated
```

Both produce a `difflib.unified_diff` over the file pair. The two flags are mutually exclusive.

For a raw filesystem diff outside the structured summary:

```
diff -r ./out/.baselines/pre-change/sections/ ./out/sections/
```

## Quick reference

| You want to… | Do |
|---|---|
| Re-test splitter changes | `--rerun-from split` |
| Re-test cleanup or frontmatter logic | `--rerun-from cleanup` |
| Re-test normalize (heading levels) | `--rerun-from normalize` |
| Re-test post-LLM heading repair | `--rerun-from repair` |
| Re-test vision/diagram extraction (deletes `.vision-cache`) | `--rerun-from vision` |
| Re-test the whole pipeline (e.g. backend swap) | `--rerun-from ingest`, given the source document (refused on an output folder) |
| Stage a re-test for later | `pagespeak invalidate <out> <stage>` |
| Force a brand-new run | `rm -rf <out>` |
