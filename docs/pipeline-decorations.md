# Stage: decorations

Handles repeated page-furniture images — running page headers, footer logos, watermarks — that Marker extracts once per page. Only a provable repeat is removed, and inside a sentence it leaves its text behind; a large one stays, since a manual repeats its drawings too. A separate rerun stage, but it executes inside the cleanup stage, before the per-line transforms.

## What it does

1. Computes a perceptual hash (phash) for every extracted image.
2. Clusters near-identical phashes by Hamming distance (`decoration_hamming_distance`, default 2).
3. A cluster of at least `decoration_threshold` files (default 5) is a repeated picture. Each ref to it takes the first of these that fits:
   - **In a sentence, or a table row with words in it, and its source text says something** → the text stands in for the picture, in italics: a help site that saves a new file for every use of a button reads "Tap _the Add button_, then tap Done". The text counts when it describes the picture or is a number alone (a callout in a parts table); a filler label ("User-added image"), a file name or a mark does not.
   - **Large and used at most 50 times** → left alone. A picture whose longer side is at least 200 pixels is usually content: a manual prints the same wiring diagram in every section it applies to. Uses count every ref to any near-identical copy (a ref's file name is read decoded, query and fragment dropped), so one picture saved as a file per page is used once per page. A run of pictures each near-identical to the next counts as one picture, so a long series of samples that differ only slightly can pass the limit and go: raise it for such a document. Tunable with `PAGESPEAK_DECORATION_KEEP_MIN_PX` (`0`: any size) and `PAGESPEAK_DECORATION_KEEP_MAX_USES` (`0`: rule off).
   - **Anything else** → removed, such as an icon, a bullet or a running header.

A logo repeated on 200 pages goes, except copies that differ enough to be counted apart and are few enough to stay; a figure that appears twice does not reach the threshold at all. A header banner in a manual of 50 pages or fewer stays, with its caption, on each page: lower `PAGESPEAK_DECORATION_KEEP_MAX_USES` before converting such a document, or set it to `0`. On a folder already converted, the variable has no effect until [cleanup runs again](#re-running-just-this-stage).

With `decoration_hamming_distance` above 2, pictures that merely look alike are clustered too. A large one used at most 50 times is left alone, a small one with a description degrades to an italic caption, and one with nothing to preserve is left alone: a phash cannot tell two screens in one device frame, or two line drawings, from a repeat.

Because this runs inside cleanup, refs extracted from PDFs are still alt-less at this point (the vision pass captions them four phases later — normalize, repair and structure sit in between), so a repeat in a PDF leaves no text. For the same reason `cleanup="aggressive"`, which drops image lines without alt text, also drops a picture this pass kept ([cleanup.md](cleanup.md#what-aggressive-adds), step 10).

## When it runs

- **Always**, whenever the document has extracted images and an `output_dir`. Set `decoration_threshold=0` to disable; the layout backend defaults to 0, since its reader leaves page furniture out itself ([layout-backend.md](layout-backend.md)).
- Tunables: `decoration_threshold` (cluster-size cutoff; `0` = off), `decoration_hamming_distance` (near-duplicate grouping width), on `convert` as `--decoration-threshold` and `--decoration-hamming-distance`; both are recorded in `.pagespeak-run.json` and inherited by a re-run.

## Inputs

The post-frontmatter markdown plus `images/` (the phash source).

## Outputs

No structural file of its own — the stripped markdown flows into `<stem>.cleaned.md` (owned by the [cleanup](pipeline-cleanup.md) stage). Detection is recomputed in-memory each run; it persists no cache file of its own.

## Position

cleanup (frontmatter) → **decorations** → cleanup (line transforms) → normalize → …

## Re-running just this stage

`--rerun-from decorations` / `pagespeak invalidate <outdir> decorations` busts the downstream structural checkpoints, then re-detects decorations (in-memory — there is no decoration cache file to clear). The exact cascade (which files are deleted vs. self-invalidated) is defined by the stage registry and documented in [caching.md](caching.md).

**A folder converted before 0.32.0 lacks large repeated pictures it would now keep**, and one converted before 0.30.0 also lacks the texts its repeated pictures now leave. A plain re-run reuses the saved `<stem>.cleaned.md`, so run cleanup again:

```bash
pagespeak convert <folder> --from cleanup
```

Headings can change too: one that held only a removed picture comes back with it. Where a model sets the heading levels, that model may be asked again, also when the run stops before the captions.

Every picture in the text that has no saved caption is captioned, one call each, also in a folder converted with `--no-diagrams`. To see how many that is first, stop before the captions and count them:

```bash
pagespeak convert <folder> --from cleanup --stop-after structure
pagespeak pictures <folder>
```

With `--vision-cache-only` such a picture reads its source text, and [`verify`](verify.md) fails a document over one with no source text either. The whole folder is cleaned by today's rules, so headings edited with `pagespeak scalpel` need `pagespeak scalpel replay` afterwards.

## Deep dive

- [caching.md](caching.md) — cache topology and the rerun cascade
- [architecture.md](architecture.md) — phash helpers (`utils/_phash.py`) and where the strip happens
