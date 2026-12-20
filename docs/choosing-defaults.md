# Choosing conversion defaults

Pick the right pagespeak settings for a new document — the pre-ingest triage that a future auto-classifier will eventually do automatically.

---

## Table of Contents

- [The canonical recipe](#the-canonical-recipe)
- [Pre-ingest classification](#pre-ingest-classification)
- [When to deviate from the canonical recipe](#when-to-deviate-from-the-canonical-recipe)
- [Vendor-template patterns](#vendor-template-patterns)
- [Known pagespeak gaps no recipe can fix](#known-pagespeak-gaps-no-recipe-can-fix)
- [Validation discipline](#validation-discipline)
- [Adding a new vendor profile](#adding-a-new-vendor-profile)

---

## The canonical recipe

For a typical manual or structured PDF, start with:

```bash
bin/run convert "<file>.pdf" -o conversions/out/<slug> \
    --preset rag-default --normalize-headings-mode llm_full
```

And set once in `.env`:

```
PAGESPEAK_DEFAULT_DEVICE=cpu             # when reading with Marker: avoids the surya MPS crash on Apple Silicon
PAGESPEAK_CLAUDE_CODE_TIMEOUT_S=1800     # default; bump only if very large llm_full payloads time out
```

**Do** pass `--normalize-headings-mode llm_full` explicitly — `rag-default` defaults the mode to `heuristic`, which silently skips on manuals without numbered headings (a common case) and produces catastrophic output (recurring page furniture promoted to a `#` heading, inline callouts promoted to `## Important note:` headings, short list items promoted to headings).

**Do not** rely on `rag-default` alone for a heading-flat manual. The preset is right for everything except heading mode.

See [`docs/presets.md`](presets.md) for the full `rag-default` flag set, [`docs/normalize-headings.md`](normalize-headings.md) for how `llm_full` differs from `heuristic` and `llm`, and [`docs/usage.md`](usage.md) for the full env-var table.

---

## Pre-ingest classification

Run a 50ms text peek with `pypdfium2.get_text_range()` on the first / middle / last page. The text alone tells you almost everything.

### Detect non-manuals and skip them

Some PDFs aren't manuals at all — they're product webpages saved to PDF. Two flavors:

**Flavor A — image-only screenshot.** `len(pdf) == 1` and `get_text_range()` returns empty. Output will be one full-page vision caption with zero structured content.

**Flavor B — text-bearing product page.** `len(pdf) == 1` and the text contains commerce markers (`$XXX`, `Add to cart`, `Article No.`, breadcrumb-style `/ Products / …`, `Delivery time:`). Output will be marketing prose, not procedural manual content.

**Do** refuse both: raise / warn / re-source from the vendor's actual support page rather than converting.

**Do not** spend vision quota on either — the conversion produces nothing usable for RAG.

### Detect HTML-export PDFs (high-confidence green-light)

If page 1 contains the literal string `PDF export of the original HTML manual` (or similar), the source was authored with proper HTML headings and the canonical recipe will produce clean 4-level nesting. Confidence high — proceed without extra scrutiny.

### Detect aggregator-wrapped downloads

Some manual-aggregator sites wrap every download with a nav page at the head (a links page + a duplicate Table of Contents) and a trailer at the tail (a related-projects page + a site logo). Both are RAG junk.

**Do** trim head + tail post-conversion (or before ingest into your vector DB). The real manual is between the first real chapter (e.g. `# User Guide`) and the last legal/copyright section.

### Detect multilingual — two flavors require different handling

**Flavor 1 — whole-doc repeated in N languages.** Same content in English, French, German, … each language a contiguous block. The peek catches it because non-English text appears at *both* a middle page and the last page.

**Do** convert only the English block with `--page-range <start>-<end>`. Cuts vision quota ~N×. To find the boundary, run a `--no-diagrams` scout first and look at the *last English content* in the scout text — not the last English image-page number. Text tails often extend a page beyond the last diagram.

**Flavor 2 — mostly-English manual with a multilingual regulatory chapter.** Chapters 1–4 entirely English; the final regulatory chapter has per-country `##` sub-sections, some written in a local language (e.g. a local-language block under a `## <Country>` heading). The peek catches it because non-English text appears *only* in the last ~10% of pages, mixed with English `##` headings.

**Do** add `--english-only` to the split (`--split-sections`): it drops the non-English branches and keeps the English ones — see [cleanup.md](cleanup.md). Its known gap is a boilerplate block repeated in all 24 EU languages, whose short function words collide with English. Without the flag, the mixed-language tail stays (English RAG queries won't retrieve the non-English chunks). `--page-range` does not help here — the multilingual content is interleaved per-section, not contiguous at the tail.

### Detect big-doc threshold (~300+ pages)

For a large manual at `len(pdf) >= ~300`, the diagram-extraction quota becomes prohibitive (at a typical ~1–2 images/page, a 1,000+-page manual can be thousands of vision calls).

**Do** switch to the big-doc recipe: `--no-diagrams`, and under Marker `--workers N --device cpu` as well (Docling usually reads a document this size single-process; see [backends.md](backends.md#speed)). UI screenshots are not captured, but for *text* RAG of a large manual, the prose (menus, specs, procedures) is the value — screenshots add little.

**Do not** drop `--device cpu` under Marker. `--workers` alone does not avoid the Marker/surya MPS crash — each chunk worker still runs surya and any chunk hitting a bad page still dies, producing a doc with holes.

---

## When to deviate from the canonical recipe

Each deviation has a real cost. Apply only when the trigger fires.

### Use Marker instead of Docling when Docling loses text or the PDF is code, formulas or scans

A PDF is read with Docling unless `--pdf-backend` names another reader. Docling takes heading levels from the PDF's bookmark outline, then section numbering, then font style, and reads side-by-side spec tables correctly.

Triggers for `--pdf-backend marker` (install `pagespeak[pdf-marker]`):

- **Body text is missing.** Docling files prose set inside a figure region (plugin-UI screenshots, print-format brochures) with the picture, and the text never reaches the markdown. `pagespeak audit <out> --text-coverage` flags it; run it on the first document of a new vendor or class ([audit.md](audit.md)).
- **Code, formulas or scanned pages.** Docling collapses a multi-line code block to one line and writes formulas as glyph codes; Marker keeps code blocks and emits LaTeX (see the [backend table](backends.md#when-to-pick-which)).
- **Pages cut from two-page spreads, or a section title printed atop every page.** The page-box clip and the repeated-text remover are Marker-only ([backends.md](backends.md#marker)).
- **Non-contiguous page ranges.** Docling collapses them to one span.

**What to expect from Docling:**
- OCR introduces spacing / ligature noise in body text (`fi nish`, `eff ected`, doubled spaces).
- Docling tends to promote repeating page-band / header decorations (a logo strip or running header on every page) into `##` headings; on Marker output the cleanup stage's `demoted_recurring_scaffold` handles these.
- On section numbering alone (no outline), Docling 2.115 can invert bare-integer chapter numbering and Docling 2.155 did not in the PDFs measured; after pagespeak's cleanup, no section sat above its chapter on either version. Check the output before adopting either backend for a document class.

**What to expect from Marker:** a spec table laid out beside a second column of text can come out with blank cells (the values fall into the wrong cell or are dropped, silently), and heading levels are guessed from font sizes.

**Do not** switch the reader of a conversion that already has image descriptions without counting the cost: one reader's image crops don't match the other's, so nearly every image is described again. A re-run keeps the reader the folder's run record names; changing it takes `--pdf-backend <other> --rerun-from ingest` from the source.

### Use `--device cpu` (until you set the env var) when Marker hits the surya MPS crash

Trigger: Marker fails mid-conversion on Apple Silicon with `torch.AcceleratorError: index N out of bounds` originating in the surya vision encoder.

**Do** set `PAGESPEAK_DEFAULT_DEVICE=cpu` in `.env` once and never type `--device cpu` again. The MPS crash hit rate is high enough on Apple Silicon that `cpu` is effectively the right default.

**Trade-off:** CPU layout/OCR is slower than MPS (≈ 6 sec/page vs ≈ 2 sec/page on a typical M-series). Combine with `--workers N` on big docs to recover throughput via parallelism.

### Use the big-doc recipe for ≥ ~300-page manuals

Covered above under [Pre-ingest classification](#pre-ingest-classification).

### Almost never use `--normalize-headings-mode heuristic`

The `heuristic` mode is for textbook-style PDFs with numbered headings (`1.2`, `3.4.1`). For a manual without numbered headings, it silently skips and the doc ships with the reader's raw heading detection, which under Marker on a typical such manual produces many flat `#` headings of page furniture, callouts, and short list items. The `llm_full` rescue power on these inputs is dramatic; the cost of NOT using `llm_full` is catastrophic, not cosmetic.

---

### Use the layout backend when a book's conventions are regular and worth a profile

**Do** reach for `--pdf-backend layout` when a long PDF book sets its structure plainly — a single text column, one heading face, numbered captions, ruled tables, a fixed running head — and Marker and Docling both get it wrong. It does not read text columns or running footers yet ([what it does not read yet](layout-backend.md#what-it-does-not-read-yet)). Write the profile once, convert, read the whole master, and fix the profile, not the output. See [layout-backend.md](layout-backend.md).

**Do not** use it for a scanned PDF (text layer only), or for a short document a hand fix would settle faster than a profile.

## Vendor-template patterns

Vendors consistently use the same PDF template across products. Once you've seen one product's output from a vendor, you can predict the next.

The pattern matters because it gives the classifier a high-confidence input: detect the vendor's signature (a URL near the top, a distinctive heading phrase, the literal company name) → apply the known recipe → expect the known output shape and the known artifacts.

### Two principles

**Principle 1.** Vendor templates are consistent *both* in their successes and in their failures.

If one product's PDF from a vendor produces clean nested chapters with a working anchor TOC, the next product's PDF from the same vendor will too. If one product's PDF emits a page-band into the body and loses top-level dividers as plain text, the next one will too.

**Principle 2.** Within a single vendor, the source-class matters more than the product.

A vendor's *print-format* PDF (designed for a printed manual) and the same vendor's *HTML-export* PDF (rendered from web docs) produce very different output qualities for the same recipe. The HTML-export consistently wins — real `<h1>`/`<h2>`/`<h3>` tags survive the round-trip into Marker's heading detection.

### What to capture for each new vendor

When you observe a new vendor's pattern, record:

- **Signature** — a literal substring or URL that identifies the vendor's PDF (e.g. `vendor.com/get-started`, `ACME MAIN Manual`).
- **Source-class** — print-format, HTML-export, aggregator download, vendor-direct download. Often inferable from a literal line in the doc.
- **Expected structure** — what a clean output looks like (number of H1 chapters, presence of anchor TOC, etc.).
- **Known artifacts** — what to expect / watch for that the recipe alone can't fix (page-band leak, lost dividers, callout-as-heading, etc.).
- **Verdict** — does the canonical recipe produce A/B/C/F output for this vendor's class? Add one example so the next reader can verify.

See [Adding a new vendor profile](#adding-a-new-vendor-profile) for where to record this.

---

## Known pagespeak gaps no recipe can fix

These show up in output regardless of which recipe you pick. The classifier can *predict* them but can't *prevent* them — they're pagespeak features waiting to be built.

### `llm_full` does not infer subsection grouping from topic adjacency alone

If Marker emits a flat list of `#` headings and the only signal that one should be a child of another is topical (a subsection sits under a parent by subject alone, with no numbering or indentation in the source), `llm_full` leaves them as `#` peers. It re-levels what looks like a chapter/subsection pattern (numbered, indented in source) but proximity + topical relevance alone don't trigger nesting.

Effect: shallower hierarchy than ideal. Body content still complete; navigation and section context weakened.

### Marker can silently drop chapter headings — even when the doc's own TOC lists them

On docs with a real `Contents` / `Table of Contents` table at the top, Marker sometimes detects chapters 1, 3, 4, … as headings but misses chapter 2 (or 9, or 12) entirely. The chapter exists in the TOC table cell; no `# N. <title>` exists anywhere in the body. `llm_full` cannot recover this — it only operates on the heading list Marker emits.

Detect this post-conversion: parse the doc's own `## Contents` table, extract chapter numbers, and assert every chapter has a matching `# N.` (or `## N.`) heading in the body. Mismatches flag a Marker miss.

Effect: navigation/browse is impaired (a TOC-based reader sees the chapter listed but the link doesn't resolve); RAG retrieval is largely unaffected (the chapter's body text is still in the doc, just under a wrong-level or missing heading).

### Exploded parts-list diagrams lose the reference → part-name mapping

Some manuals end with exploded-view parts diagrams where each component is labeled with an alphanumeric reference (e.g. `A1`, `B2`, `C3`) and a separate key/legend maps each reference to a part name. The vision caption transcribes the list of visible references but rarely transcribes the reference → name mapping even when the legend is visible.

Effect: a RAG query "what's part A1?" returns nothing useful. Body retrieval of the chapter still works; only the parts-catalog lookup is broken. Fixable via diagram-prompt enhancement (explicit instruction to transcribe a visible legend table when present).

### No automatic vendor-template recognition

The classifier signals in this doc are currently a human / AI-assistant checklist, not a runtime feature. When pagespeak gains a pre-ingest classifier, this doc becomes the input.

---

## Validation discipline

Producing these defaults surfaced four meta-rules that apply to any conversion review.

### Read the actual output, not the metrics

A green test count, a zero diff vs. a prior run, or a clean-looking heading-count distribution (`1 H1 / N H2 / N×3 H3`) proves only that the measured thing didn't change — not that it was ever correct. Always pair an auto-check with a human read of the actual rendered markdown.

### Heading counts are not heading quality

A perfect-pyramid distribution can hide H3 noise (twenty `### Important note:` repeats, page furniture demoted but not removed). Inspect *which* headings exist at each level, not just *how many*.

### The read-by-eye must be holistic and worst-case

A real read that only checks the new feature on hand-picked easy inputs is the same failure as a passing metric, wearing a costume. The read is valid only when (1) it covers the *whole* output (would a consumer accept all of it?) and (2) it's done on the inputs that stress the change hardest, not the ones that show it best.

### Pair every operational tunable with an end-to-end test

Unit-testing the helper (`_foo_timeout_s()` returns 1800 when env unset) is not enough — the helper might be wired into dead code. Add an end-to-end test that asserts the env value actually reaches the runtime call site (e.g. the LLM client's `timeout=` kwarg). This is the lesson the `PAGESPEAK_CLAUDE_CODE_TIMEOUT_S` extraction had to learn the hard way.

Validate by reading the actual converted output, not by trusting a zero-diff or a token grep.

---

## Adding a new vendor profile

When you convert a manual from a vendor not yet covered:

1. **Run the canonical recipe first.** Don't reach for deviations on the first attempt.
2. **Do a holistic read.** Title, full chapter outline, mid-section body, tail, spec/troubleshooting tables. Check the H3 level for callout-as-heading noise.
3. **Identify the source-class.** Look for `PDF export of the original HTML manual` (HTML-export), an aggregator's nav/links + related-projects wrappers (aggregator download), or vendor-direct (no wrapper).
4. **Record the vendor signature.** The shortest substring that uniquely identifies this vendor's PDF (URL, brand name, manual title).
5. **Record the expected structure.** Approx. H1/H2/H3/H4 counts for a clean run, presence/absence of anchor TOC, spec section layout.
6. **Record the known artifacts.** What the recipe can't fix on this vendor's docs.

Then add a short paragraph to [Vendor-template patterns](#vendor-template-patterns) — keep it principle-led, not vendor-exhaustive. Two or three examples per pattern is plenty; ten is going-stale territory.
