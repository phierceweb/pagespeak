# Stage: decorations

Handles repeated page-furniture images — running page headers, footer logos, watermarks — that Marker extracts once per page. Only a provable repeat is removed, and inside a sentence it leaves its text behind; anything merely similar is preserved, in one form or another. A separate rerun stage, but it executes inside the cleanup stage, before the per-line transforms.

## What it does

1. Computes a perceptual hash (phash) for every extracted image.
2. Clusters near-duplicate phashes by Hamming distance (`decoration_hamming_distance`, default 12).
3. A cluster whose size meets `decoration_threshold` (default 5) is treated as decoration. What happens to each ref depends on how sure the match is:
   - **Near-exact duplicate** (`EXACT_DUPLICATE_HAMMING_DISTANCE`, 2) → the picture is removed: it is the same image again. Where it stands in a sentence or a table row with words in it, its source text stays in its place, in italics: a help site that saves a new file for every use of a button reads "Tap _the Add button_, then tap Done". The text stays when it describes the picture or is a number alone (a callout in a parts table); a text that names nothing, such as a filler label ("User-added image"), a file name or a mark, leaves nothing, and so does any repeat that shares its line only with other pictures, digits or marks.
   - **Merely similar, large, and used at most twice under its own description** → left alone. A picture at least 200×200 pixels that the text uses once or twice is content: on a help site every screenshot sits in the same device frame, so distinct screens hash alike. Uses count every ref to any near-exact copy (a ref's file name is read decoded, query and fragment dropped), so one picture saved as a file per page is used once per page. A description that as many refs in the picture's own look-alike group share as the threshold names (case and spacing aside) labels furniture whatever the copies' distance, and those refs degrade to their caption; a filler label ("User-added image", a file name, a bare figure number) does not count. Tunable with `PAGESPEAK_DECORATION_KEEP_MIN_PX` (`0`: any size) and `PAGESPEAK_DECORATION_KEEP_MAX_USES` (`0`: rule off).
   - **Merely similar, with a real description** → the ref degrades to an italic caption, the same treatment a dangling ref gets. The description survives even when the cluster was wrong. A synthesised alt that is just the image's filename does not count as a description.
   - **Merely similar, with nothing to preserve** → left alone. Deleting it would destroy content on a guess.

A logo that appears on every one of 200 pages is the same image 200 times, so it clears the near-exact gate and all 200 refs go (one that shares its line with words leaves its text there); a figure that appears twice does not reach the threshold at all.

A phash cannot distinguish repeated furniture from a figure the document legitimately reuses, and it is least reliable on schematic line art and text-on-white — exactly the images worth keeping. The split above is why a wrong call costs a rendered image rather than the content.

Because this runs inside cleanup, refs extracted from PDFs are still alt-less at this point (the vision pass captions them four phases later — normalize, repair and structure sit in between), so a repeat in a PDF leaves no text. On the PDF path the near-exact gate, not `decoration_hamming_distance`, is what decides removal.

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

**A folder converted before 0.30.0 lacks the texts its repeated pictures now leave.** A plain re-run reuses the saved `<stem>.cleaned.md`, so run cleanup again to get them, with the captions already saved:

```bash
pagespeak convert <folder> --from cleanup --vision-cache-only
```

The whole folder is then cleaned by today's rules: look-alike pictures an older version kept in the text can become captions, a picture with no saved caption reads its source text, and headings edited with `pagespeak scalpel` need `pagespeak scalpel replay` afterwards. `--vision-cache-only` covers captions only: where a model sets the heading levels, it is asked again when cleanup changes a heading.

## Deep dive

- [caching.md](caching.md) — cache topology and the rerun cascade
- [architecture.md](architecture.md) — phash helpers (`utils/_phash.py`) and where the strip happens
