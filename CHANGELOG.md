# Changelog

Notable changes to pagespeak, newest first. The project is pre-1.0 — pin to a tagged release; `main` is the development line.

## 0.32.0

### Changed
- **A large picture that repeats stays in the text.** Five or more copies of one picture count as page furniture and are removed; a manual's wiring diagrams, menu paths and number lines went with the logos. A picture whose longer side is at least 200 pixels now stays unless the text uses it more than 50 times. Repeated icons and bullets still go, and a repeat in a sentence, large or not, still leaves only its name there. A header banner in a short manual, or a logo whose copies differ from page to page, can stay too: `PAGESPEAK_DECORATION_KEEP_MAX_USES` (default `50`, was `2`) sets the limit, and `0` removes every repeat.
- **Pictures that only look alike are no longer grouped.** `--decoration-hamming-distance` defaults to `2`, near-identical copies; it was `12`, which turned similar screenshots and drawings into their descriptions. A folder whose run record names a distance keeps it.

A folder converted before this version keeps its text until cleanup runs again: `pagespeak convert <folder> --from cleanup`, which asks for a caption for each picture in the text that has none saved. Headings can change as well: one that held only a removed picture comes back with it, and where a model sets the heading levels, it may be asked again. See [docs/pipeline-decorations.md](docs/pipeline-decorations.md#re-running-just-this-stage).

## 0.31.0

### Fixed
- **A web page's powers keep their mark**: 10⁵ reads `10^5`, no longer `105`. A number written in another base reads `4_6`. Most text such as `cm3`, `Ca2+`, `H2O` and `1st` stays as it was.
- **A web page's table cell that covers several rows is written in each of them.** The rows under it came out one column to the left. A cell at the right edge, such as a note beside the whole table, can be written once, in the first of its rows.
- **A web page's lettered list (`<ol type="a">`) keeps its letters**: `* b) mitosis`. It came out numbered.

To get these in a converted folder, read its page again: `pagespeak convert <page> -o <folder> --rerun-from ingest --vision-cache-only`, with the page the folder was made from. It fetches the pictures again and takes the captions it can from the folder's `.vision-cache/`; any other picture keeps the page's own text. See [docs/format-support.md](docs/format-support.md#html).

## 0.30.0

### Changed
- **A small picture in a sentence reads the name the document gives it there, then its caption.** A picture has one saved caption, so a folder icon captioned "the Move button: a small folder icon." read that way where the document calls it the Archive button; that use now reads "the Archive button: a small folder icon." It applies to a picture at most 200 pixels wide and tall whose source text is a name. A picture with a saved caption is not captioned again: on a converted folder, `pagespeak convert <folder> --from vision --vision-cache-only` writes the new texts from the saved captions. A picture with none, such as an SVG captioned before 0.29.0, is captioned by a plain run and keeps its source text with `--vision-cache-only`. `PAGESPEAK_ICON_MAX_PX` sets the size, and `0` writes the saved caption everywhere as before. `result.diagrams[].caption` holds the saved caption, so it can differ from the text. See [docs/diagrams.md](docs/diagrams.md#the-sources-own-name-for-a-small-picture).
- Requires pw-core 1.4 and pw-foundation 1.3. Calls to Claude Opus 5.6 are priced at its current rate and Sonnet 5.6's cached input at half of what it was. `OPENROUTER_DATA_COLLECTION=deny` keeps OpenRouter calls away from providers that may keep the data.

### Fixed
- **Cleanup keeps the text of a repeated picture that stands in a sentence**, in italics: "Tap _the Add button_, then tap Done". On a site that saves a new file for every use of a button, five or more copies count as page furniture, and the button's name was deleted with its picture. A callout number in a parts table stays too. A folder converted before this version reuses its saved cleaned text, so run `pagespeak convert <folder> --from cleanup --vision-cache-only` to get the texts; that cleans the whole folder by today's rules, which can turn look-alike pictures an older version kept into captions. See [docs/pipeline-decorations.md](docs/pipeline-decorations.md#re-running-just-this-stage).
- **A crash no longer prints local variables**, which can hold an API key. With typer older than 0.23 the crash screen listed them.
- `convert` prints a setting the framework refuses, such as a mistyped `OPENROUTER_DATA_COLLECTION`, as one `Error:` line.

## 0.29.0

### Changed
- **Heading levels on the paid backends use Claude's 5.6 models.** The router file gives the Anthropic API Sonnet 5.6 for `llm` and Opus 5.6 for `llm_full` and `llm_dehead`; it gives OpenRouter Opus 5.6 for the last two. A document levelled there with the earlier models is asked again the next time its normalize phase runs. Opus 5.6 needs 30-day data retention on the Anthropic API: an organization under zero data retention sets `claude-opus-5-5` in its router file, under `heading_normalize_full` and `heading_normalize_dehead`. See [docs/normalize-headings.md](docs/normalize-headings.md#model-selection-llm-mode-only).
- **Claude Code captions pictures with Sonnet**; it was Haiku. Captions already saved are used as before. `--vision-model haiku`, or `haiku` in your own router file, keeps Haiku.
- **`verify` fails a document where a picture shows a failed caption call's words in place of a caption**, `Image at <file> (extraction failed).` or `(description unavailable).`, so `deliver` refuses it. The finding says what is saved for the picture; [docs/verify.md](docs/verify.md#a-picture-whose-caption-call-failed) has what to run. `deliver` checks a document again after a saved caption file changes.
- **The `pdf` and `pdf-docling` extras take Docling below 2.158.** On the PDFs measured, later releases put more sections under the wrong heading.
- Requires pw-core 1.3 and pw-foundation 1.2.

### Fixed
- **An SVG's caption is saved like any other picture's**, so a later run does not ask for it again and `--vision-cache-only` keeps it. A document captioned before this version has no saved SVG captions: its next run with captions on asks for them again, and `--vision-cache-only` before that leaves its SVGs with their source text. Caption SVGs with Claude Code: the Anthropic API and OpenRouter accept PNG, JPEG, GIF and WebP only. `verify`, `pagespeak pictures` and the web console look the caption up too; `verify` fails a document over an SVG with no caption and no describing text, where it noted that it could not read the picture. See [docs/caching.md](docs/caching.md#why-content-keyed-caches-survive-the-cascade).
- **`convict add` finds a section file typed in its working folder by its delivered copy.** With `--expected conversions/out/<doc>/sections/...` the rank is the place of the file at the same path under `conversions/delivery/<doc>/` when no result is the typed file itself. It was recorded as not returned.
- **`convict list --doc <name>` says when no record has that name** and prints the names on record. It printed `0 open` alone.
- **`scalpel --conviction <id>` names the record it closes**, by its query and document, and adds a `note:` line when the record's document is not the name of the folder edited. It printed the id alone.
- **`scalpel`'s closing line counts every heading rewritten.** With `--subtree` it counted the picked headings only.
- **`scalpel promote` and `demote` with `--all --subtree` move each heading once.** A heading with the text under another heading with the text was moved more than once, or the command was refused over a later move.
- **`scalpel dehead` can refuse the heading that ends a table of contents**, when its text reads as a contents entry. The rebuild could take the plain line, and short lines under it, for contents and write its own list over them. `replay` can report a logged `dehead` of that heading as no longer matching. See [docs/scalpel.md](docs/scalpel.md#making-a-heading-a-plain-line).
- **`--vision-cache-only` starts no vision backend**, so the rebuild `scalpel` prints runs where the `claude` command is not installed and no API key is set. It stopped with `Claude Code CLI not found on PATH` on a document with a picture.

## 0.28.0

### Added
- **`pagespeak convict` records a search that did not return the section holding the answer.** `add` runs the query through `qmd query`, prints the results with the expected file's rank, and appends one record to `conversions/convictions.jsonl` (`--no-search` records without running qmd). `list` shows open records. `export-gold` writes the records as a `qmd bench` fixture and never overwrites a file. See [docs/convict.md](docs/convict.md).
- **`pagespeak scalpel` changes one heading by hand**: `promote` raises it, `demote` lowers it and `dehead` makes it a plain line. `scalpel` edits the document's `<stem>.structured.md` checkpoint, logs the edit in the document's folder, and prints the command that rebuilds the document from that checkpoint with no LLM call. `replay` makes the logged edits again after the checkpoint is written afresh. `--conviction <id>` closes a `convict` record with the edit. See [docs/scalpel.md](docs/scalpel.md).

### Changed
- The `--repair-tables` warnings that came from the logger `pagespeak.orchestrators._phases` come from `pagespeak.orchestrators._ingest_table_repair`.

## 0.27.0

### Changed
- **Docling is the default PDF reader, and it reads heading levels by default.** `pagespeak convert x.pdf`, `pagespeak ingest x.pdf` and `to_markdown("x.pdf")` do what `--pdf-backend docling --heading-hierarchy` did. `--pdf-backend marker` reads with Marker and `--no-heading-hierarchy` gives Docling's one flat level; Marker, tophat and layout ignore the heading flag. [docs/backends.md](docs/backends.md) says when to pick Marker.
- **A converted folder keeps its reader**: `convert` takes it from the folder's run record. `pagespeak ingest` and `to_markdown()` do not read the record, so name the reader (`--pdf-backend marker`, `pdf_backend="marker"`) when re-reading a folder that was read with Marker, and when running `convert --no-inherit` on one.
- **Install names**: `pagespeak[pdf]` installs Docling, Marker moves to `pagespeak[pdf-marker]`, and `pagespeak[pdf-docling]` stays as a second name for `pagespeak[pdf]`. An install that relied on `pagespeak[pdf]` for Marker now asks for `pagespeak[pdf-marker]`. `bin/setup --pdf` installs Docling and `bin/setup --marker` installs Marker.
- A PDF read with no Docling installed stops with a message naming both ways out (`pip install pagespeak[pdf]`, or `--pdf-backend marker`). It does not fall back to Marker.
- `--repair-tables` repairs Marker's tables only and runs when the PDF is read, so it needs the Marker reader (`--pdf-backend marker`). `convert <pdf> -o <out> --repair-tables` logs a warning and leaves the tables as they are when it reads the PDF with another reader or reuses the folder's earlier `raw.md`.
- A chunked ingest that refuses to resume chunks one other reader completed names the flag that resumes them.
- Web console: the PDF reader selector's default is Docling, and it offers Marker.
- Requires pw-core 1.2 and pw-foundation 1.1. Console tracebacks leave out each frame's local variables; `LOG_TRACEBACK_LOCALS=1` shows them. A remote picture keeps its remote link, with a warning, when the output's `images/` folder cannot be read.

### Added
- **`convert` takes provenance defaults from a pagespring manifest on a first conversion.** When the input file's folder holds a `manifest.json` with a `pagespring_version` key and the output folder has no run record, `--provenance` defaults on and `--source-label` defaults to the manifest's `title`. Typed flags win, an explicit `--preset` decides `--provenance`, `--no-inherit` turns it off, and nothing else is read from the manifest. See [docs/caching.md](docs/caching.md#first-conversion-defaults-from-a-pagespring-manifest).

## 0.26.0

### Fixed
- **`invalidate` and `convert --rerun-from` refuse a document name that matches none of the folder's checkpoints**, before deleting anything, and a name that is empty, `.`, `..` or holds a path separator. A mistyped `--source-stem`, a run record naming another file, or `convert <folder>/<stem>.raw.md -o <folder> --rerun-from <stage>` deleted `sections/` (and, at `ingest`, `images/`) and kept every checkpoint.
- **`deliver` reads a destination written with `..` as the folder it names**, so an existing delivery reached that way is emptied and refilled like any other. `deliver -o <delivery>/zz/..` delivered over the old files, left a stray `zz`, and stopped with a traceback when the delivery already held `images/` or `sections/`. A destination written with `..` that goes through a broken link is refused in one line, where it printed a traceback.
- **A remote picture whose local file name would pass 200 bytes is saved under a shortened name** (the name's start, ten characters of a hash of its URL, its extension). A name past the disk's limit stopped the conversion.
- **The source-PDF lookup matches a recorded file name letter for letter on Python 3.13 and later.** On a disk that ignores letter case it matched a file in another letter case or Unicode form there.

## 0.25.0

### Added
- **Cleanup rejoins a printed URL that a PDF link split** (`basic`): `h[ttps://example.com/x](https://example.com/x)` and `https://[example.](https://example.com/page)com/page` become `[<url>](<url>)` when the link's visible text and the characters touching it spell exactly its own target. A whole URL whose target took the sentence's punctuation (`[https://example.com](https://example.com.).`), other links, image refs, inline code and fenced code are left as they are, and so is a link when the character just before the text it would replace is `!` or `\`, when a `\` stands just before its `[`, when the characters it would take in after its `)` end in `!` or `\` and a `[` comes straight after them, or when the characters it would take into the link include `[`, `]`, `*` or `_`. A line holding two or more backticks in a row, or a backtick with no closing partner, gets no rejoin; an escaped backtick counts as a backtick. A fenced block inside a blockquote, a code block made by indenting four spaces, and the middle lines of an inline code span over three or more lines are not seen as code, so a link there may be rejoined. A conversion picks it up on `--from cleanup`. See `docs/cleanup.md`.

### Changed
- Requires `pw-core ~=1.1`. An OpenRouter call that times out while sending or awaiting its answer is not retried, a failed connection is retried, and `OPENROUTER_CONNECT_TIMEOUT_S` bounds connecting. Remote-image download leaves a ref remote when its URL runs past 2,048 characters after `://` or its alt text holds `[`, and an `<img>` tag remote when more than 2,048 characters stand between `<img` and `src=`.

### Fixed
- **`pagespeak invalidate` takes the document's name from the folder's `<stem>.raw.md`**, so it deletes that document's checkpoints when the run record names a checkpoint as its input. It took the name `<stem>.raw` from such a record, deleted `sections/` (and, at `ingest`, `images/`) and kept every checkpoint. A folder with a `<stem>.raw.md` and no run record is invalidated by that name. A folder with more than one `<stem>.raw.md` is refused, naming them; `--source-stem` picks one. A run record that is not a JSON object, or whose `input` is a number, a list, an object, `true` or `false`, is refused (exit 2, naming `--source-stem`) where `invalidate` stopped with a traceback.
- **`deliver` refuses a source holding a folder link that leads back into the source**, before anything is emptied or copied. Delivery followed such a link until the path grew too long, two of them could keep it copying for hours, and a link to a folder above the source delivered nested copies.
- **`deliver` checks the source and destination before it runs verify**, so a path refusal writes no verdict file and is reported even when a document would fail verify.
- **`deliver` matches the source's links against a destination that does not exist yet by place, not by spelling**: it makes the destination before checking them and removes the folders it made on a refusal. A link spelling that destination in another letter case or Unicode form was missed, and delivery copied the destination into itself.
- **`verify`, `repair-tables` and `audit --text-coverage` take a document's source PDF from its run record** ([docs/repair-tables.md](docs/repair-tables.md#finding-the-source-pdf) gives the rules). They could take a PDF whose name merely shared words with the document's, which can be another document's PDF. `repair-tables` changes nothing and exits 1 when the record confirms no PDF, and `audit --text-coverage` does not check a document that was not converted from a PDF. The source's SHA-256 is the `sha256` beside the file name in the record's `source_identity`, or, when that names no file, the `input_sha256` of its `input` unless that name ends in `.raw.md`, in lowercase: a checkpoint's `input_sha256` is the checkpoint's own and does not count. A document whose run record holds no SHA-256 of its source gets a file of the PDF name its record holds, unchecked, when there is one, and otherwise only `<stem>.pdf` directly in the input folder; for any other PDF, pass `--source` to `repair-tables` or `audit --text-coverage`, or run `verify --in-dir <the folder holding the PDF>`, which looks there by the same rules.

## 0.24.2

### Changed
- **Docling: `--force-ocr` asks for full-page OCR through `ocr_options.mode`** on Docling 2.116 or later, in place of the `force_full_page_ocr` flag Docling deprecated; an older Docling still gets the flag. The options Docling receives are the same.

### Fixed
- **`deliver` prints a refusal as one line and exits 1**, where it printed a Python traceback: a destination that is the source folder, holds it or sits inside it, and a file or a broken symlink at the destination. The web console's Deliver shows the same message.
- **`deliver` refuses a source holding a link that leads to the destination, into it or to a folder above it**, before anything is emptied or copied. It copied the destination into itself. A link to a destination that does not exist yet can be missed when it spells the path differently, in another letter case or Unicode form.
- **`convert <out-dir> --rerun-from ingest` refuses before deleting anything**: an output folder holds no source document to read again. It deleted the checkpoints, `images/` and `sections/`, then failed. Run `pagespeak convert <source> -o <out-dir> --rerun-from ingest`.
- `docs/backends.md`, `docs/choosing-defaults.md`: the `--heading-hierarchy` guidance is re-measured on Docling 2.115 and 2.155 and names the version each claim holds for: bare-integer numbering came out inverted on 2.115 and not on 2.155, and the sixth heading tier stays distinct only with docling-core before 2.103.1.

## 0.24.1

### Changed
- **`deliver` refills an existing destination in place**: a destination folder, or a symlink to one, is emptied and refilled instead of deleted and recreated, so a destination that is a link keeps pointing at the fresh copy. A link inside the destination is removed with the rest of its contents; the folder it pointed at is left alone. A broken symlink or a file at the destination is refused. A delivery that stops partway leaves the destination incomplete.

### Fixed
- **`verify` no longer stops with an error where a source map's body band does not fit a page** (pages cropped differently from one another, or a layout profile's `head_y` above a page's top edge). `picture_coverage` holds the band to each page's own box, and treats nothing as running head or foot on a page the band does not overlap.
- **`deliver` refuses a destination that is the source folder, holds it or sits inside it when the two are spelled differently** (another letter case on a case-insensitive disk), as it does when they are spelled alike.
- **`--workers > 1` is refused for `--pdf-backend tophat`**, as it is for `layout`; nothing is written into the output folder.
- **Docling: a key Docling drops from a nested `--pdf-backend-kwargs` option (`ocr_options`, `heading_hierarchy_options`, …) is logged** (`docling_unknown_pipeline_option key='ocr_options.<key>'`), as an unknown top-level key is; a key inside an `engine_options` block is not checked. The key is still ignored.
- **Cleanup no longer takes a line with no space after its `#` marks for a heading** (`#!/usr/bin/python`, `#define`, a hashtag, and equally `#1 Title` or `##Title`): it stays text.
- `docs/backends.md`: the `ocr_options.bitmap_area_threshold` speed recipe is marked as Docling 2.109–2.115 only; Docling 2.116 removed the option.

## 0.24.0

### Added
- **`--pdf-backend layout`**: reads a single-column PDF book from its text layer through a per-document profile (`<source>.layout.yaml` beside the PDF, or `{"profile": …}` in `--pdf-backend-kwargs`): fonts mapped to heading levels, ruled tables read from their grid, figures matched to their captions with their labels, page furniture dropped, picture crops cut per figure and per table row. The profile is read strictly: an unknown key, a value of the wrong type, or a body or heading face the book never uses stops the build with the field named, and a profile edit rebuilds on the next `convert` of the PDF that runs ingest. Its headings are authored, so the split nests by its heading levels and heuristic heading normalize leaves them alone; cleanup and decorations are off by default (an explicit `--cleanup` or `--decoration-threshold` runs them); it writes the source map `pagespeak verify` checks against; it reads the whole book in one pass, so `--page-range`, `--max-pages` and `--workers > 1` are refused. It does not read text columns, a paragraph running over a page break, or running footers yet. Install with `pagespeak[layout]` (pypdfium2). See `docs/layout-backend.md`.

## 0.23.0

### Changed
- **Split: a document whose headings are all the author's (HTML) nests sections by heading level**; a leading number stays in the title verbatim (no added period, no number folders, no `section_number`), and `Chapter N` headings keep the word `Chapter`. Existing conversions change on a re-split (`--from split`) when their ingest recorded the claim; older ones need converting again from the source (`pagespeak convert <source> -o <out> --rerun-from ingest`). Other documents split as before. `split_into_sections` takes `authored_levels=` (default off).
- **Heading normalize's `heuristic` mode leaves a document whose headings are all the author's (HTML) unchanged**, so the split above nests by the author's levels with the default heuristic normalize on (`--preset rag-default` / `textbook`, or `--normalize-headings`). A conversion made with normalize on picks this up on `--from normalize`. `gather_normalize_levels` takes `authored_levels=` (default off).
- `convert --nested-split` help describes the nesting as following the heading hierarchy.

## 0.22.0

### Added
- **`pagespeak pictures`**: settle a converted document's pictures before paying for captions. Prints how many pictures the text uses and how many have a cached caption, each picture with no label or one that says nothing about it, and verify's `picture_coverage` and `printed_titles` checks; writes a contact sheet of every file in `images/` that vision may send to `.pagespeak-pictures.html` beside the master. Read-only apart from the sheet, $0, no LLM; never fails. See `docs/verify.md`.
- **`--decoration-threshold` and `--decoration-hamming-distance` on `convert`**: the decoration pass's two settings, which a run record already carried, can be set from the command line.
- **`--vision-all-images`** (`vision_all_images=True`): caption every file at the top of `images/` (no dot-files or folders), not only the pictures the text references; use it to fill the vision cache ahead of a cleanup re-run.

### Changed
- **Vision captions only the pictures the document's text references.** A file in `images/` that no image ref points at, such as a picture cleanup removed as page furniture, is no longer sent to the vision model; the run logs `vision_unreferenced_skipped` with the count, and `result.diagrams` holds the referenced pictures only. The web console counts every file in `images/`, including SVG and other pictures that are never cached and so are paid for on every run, as an upper bound that says "up to"; its image counts and the vision phase list the same files (no dot-files or folders). An image ref whose target is `%`-encoded or carries a query or fragment now gets its picture's caption and keeps its picture; a scheme-relative (`//host/…`) or upper-case `HTTP:` ref is treated as remote, never matched to a local file or turned into its caption.
- Requires `markitdown >=0.1.6,<0.2`: the HTML path uses its stream API and the charset its HTML reading picks.

### Fixed
- **Large pictures a document uses once or twice are no longer taken for page furniture.** A picture at least 200×200 pixels, used at most twice counting near-identical copies, stays in the text even when it looks like other pictures, unless as many refs in its look-alike group as the decoration threshold share its description, case and spacing aside (a filler label such as "User-added image" does not count): on help sites every screenshot shares the device frame, and distinct screens lost the picture and kept only their description. `PAGESPEAK_DECORATION_KEEP_MIN_PX` and `PAGESPEAK_DECORATION_KEEP_MAX_USES` tune it. Re-run from cleanup without new vision calls (`--from cleanup --vision-cache-only`) to apply it to an existing conversion; a picture with no perceptual hash, such as an SVG, has no cached caption and loses it on such a run.
- **HTML text that starts with `#` stays text.** A paragraph, line, list item or quote such as `<p># comment</p>` (the `#` typed, or written `&#35;`) converted to a heading, or, as a bare `#`, was dropped as an empty one; its `#` is now escaped (`\#`). Text inside code keeps its `#`. A page whose only top-level heading was such a line now gets its `<title>` as its H1. Re-ingest (`--rerun-from ingest`) to apply it to an existing conversion.
- **HTML pages in UTF-8 keep their letters outside ASCII.** A page that starts with a UTF-8 byte-order mark, or whose bytes are UTF-8 with few NUL bytes and no escape byte, is read as UTF-8; any other page is decoded exactly as MarkItDown decodes the file, as before, so a page in another charset keeps MarkItDown's guess. A page with MathML in another charset lost its letters, and a short UTF-8 page could be read in another charset. Re-ingest (`--rerun-from ingest`) to apply it to an existing conversion.
- **An installed pagespeak sends `llm_full` and `llm_dehead` heading normalize under `claude_code` up to 900,000 input tokens**, as a repo checkout does; the bundled model router had 800,000.

## 0.21.0

### Added
- **`pagespeak verify`**: checks each converted document as a whole and writes a PASS/FAIL verdict beside its master (`.pagespeak-verdict.md`, and `.pagespeak-verdict.json` for `deliver`); exits 1 when any document fails. Read-only apart from the verdict files; no LLM calls. It fails a document for a picture link to a missing file or to one `deliver` leaves behind, a picture the build cut that nothing shows, a picture with neither a vision caption nor an alt text that describes it, identical pictures sharing a caption that names only some of their figure or table numbers, and section files that lose, repeat or add master lines; it notes heading and table shape and captions that doubt their label, and compares the delivered copy with the build (`--no-delivery` skips that). See `docs/verify.md`.
- **Checks against the source PDF** in `verify`: printed figure and table titles that never arrive, repeat, sit out of page order or have no picture near them, and bookmarks no heading carries (notes). The PDF is found by its recorded name and SHA-256 under `--in-dir` (default: the `in` folder beside the document's `out` folder). With a build's source map (`.pagespeak-source-map.json`, written by `services._source_map.write_source_map()`; no build in this package writes one yet): every body line of the PDF of five words or more, consecutive lines still joined, ink no cut picture holds, a crop that cuts a drawing short, and a crop edge through a label. These checks need pypdfium2 (the `pdf`, `pdf-docling` or `tophat` extra); without it they report that they did not run.
- **Accept list** (`.pagespeak-accepted.json`): a finding read and found right, accepted by its key with a non-empty reason, no longer fails its document; a malformed list fails it.
- **`PAGESPEAK_VERIFY_MIN_DROPPED_INK`**: how much ink away from every picture `verify` calls dropped art.

### Fixed
- **Marker reads only the text inside each page's visible box.** A page cut from a two-page spread by its CropBox no longer carries the facing page's text, in its body or its tables (it ran into the page's own title where the two shared a line); a word the page's edge runs through goes whole to the page its middle is on, and a Chinese, Japanese or Korean character by its own middle. A page left with no text inside is OCRed. `--pdf-backend-kwargs '{"PdfProvider_clip_to_page_box": false}'` turns the clip off. Re-ingest (`--rerun-from ingest`) to apply it to an existing conversion; a chunked ingest begun before it does not resume (`ingest --force` starts it over).
- **`--help` names the extras an option needs** (`pagespeak[pdf-docling]`, `[tophat]`, `[docx-structured]`) instead of dropping them, and `ingest --force-ocr` has help text.
- **A Top Hat export with a figure converts under pypdfium2 5**, which a `pagespeak[tophat]` install without Marker gets; reading the figure failed the conversion.

### Changed
- **`deliver` refuses a document that fails `verify`**, naming each failing document's verdict file, and reuses a document's last verdict while nothing it depends on has changed. The web console's Deliver does the same, off the request loop, one delivery at a time. There is no flag to skip it: accept the finding instead. `deliver --in-dir` says where `verify` looks for source PDFs.
- **What `deliver` copies**: a folder's `sections/` and `images/` only beside its master `.md`, and no dot-files. A `sections/`, `images/` or `chunks/` folder given as the source is refused, as is a folder holding two master `.md` files; a source holding no document leaves the last delivery in place.
- **Paid backends route to current models**: vision to Claude Haiku 5.5 on `anthropic` and Gemini 3.8 Flash on `openrouter`; heading normalize to Claude Sonnet 5.5 (`llm`) and Claude Opus 5.5 (`llm_full`, `llm_dehead`) on `anthropic`, and to Gemini 3.8 Flash (`llm`) and Claude Opus 5.5 (`llm_full`, `llm_dehead`) on `openrouter`. With no router file the fallback is Claude Haiku 5.5. Heading-normalize answers are cached per model, so a document normalized on these backends under the old models is asked again; `claude_code` keeps its model aliases and its cache, and the vision cache is keyed by picture and reused.
- **The web console's paid-vision estimate** prices the model routed for the chosen backend, and shows no amount when nothing prices it.
- **`audit --text-coverage`** never takes a dot-file (a `verify` verdict) for a document's master.
- `pagespeak[pdf]` declares `pdftext`, and `[pdf]`, `[pdf-docling]` and `[tophat]` require pypdfium2 `>=4.30,<6`.
- Requires `pw-core ~=1.0`, which prices the Claude 5.x models: the paid-vision estimate shows an amount for them, and their calls' cost is recorded.
- **Accept lists written with a pre-release `verify`** may hold keys that no longer match: a label finding's key now names the labels the crop cuts, and a key part longer than 80 characters ends in a digest of the whole part. The verdict lists such keys as matching no finding; accept the finding again under its new key.

## 0.20.0

### Added
- **`pagespeak --version`** prints the installed version.
- **`--pdf-backend-kwargs` on `convert` and `ingest`**: PDF backend pipeline options as a JSON object. The kwargs, from the flag or `to_markdown(pdf_backend_kwargs=…)`, are recorded in `.pagespeak-run.json` (`resolved_flags` and `ingest_flags`) and inherited by a later `convert` into the same output dir, so `--rerun-from ingest` re-reads with them. Resuming from a `raw.md` read with other kwargs stops with an error. A value JSON cannot encode is recorded as its repr, without a memory address. The flag rejects `NaN`, an infinite number and a key given twice.
- **Heading normalize asks a long heading list in chunks.** A list longer than `PAGESPEAK_NORMALIZE_CHUNK_HEADINGS` (default 1,500) is asked in chunks, cut at a top-level heading where one is near, and the answers stitched. Each chunk after the first repeats the previous chunk's last headings (3 to 50): their answers are ignored, and they put the chunk's levels on the previous chunk's scale. In `llm` / `llm_full`, one chunk answering too few headings refuses the whole document; in every mode, so does a failed call for any chunk. A cached whole-list answer replays, refused or not; `--rerun-from normalize` clears it and asks again, in chunks.
- **`audit` check `lost_table_column`** (with `--text-coverage`): a one-column table, or one whose first column is empty on at least 85% of its rows, flagged when its stretch of the source page holds wording that reached the file nowhere.

### Fixed
- **Marker's repeated-text remover keeps the first copy of a text found nowhere else in the document.** A section title printed atop each page of its section stays above its content, as does a running header or footer with no other copy (kept once per document). Copies are matched as Marker matches them, so two titles a character apart count as one text. A text with another copy, and a page number, are dropped. `--pdf-backend-kwargs '{"IgnoreTextProcessor_keep_sole_copy": false}'` turns this off. Re-ingest (`--rerun-from ingest`) to apply it to an existing conversion.
- **`repair-tables` keeps Marker's table unless Docling's grid holds every token of it, as many times** (the whole table, not only the collapsed cell): words in any script, whole numbers with an attached sign or comparison (`7.4`, `-5`, `< 5`), and symbols (`✓`, `$`, `%`). Markup is not counted: HTML tags with quoted attributes, entities, the target of a link to a page anchor or URL, `_` / `*` emphasis, thousands separators, a LaTeX span's `$`, braces and formatting commands, and a few LaTeX symbols, which read as the symbol (`\times` is `×`). A word a hyphen split at a line break counts whole when Docling's grid has it whole. The outcome is `loses-words`, naming the missing tokens (logged as `table_repair_kept_marker`).
- **`repair-tables` keeps Marker's tables when Docling's table also holds at least half of a neighbouring Marker table's body**: Docling read the two as one. The outcome is `absorbs-table`.
- **`repair-tables` finds a split table whose key and value wrap together**: a parenthetical second key line beside a value that picks up mid-sentence.
- **A chunked ingest reports the pages of a chunk that did not finish, or whose markdown is gone**, as it does a failed chunk's (`PartialIngestError`, CLI exit 2); `raw.md` holds the rest.
- **Heading normalize ignores an answer for an index past the heading list**, and does not count it toward the coverage check.
- **A code comment shaped like a table-of-contents entry (`# Setup 12` inside a fenced block) keeps its `#`**, and a fenced comment does not count as the heading a TOC entry points at.

### Changed
- `pagespeak[pdf]` requires `marker-pdf>=1.10,<2` and declares `rapidfuzz`.

## 0.19.0

### Changed
- Requires `pw-foundation ~=1.0` and `pw-core ~=0.27.0`, the renamed and split `pf-core`.

## 0.18.0

### Fixed
- **Remote images whose URLs differ only in the query keep their own files.** A downloaded image was named from the URL path alone, so every image served from one endpoint (`…/servlet/image?id=…`) reused the first one's file and showed its picture. The name now carries a digest of the query. Two different URLs that still land on one name log `remote_image_name_collision`, and the reported image count counts files.
- **Raw `<script>` and `<style>` blocks are dropped in cleanup.** A markdown source carried them into the output, and cleanup turned a CSS rule such as `#banner{` into a heading. A `<pre>` or `<textarea>` block passes through cleanup as written.
- **Code that directly follows a table stays after it.** Cleanup wrote a fenced block that followed a table's last row, with no blank line between, above the table.
- **An image in a section's heading, or in its Subsections list, resolves from the section file.** Only the body's image links were re-pathed, so an image in a heading line pointed at `images/…` beside the section file.
- **A short section is no longer dropped from `sections/`.** The empty-section filter dropped any section with under 30 characters of body, so a one-line spec value or answer was missing from the split while the master kept it. It now drops only a heading with no text under it; page-anchor lines and `---` rules don't count as text. `--min-body-chars` defaults to 1.
- **A heading that starts with a number keeps it in its title in `sections/`.** `## 404 Handling` in a document numbered nowhere else became section 404 titled `Handling`, filed in its own `404/` folder with its heading rewritten `## 404. Handling`, and a sub-heading such as `### 404 ERRORS` went under the wrong parent. A leading integer with no dot is now a section number only when the document's numbering reaches it (a `404.1` heading, or a 403 or 405).
- **An empty heading is dropped instead of becoming a heading titled `#`.** Cleanup rewrote a heading with no text (`###`, as an empty `<h3>` converts) as `## #`, one level up, so the split started a section titled `#` and cut the document there. It now leaves only the paragraph break.
- **A code block missing its closing fence no longer flips every later block.** A fence with a language tag (`` ```bash ``) was read as the closer of the block above, so each block after it was read inside-out and the headings between them were treated as code by cleanup, heading repair and the splitter. A language-tagged fence now always opens a new block, and a fence inside a definition list (`:   ```` ) opens one. `audit`'s `unclosed_code_fence` names the line where such a block is read as ending.

### Changed
- **`--split-target-kb` is no longer inherited from a run record.** A re-run splits on the document's own headings unless the flag is passed again.
- **HTML headings are kept as the page states them.** No heading-demote pass runs on HTML input (prose-shaped titles, empty shells, recurring labels, TOC entries and the rest), nor the re-leveling of numbered headings by their dot count (`### 2.1 Practice Problems` stays inside `## 2.1`), and repair's numbered-depth lock, level-gap close and the structure phase's re-leveling stand down, as on the python-docx reader's output; only the table-row syntax fix still applies. A long, question-shaped title such as `Why Does My Session End Every Few Minutes?` stopped being a heading, and its section merged into the one before. `IngestResult.authored_headings` carries the claim. Recorded at ingest: re-ingest (`--rerun-from ingest`) to apply it to an existing conversion.
- Requires `pf-core ~=0.26.0`.

## 0.17.0

### Added
- **Word section numbers on numbered headings** (python-docx backend): a heading numbered through its style keeps the number Word shows for it (`### 2.1.3. Installation`), in the level's format (`1.1.`, `II.`, `b)`, legal numbering, start overrides, Word list styles), counted the way Word counts: an empty numbered heading or a numbered table cell still takes a number, lists built on one definition share a count, and a level not yet used shows one below its start (`0.1`, `1.0.1`). The split's `section_number` and breadcrumbs carry it. New modules `backends/_docx_numbering.py` and `backends/_docx_numpr.py`.

### Fixed
- **A nested numbered list in a document with no headings stays a list.** Cleanup rebuilt it as a Word outline, so each step became a body-less heading that the split dropped from `sections/`. The outline rebuild now needs the bullet marker stack (`* + 1.`) that MarkItDown, Pandoc and Docling write for a Word multilevel list; a Word outline without it gets headings from `--docx-backend python-docx --docx-outline-heading-depth N`.
- **A bullet whose text starts with a number no longer turns a document's numbered lists into headings.** One such bullet (`* 3. Setup`) passed for that marker stack, so cleanup rebuilt every nested numbered list in the document as headings and the split dropped the steps from `sections/`. A stack now counts only on an item numbered 1, where MarkItDown puts it, and the rebuild needs more of those than of other stacked items.
- **A document with no headings reaches `sections/`.** It split into nothing; it now lands whole in one `Front Matter` section, like any text before a first heading.
- **An escaped pipe (`\|`) in a table cell stays in its cell.** Cleanup split the cell on it, adding a column and leaving a stray `\`. The `audit` table checks and `repair-tables` read cells the same way and are fixed with it.
- **A Word heading numbered through its style stays a heading** (python-docx backend). Numbered-heading templates (`1.`, `1.1.`, `1.1.1.`) link `Heading 1`–`3` to a multilevel list on the style; since 0.13.0 those paragraphs converted to list items, so the document lost its chapter spine. A `Heading N` paragraph now takes its level from the style unless it is numbered on a list of its own; numbering that continues its style's list (Set Numbering Value, Restart Numbering) keeps it a heading.
- **A Word paragraph with its numbering switched off is no longer a list item** (python-docx backend). Word writes `numId` 0 on a paragraph, or on a style such as `TOC Heading`, to turn its numbering off; the reader read it as a list, so an unnumbered heading such as a document's `Table of Contents` became a `1.` item and empty ones left bare `1.` lines.
- **A paragraph's list and level inherit separately** (python-docx backend). A paragraph that sets only a level keeps its style's list at that level, and one that names only a list takes its style's level; the reader ignored a paragraph's numbering unless it set both. A list style deep in a `basedOn` chain is no longer sometimes missed, which folded its items into the one before.
- **A list defined through a Word list style keeps its format** (python-docx backend). A `w:numStyleLink` list read as numbered whatever its format, so its bullets became `1.` items.
- **Underscores survive in DOCX headings** (python-docx backend). The heading emphasis strip removed every `_`, so `MAX_RETRY_COUNT` read `MAXRETRYCOUNT` and fill-in blanks vanished. The reader marks emphasis with `*` only.

### Changed
- Requires `pf-core ~=0.25.0`.

## 0.16.1

### Security
- **Images are decoded only when they are PNG, JPEG, GIF, BMP, TIFF or WebP.** pagespeak requires pf-core 0.24.1, whose `compute_phash` judges an image by its content and refuses anything else before Pillow decodes it, so a crafted image in a document no longer reaches the PSD, FITS, McIdas or JPEG 2000 decoders of the `pdf` extra's Pillow 10.4. Deduplication skips a refused image and the vision pass cannot cache it, so each vision run sends it again. Images the PDF backends extract are re-encoded to PNG or JPEG and are unaffected.

## 0.16.0

### Added
- **`pagespeak ingest` writes its settings into `.pagespeak-run.json`**, merged into an existing record. `convert <out_dir>` inherits them and carries the source identity forward. The settings that produced `raw.md` sit in an `ingest_flags` block that only a run writing `raw.md` changes; every other run keeps it and records its values as its ingest settings.
- **`audit` flags extraction damage a backend leaves at exit 0.** `collapsed_code_blocks` (every fenced code block in the document is one line), `unclosed_code_fence` (a fence never closed, so the rest of the file renders as code) and `formula_glyph_codes` (math emitted as `n01`-style glyph codes) read the master file. `--text-coverage` compares each document with its source PDF's text layer — the share of the PDF's distinct words that reached `raw.md`, flagged below `PAGESPEAK_AUDIT_MIN_TEXT_COVERAGE_PCT` (default 90) with the pages whose words mostly never arrived. It takes document folders; the source is `--source <pdf>` for one document's folder, or auto-located in `--in-dir`. A source that cannot be read as a PDF is reported as a warning.
- **Web console request guards.** A request whose `Host` is not loopback, the bind host or listed in `PAGESPEAK_WEB_ALLOWED_HOSTS` gets a 403 (DNS rebinding). A write a browser marks as cross-site (`Sec-Fetch-Site`, or an `Origin` other than the host) gets a 403, so a page on another site cannot queue a conversion. A body over `PAGESPEAK_WEB_MAX_UPLOAD_BYTES` (default 512 MiB) gets a 413, counted as it arrives when the request has no `Content-Length`. Host names match case-insensitively. Binding beyond loopback logs `web_console_exposed` at startup.
- **The web console's preview no longer runs document scripts.** Every page carries a nonce-based Content-Security-Policy: `<script>` tags, inline event handlers, `javascript:` links, frames and remote images in a converted document stay inert. Responses also send `X-Content-Type-Options: nosniff`, and error text echoed into console fragments is HTML-escaped.
- **Zip-based inputs are read under a decompressed-size cap.** Office and EPUB media and Canvas `.imscc` exports stop with an error past `PAGESPEAK_MAX_ARCHIVE_BYTES` (default 1 GiB), counted as bytes inflate. Media members stream to disk instead of being read whole into memory. A Canvas export is unpacked member by member: a member path outside the extraction folder is refused, symlink members are skipped, and a refused archive leaves no temp folder.

### Changed
- **Relicensed to Apache-2.0** (was MIT). Releases through 0.15.0 stay under MIT; the change applies from this release forward.
- A `NOTICE` file names the copyright holder and ships in the package beside `LICENSE`. Building the package needs `setuptools>=77`.
- **`pagespeak[pdf]` requires `marker-pdf<2`**, and the Marker backend refuses a 2.x install at run time with an `ImportError`. Under pagespeak, Marker 2.0 converted only a document's first pages and exited 0.
- Publishing a release now waits for the lint, type, structure and test gates, and fails when the tag does not match the package version.
- Backend guidance corrected across the README, docs, CLI help and web console. Docling without `--heading-hierarchy` puts every heading at one level (not two); with it, levels come from the PDF's bookmarks, numbering and font style. Docling is faster than Marker on CPU, collapses multi-line code blocks to one line, and emits formulas as glyph codes unless `do_formula_enrichment` is set. `llm_full` can remove a false heading, not only re-level it. The README no longer says the split has no size limit (`--split-target-kb`). `choosing-defaults.md` gains a Docling `--heading-hierarchy` recipe for PDFs with a bookmark outline.
- **A heading-normalize response that covers too few headings is not applied.** In `llm` / `llm_full`, a response levelling fewer than `PAGESPEAK_NORMALIZE_MIN_COVERAGE_PCT` of the headings leaves every heading at its extracted level and logs `heading_normalize_low_coverage`. A drop the guards refuse counts as answered. The refused response stays cached: the warning says `source=cache` when a later run replays it and names `--rerun-from normalize`, which asks again.
- A heading whose text opens with `|` is demoted back to its table row in cleanup (`cleanup_demoted_table_row_headings`), outline documents included.
- The splitter logs each section it drops for an empty body by title (`split_empty_section_dropped`).
- `vision-audit` reports how many captioned figures it skipped and says when nothing could be assessed. Word's `Description automatically generated` alt suffix no longer counts as a subject.
- Every document the pipeline writes — stage checkpoints, per-chunk `raw.md`, the master `.md` — is written atomically.
- The `claude_code` vision backend passes `--tools Read`, so the model can open the image under pf-core 0.23, which loads no tools unless named.
- CI resolves every extra together (`pip install --dry-run`) on each push and before publishing, so a dependency conflict in any extra fails the build.
- `bin/setup` keeps a venv with marker-pdf on Pillow 12.3, over Marker's `<11` pin.

### Fixed
- **A `--workers N` conversion recorded the default backend.** The run record said `pdf_backend=marker, heading_hierarchy=false` whatever ran, so the next inheriting `--rerun-from ingest` switched engines.
- **Resuming from `<stem>.raw.md` ignored the ingest settings.** A run asking for another backend, page range or OCR mode — or the whole document after a `--max-pages` trial — got the earlier run's content at exit 0. When the run record says the checkpoint was ingested differently, the run now stops with an error naming each difference. The ingest phase stamps its settings into the record as soon as `raw.md` is written, so a run that fails later still leaves a matching record. An older record written by a run over the output dir holds default settings, so only what ingest left behind is compared there: each chunk's backend and the Docling outline marker.
- **A changed chunk plan duplicated pages.** A `--max-pages` trial or another `--chunk-pages` followed by a full chunked ingest into the same directory concatenated the overlapping chunks. Completed chunks outside the current plan are shelved (`chunk_plan_changed`): kept out of `raw.md` and `images/`, and restored when a later plan uses the same pages instead of reading them again.
- **`pagespeak ingest --max-pages` without `--workers` converted the whole document.** It now converts the first N pages on the single-process path too, and is refused where it cannot apply: a non-PDF source, the `tophat` backend, or alongside `page_range`.
- **A chunked resume reused chunks read with other settings.** Each chunk records the backend, `force_ocr`, backend kwargs and (under Docling) `heading_hierarchy` it was read with; resuming with different ones stops with an error naming each difference.
- `--normalize-headings-backend` did not reach `llm_dehead`, and the `llm_dehead` payload gate read `llm_full`'s `max_input_tokens`.
- Mermaid fences in split section files kept the master's `pagespeak-image="images/…"` path, which dangled from `sections/`. It is rewritten relative to the section file.
- The web console's cost gate counted cached images as free for a `rerun_from=vision` job, which deletes the cache before it runs.
- `--vision-model` help said the flag was ignored under `claude_code`; the `qti` preset row showed the generic split as on; `.env.example` lacked the `llm_dehead` backend and the model-router / prompt-override variables.
- The web console's `docling` PDF-reader choice submitted its label text instead of the backend name, so the job failed on an invalid backend. It now runs Docling with `--heading-hierarchy`, and choosing another reader for a document already read reads it again (`--rerun-from ingest`); with workers above 1 the change is refused with a message.
- **A console upload could write through a staged symlink** in `conversions/in/`, overwriting the file it pointed to. An upload is now refused when that name is a symlink or folder, refused when it is not a plain file name, and swapped in only once complete.
- **Marker left Pillow's decompression-bomb limit off for the rest of the process.** It is lifted only while Marker renders pages and restored afterwards, so later image reads in the same run, directory batch or console worker are checked again.
- **`pagespeak[pdf]` failed to install** (`ResolutionImpossible`): marker-pdf requires Pillow below 11, and pf-core's `image-phash` extra requires 12.3 or later. ImageHash and Pillow are now direct dependencies (`Pillow>=10.4`) instead of that extra, so the `pdf` extra installs Pillow 10.4 — see SECURITY.md for what that means for untrusted documents.

## 0.15.0

### Added
- **`audit` check `broken_image_ref`** (error). Flags an image ref whose alt breaks it, so `parse_image_refs` reads nothing. Nothing else could report it: an unparsed ref is skipped by every later pass, and `dangling_image_ref` is parser-gated, so it cannot see one either. Fires only where collapsing whitespace would repair the ref, so `!` before a bracket in code and CommonMark shortcut reference images stay clean; fence- and inline-code-aware.
- **`--min-body-chars` on `convert`.** Sets the split's minimum section body size (default 30, `DEFAULT_MIN_BODY_CHARS`). `0` keeps every section, heading-only ones included — for a document whose empty headings are placeholders to fill in later. The value was already accepted by `to_markdown` and inherited from the run record, but had no flag.
- **Heading-normalize reports short LLM responses.** The `llm` and `llm_full` modes log `heading_normalize_low_coverage` when a response levels fewer than `PAGESPEAK_NORMALIZE_MIN_COVERAGE_PCT` (default 90) of the headings it was given; un-covered headings keep their extracted level. Not applied to `llm_dehead`, where an absent verdict means KEEP.
- **Vision responses are validated and recorded.** A registered validator pipeline writes one signal per vision call to `llm_run_validations` (empty caption; `is_diagram` set with no mermaid). Observability only — the emitted markdown is unchanged.
- `invoke_agent` returns `AgentResult(content, run_id, usage)`, carrying `finish_reason` through to callers.

### Fixed
- **A shorter fence no longer closes a longer one.** `fence_flags` compared only the delimiter character, so a ``` inside a ```` block ended it and the sample leaked out as prose to every fence-aware pass — `check_html_fragment`, `check_html_entity`, `check_shattered_emphasis`, `check_duplicate_heading`, `broken_image_ref`, and the TOC / `transform_outside_fences` passes. CommonMark's rule (the closer must match the character and be at least as long) is now applied. Affects documents that show fenced markdown by wrapping it in a longer fence. A fence left unclosed at end of file now logs `fence_unclosed_at_eof` with the opener's line and how many lines it renders inert — under the old leniency a shorter delimiter would accidentally have terminated it.
- **An image target may contain balanced parentheses.** `_scan_destination` stopped at the first `)`, so `![Fig](images/fig_(1).png)` parsed to the target `images/fig_(1` and leaked `).png)` into prose — it still parsed, so no check reported the corruption. Backslash-escaped parens are not counted; angle-wrapped targets are unaffected.
- **Multi-line image alt no longer voids the ref.** Word writes auto-generated alt as `<subject>` + blank line + `Description automatically generated`. The blank line ends the alt scan in `parse_image_refs`, so the ref parsed as nothing and every later pass skipped the image — including the vision pass, which still made (and paid for) the LLM call, then had no ref to inject its caption and mermaid into. Alt is flattened to one line at both sites that construct a ref: the structure-faithful DOCX backend, and `utils/_html.py` (reached by Canvas QTI stems and by the cleanup phase's embedded-`<img>` conversion, so it affected every backend). New `utils/_alt.flatten_alt`; the parser is unchanged.
- `--rerun-from`, `--from` / `--stop-after`, and the `to_markdown` docstring all omitted the `repair` and `structure` stages.
- `--normalize-headings-model` help named a hardcoded default that the model router overrides; the text is now derived from the router, naming each mode's actual model.

### Changed
- **Heading-normalize `max_input_tokens` on `claude_code` raised 800K → 900K** for `heading_normalize_full` and `heading_normalize_dehead`, matching the openrouter entries for the same Opus model. Documents between the two figures now keep their body anchors instead of falling back to headings-only.
- Requires `pf-core ~=0.22.0`.

## 0.14.0

### Changed
- **Python 3.12 is now the minimum.** 3.11 is dropped; `pf-core` 0.20 requires 3.12.
- **Image-ref parsing is linear inside a blank-line-free block.** Each ref scanned ahead to the end of its paragraph; in a table with an image per row there is no blank line to stop at, so a 2,000-row table took ~4.3s. Now ~6ms.
- **Decoration detection hashes each image once**, clustering the same hashes at both radii instead of re-reading and re-decoding every image for the second one.
- **`anthropic` is capped below 1.0** — that release removed `temperature` / `top_p` / `top_k` from `messages.create()`, which pf-core's client sends by default.

### Fixed
- **Decoration stripping no longer deletes content figures.** The phash-clustering pass removed every ref in a cluster, so distinct figures that share a fingerprint — schematic line art, equations rendered as text on white — were deleted alongside real page furniture. Removal is now gated on the image being a near-exact duplicate (`EXACT_DUPLICATE_HAMMING_DISTANCE`); a merely-similar ref keeps its description as an italic caption, or is left alone when it has none. `DEFAULT_PHASH_HAMMING_DISTANCE` is unchanged. The pass runs inside cleanup, where PDF refs are still alt-less, so on the PDF path the near-exact gate is what decides removal. To recover figures a previous conversion deleted: `pagespeak convert <outdir> --from cleanup --vision-cache-only` (rebuilds from the untouched `raw.md`, no LLM call). See [docs/pipeline-decorations.md](docs/pipeline-decorations.md).

- **One image-ref parser, shared by every pass that scans them.** Each pass carried its own `![alt](target)` regex that stopped at the first `]` in the alt text, so a figure whose description contains a bracket was invisible to it: the audit reported dead links as clean, ingest never copied the file, the splitter never rewrote its path, and the vision pass never captioned it. Several also folded a CommonMark title into the destination, inventing dangling-ref findings for images that were present. `services/_image_refs.py` now exposes `parse_image_refs` / `replace_image_refs` / `ImageRef.retargeted`; `_audit`, `_decorations`, `_local_images`, `_split_write`, `_vision_inject`, `_chunk_rewrite`, `backends/_pdf` and `backends/_docx` all use it.

- **Cleanup no longer creates emphasis shatter.** Promoting a lone first-row table cell to a bold caption wrapped a cell that already carried emphasis, producing `****text****`. A caption that is one bold run is left as is; one with several (`**Table 1** Results`) is flattened into a single run.

- **Doubly-escaped HTML entities decode fully.** `html.unescape` is single-pass, so a source whose entities were escaped twice shipped visible `&lt;…&gt;` debris. Cleanup now decodes to a bounded fixpoint, still outside fenced code.

- **`--workers N --rerun-from <stage>` no longer strips the output dir.** The chunked ingest ran to completion, then Phase 3 re-entered in directory mode and invalidated the `ingest` stage — deleting the `raw.md`, `images/`, `chunks/` and `manifest.json` it had just written — and aborted on the missing `raw.md`, leaving only the master `.md` behind. The combination is now refused up front, before any backend work.

- **The auto-baseline is taken before cache invalidation, not after.** Every stage is upstream of `split`, so any `--rerun-from` removed `sections/` first, and the snapshot then skipped itself for having no sections — so the destructive re-run that most needs the previous version preserved was the one run that never got a `.baselines/<version>/` copy.

- **The chunked-parallel path no longer discards options it cannot honour.** `workers > 1` routes ingest through the chunked path and re-enters Phase 3 in directory mode, which silently dropped `--page-range`, `--english-only` and `--repair-tables` — exit 0, no warning. `--english-only` is now carried through; `--page-range` and `--repair-tables` raise, because the re-entry's source is the concatenated `raw.md` and neither can be applied to it (use `pagespeak repair-tables` on the output dir instead). An env-derived worker count still clamps to 1 rather than erroring.

- **`--heading-hierarchy` survives a chunked ingest.** Only the single-process path stamped `.pagespeak-hierarchy.json`, so `--pdf-backend docling --heading-hierarchy --workers N` lost the outline-derived signal that stands the later heading passes down, and the levels read from the PDF's bookmarks were re-guessed.

- **`--workers 0` names the flag, not the environment.** The error came from the env-var resolver behind it (`PAGESPEAK_WORKERS arg must be >= 1`) and escaped `pagespeak ingest` as an unhandled traceback; `ingest` now reports `ValueError` the way `convert` does.

- **`PAGESPEAK_CHUNK_PAGES` now reaches `pagespeak ingest`.** Its `--chunk-pages` default was hardcoded to 50, so the orchestrator's resolver never saw the `None` that lets the env value through — `convert` already honoured it.

- **An ambient worker count no longer chunks a Top Hat export.** The backend reads the whole export in one pass and ignores page ranges, so chunking it duplicated every question.

- **The web console's worker count is no longer overridable by the environment.** A job requesting single-process omitted `--workers` entirely, so the subprocess picked up an ambient `PAGESPEAK_WORKERS` and the console had no way to say "no, 1". The flag is now always emitted.

- **`PAGESPEAK_WORKERS` now reaches the CLI.** `convert` and `ingest` both hardcoded a `--workers` default of 1, so the documented env var was never read. An explicit `--workers` still wins and is never clamped. An env-derived value is clamped to 1 for anything the chunked-parallel path cannot serve faithfully — a non-PDF source, a directory, a QTI export, or a run passing `--from` / `--stop-after` / `--rerun-from` / `--page-range` / `--english-only` / `--repair-tables`. That path re-ingests from its own manifest rather than resuming from `<stem>.raw.md`, so without the clamp an ambient setting would turn a cheap phase-slice re-run into a full backend re-ingest and silently drop those options. A clamp logs `cli_workers_env_clamped` at INFO.

## 0.13.0

### Added
- **`--heading-hierarchy` (Docling PDF only)** — infers real heading levels from PDF bookmarks, then section numbering, then font style, instead of Docling's flat single-level output. Off by default; recorded in `.pagespeak-run.json` and inherited on re-run. Available on `convert` and `ingest`, as `heading_hierarchy=` on `to_markdown()`/`chunk()`, and threaded through the chunked-parallel worker path. Helps documents with an embedded outline or `Section N.`/`N.M` numbering; not a win where neither signal is present. It assigns levels only — it never demotes a heading. New module `backends/_docling_headings.py`. See [docs/backends.md](docs/backends.md).

- **`--normalize-headings-mode llm_dehead`** — a de-headification-only normalize mode. Same payload as `llm_full`, but it asks one question per heading (is this a real section?) and **never reassigns a level**. For a document whose hierarchy the backend already read correctly, re-levelling risks regressing a good tree while junk removal is the part no deterministic pass can do. A heading that owns child headings is never dropped — junk is always a leaf.

### Fixed
- **A hierarchy the source itself stated is no longer re-guessed — in any phase.** Cleanup demoted headings on PDFs whose levels came from the bookmark outline (its gate read a marker key only the DOCX reader ever sets) and on headings the structure-faithful DOCX reader read from the file; `to_markdown(..., output_dir=None)` lost the claim entirely because both repair and structure read only the on-disk marker. All three now share one trust signal, recorded at ingest in `.pagespeak-hierarchy.json` and cleared by `--rerun-from ingest`.

- **…but a broken outline is no longer preserved either.** `route_authoritative_hierarchy` treated *outline-derived* as *correct*, downgrading `llm_full` to `llm_dehead` — a mode that by definition never changes a level — so an outline rendered with a tier missing throughout kept that break through every later pass. The downgrade now also requires the tree to be coherent: no tier unused inside its range, tier-skipping descents under `PAGESPEAK_OUTLINE_TRUST_MAX_SKIP_RATE` (default 0.10).

- **`llm_dehead` now runs on the model its own router block declares.** `_resolve_model` knew only `llm` and `llm_full`, so dehead fell through to the `heading_normalize` entry — and that name is passed as `model_override`, which outranks the agent slug's config. The mode ran on another mode's model and stamped it into its cache key.

- **Images carrying a CommonMark title (`![alt](img.png "Title")`) survive.** The title was folded into the destination, so the path could never resolve: the file was never copied into the output dir and the always-on degrade pass then rewrote the live ref to an italic caption — the figure vanished with an exit 0 and no warning. Angle-bracketed destinations failed the same way.

- **`regenerate_toc` no longer deletes the document body.** The block boundary reused the `#{1,4}` *entry-depth* cap, so a section headed H5/H6 could not terminate the TOC block and the replacement swallowed every remaining line.

- **Fenced code is no longer edited by passes that scan for headings.** A `#` inside a fence was read as a heading by `regenerate_toc`, the heading-repair passes, `--split-target-kb` block partitioning, `audit` and `repair-tables` — each carrying its own fence detector, several backtick-only. A markdown-about-markdown fence, a shell script or a C header had its content silently rewritten and each edit counted as a legitimate repair. All now share `services/_fences`, enforced by a sweep test.

- **The splitter no longer drops a section whose heading merely looks like a TOC entry.** A chapter-review summary restating its subsection with a page back-reference, or a real title ending in a number (`2.4 IEEE 802.11`), matched the TOC-phantom shape and was pruned with every descendant. Dropping now also requires an empty subtree, and each drop is logged.

- **The structure-faithful DOCX reader carries more of the author's structure.** Body-level content controls (`w:sdt` wrapping paragraphs or a table) were skipped entirely; numbering carried by a paragraph style rather than the paragraph was ignored, fusing a whole numbered list into one run-on paragraph; consecutive body paragraphs were emitted on adjacent lines, which CommonMark reads as a single paragraph; and a bullet parent did not restart its nested numbered list.

- **Heading numbering is read more faithfully on both PDF backends.** A section number split into separate tokens (`## 1 . Title`) defeated the numbered-heading regex; the single-dot listish demote fired on real sections whenever plain `N.` lines outnumbered heading-form ones anywhere in the document; a bare-integer chapter was never levelled and read as a bodiless shell above its own `N.M` children; and `<Word> N. <Title>` tripped the prose-demote's sentence test.

### Changed
- **A Word `Heading N` paragraph restarts list numbering** in the structure-faithful DOCX reader, matching what an outline-level heading already did — the one place the reader knowingly diverges from Word, because a continued number under re-based nesting reads as an orphan and gets treated as a numbering artefact.
- `pagespeak[pdf-docling]` now requires `docling>=2.109` (was `>=2.0`). A bare `>=2.0` resolved to a pre-feature release where `--heading-hierarchy` silently degraded to flat levels.

## 0.12.0

### Changed
- **Remote-image download runs on pf-core's fetch core** (`pf_core.fetch.images`; floor raised to `~=0.13.0`). `backends/_remote_images.py` is now a policy wrapper: `PAGESPEAK_DOWNLOAD_REMOTE_IMAGES`, `PAGESPEAK_REMOTE_IMAGE_TIMEOUT_S`, `PAGESPEAK_REMOTE_IMAGE_MAX_BYTES`, and the on-disk filenames are unchanged. New behavior inherited: a failed fetch is retried (5xx / 429 / network — permanent 4xx still fails fast), the size cap aborts mid-read instead of after the full download, `<img src="http…">` tags are localized alongside markdown refs, and the SSRF address check now has an opt-out (pf-core's `URL_FETCH_ALLOW_PRIVATE=1` — see [SECURITY.md](SECURITY.md)). Per-image failures log as `image_localize_failed`.
- `httpx` is no longer a direct dependency (no module imports it); it still arrives via `pf-core[llm]`.

## 0.11.0

### Added
- **Cleanup converts well-formed embedded HTML blocks to markdown.** A raw `<table>` of real content or a `<figure><img>`/`<img>` block left in prose by the backend becomes a pipe table / markdown image (via the existing `utils/_html.py` converter). Narrow by design: only line-anchored, balanced blocks outside fenced code; tag soup and mid-line tag mentions are untouched. New module `services/_cleanup_html.py`.

### Fixed
- **The `shattered_emphasis` audit no longer flags bold-wrapped inline code.** Blanking a `` `code` `` span to the empty string fused surrounding `**` markers into `****`, flagging clean prose; spans now blank to a spacer. Corpus findings drop from 697 to 39 — the remainder are real.
- **A quiz re-render clears its prior question files.** Re-exporting a quiz with fewer questions left the surplus `Question NNN.md` files from the previous render on disk (stale content, still delivered), and a stale case-variant file could capture a fresh write's name on a case-insensitive filesystem. The per-question writer now clears the sections dir before writing, same as the generic splitter.
- **A decoration-only preamble no longer becomes its own section.** A document whose only pre-heading content is imagery (a cover logo) or empty-link debris got a `Front Matter` section containing just that — a junk retrievable chunk. Such a preamble now folds into the first section; a preamble carrying prose (title page, copyright, abstract) still gets its own `Front Matter`. Re-split to apply.

## 0.10.0

### Fixed
- **Measurement headings are no longer parsed as section numbers in min-level split mode.** `## 6.3 mm stereo jack plug` became section `6.3` titled "mm stereo jack plug", stamping a false `section_number` and a `6.3/` folder in nested mode; it is now an unnumbered section. Numbered headings (`## 1.4 Configuration`) are unaffected. Re-split to apply.
- **A heading whose body is a link list no longer parents sections.** Content headings one level below a `## Table of Contents` nested beneath it. Such children are re-attached to the contents heading's own parent, in document order; the contents section itself is kept. Logged as `split_promoted_nav_list_children`. Re-split to apply.

## 0.9.0

### Fixed
- **Split no longer drops content before the first heading.** Anything preceding the document's first heading — title page, copyright, cover image, abstract — belonged to no section and was discarded; it now becomes a leading `Front Matter` section. Inserted after parsing, so it never becomes a parent and no existing section's path or `section_id` changes; `min_body_chars` still drops a trivial preamble.
- **Split no longer drops the body of a heading above `--split-min-level`.** Such a heading was context-only — it shaped the folder path and breadcrumb but was never written — so any prose sitting directly under it was lost, and a chapter with no subheadings disappeared outright. A heading above `min_level` is now written **iff it carries its own body**; a bare page title stays context-only as before. Additive: no section file is renamed or removed. Children of a newly written heading gain a `parent_id` where they previously had none (they already lived in that chapter's folder).

### Changed
- **Section files and folders are slugified**: lowercased, each run of non-alphanumerics collapsed to one `-` (`Foot Switches (1)` → `foot-switches-1.md`); Unicode letters preserved, alphanumeric-free titles fall back to `section.md`. Filenames, `section_id`, and in-document link targets now match the key normalization RAG stores apply to paths, so a link copied out of a chunk resolves without rewriting. Titles differing only in case now collide and are separated by the existing numeric-suffix resolver. Re-splitting an existing output dir renames every section file.
- Nav-link targets are no longer angle-wrapped (`[x](<a b.md>)`) — slugs cannot contain a space or paren. The generic splitter's wrapping branch is removed; the quiz writer, whose `Question NNN.md` filenames keep spaces, still wraps.
- The conversion worker runs on pf-core's jobs runtime (floor raised to `~=0.11.0`): `web/_worker.py` is now a `SubprocessJobSpec` (argv/log-path/outputs) over `pf_core.jobs.workers`. New behavior inherited: stale-lease reclaim at startup (jobs stranded `running` by a killed worker re-enter the queue), cancel escalates SIGTERM→SIGKILL across the child's process group, and the poll cadence is tunable via `JOB_POLL_SECONDS`. Job rows, log locations, `PAGESPEAK_JOB_ID`, and the queue/detail UI are unchanged.

## 0.8.0

### Changed
- `source_id_from_name` uses pf-core's `slugify` (floor raised to `~=0.9.0`). ASCII filenames slug identically; accented names fold to ASCII (`Café Guide.pdf` → `cafe-guide`). Existing conversions keep their recorded ids; only a fresh conversion of a non-ASCII-named source mints a new id.

## 0.7.0

### Changed
- **Local pipeline sequencer retired.** `orchestrators/_sequencer.py` deleted; `to_markdown` runs the phases via `pf_core.pipeline.sequencer.run_pipeline`, with resume freshness injected as a `skip_fresh` closure over each phase's `is_fresh`. Slice semantics (`--from` / `--stop-after` / `--rerun-from` / resume-skip) unchanged.
- **Agent config + LLM call plumbing retired onto pf-core.** `_agent_config.py` deleted; `config/model_router.yaml` is read by `pf_core.llm.router` (new top-level keys: `env_prefix: PAGESPEAK`, `default_client: claude_code`, `non_chat_keys: [max_input_tokens]`). `_agent_runtime.py` is now a thin seam: `invoke_agent` records through `tracked_messages_call` (run rows, prompt registration, tags/metrics split, failure rows), and pf-core's ContextVar recording window replaces the module-global call accumulator — vision-pass workers join it via `contextvars.copy_context()` at the pool fan-out. `.pagespeak-run.json`'s `llm_calls` schema is unchanged.
- **Config errors fail fast.** An unknown agent slug, or a `MODEL_ROUTER_CONFIG` pointing at a missing/malformed file, now raises `ConfigurationError` instead of silently falling back to a hardcoded model. Wheel installs without any config still work: the seam points the router at the bundled `model_router.yaml`. YAML edits hot-reload within `MODEL_ROUTER_RELOAD_SECONDS` (default 60).
- **`PAGESPEAK_<TASK>_BACKEND` env values are case-sensitive and no longer raise on an unknown value** — a value that doesn't name a declared backend falls back to the YAML `default_client` (`claude_code`).
- **pf-core floor: `~=0.8.0`** (sequencer / router / tracked-call / recording APIs). Retroactive note: v0.5.1 had already raised the floor to `~=0.6.0` without a changelog entry.

## 0.6.0

### Changed
- **Re-runs inherit the previous run's flags from the run record.** When `convert` targets an output dir holding a `.pagespeak-run.json`, every output-shaping flag not passed on the command line defaults to that record's `resolved_flags`, and the command echoes one `defaults inherited from .pagespeak-run.json: …` line naming what it took. A bare `--rerun-from <stage>` therefore rebuilds the structural outputs it deletes (`sections/` with its `INDEX.md`) in the original shape, instead of silently dropping them because `--split-sections` defaults to off. Explicit flags win; an explicit `--preset` wins over the record for the preset-controlled flags; `--no-inherit` restores bare-defaults semantics. LLM/engine/runtime selection (`--diagrams`, `--vision-*`, `--normalize-headings-model`, `--device`) never inherits — engine choice and spend stay per-invocation decisions. An invalid recorded value fails loudly naming the record; a missing or corrupt record inherits nothing. See docs/caching.md § "Re-run flag inheritance".

### Added
- **`--no-` forms for the inheritable single-form switches** — `--no-split-sections`, `--no-nested-split`, `--no-english-only`, `--no-repair-tables`, `--no-force-ocr` — so an inherited `true` is overridable per flag.
- The run record's `resolved_flags` now also captures `english_only`, `docx_backend`, and `docx_outline_heading_depth`.
- Library: `read_run_record()` in `services/_run_record.py` — defensive reader (`None` on missing/corrupt/non-object), shared by provenance recovery and flag inheritance.
- A model switch served entirely from the vision cache is now surfaced: when cache hits were recorded under a different model than the active one, the vision pass logs one aggregate `vision_cache_model_mismatch` warning with a `--rerun-from vision` hint. Log-only — phash-keyed reuse is unchanged.

## 0.5.4

### Fixed
- Web console: the `structure` phase now appears in the checkpoint viewer and the help-page phase table (the route already served it).

## 0.5.3

### Fixed
- **Docs re-synced to the seven-phase pipeline.** Corrected vision's input checkpoint (`structured.md`, not `repaired.md`) and every stage/checkpoint enumeration that omitted `structure`; refreshed stale checkpoint filenames (including the removed `pre-normalize.md` snapshot — heading-normalize review/revert is now documented against `cleaned.md`/`normalized.md`); completed `docs/architecture.md`'s module tables (all eight CLI subcommands, ~40 missing modules, a new `prompts/` section, two mis-pathed rows); labeled vision cost/latency figures as operating estimates and documented the model-switch × phash-cache interaction (`--rerun-from vision` to re-analyse under a different model).

### Added
- **Docs-drift guard** (`tests/test_docs_sync.py`): phase lists, stage sequences, checkpoint chains, `consumed by` notes, and the architecture module inventory are verified against `build_phases()` and the stage registry — a pipeline change now fails the suite naming each stale doc.

## 0.5.2

### Changed
- README carries a PyPI version badge and its doc/`SECURITY.md` links are now absolute `github.com/phierceweb/pagespeak/blob/main/...` URLs, so they resolve on the PyPI project page (relative links there 404).

## 0.5.1

### Changed
- Prompt specs load through pf-core's `load_prompt`: `prompts._loader.load_pagespeak_spec(slug)` replaces `resolve_prompt_path` (same override chain — `$PAGESPEAK_PROMPTS_DIR` → CWD `config/prompts/` → bundled default).
- Tracking-resolver imports use the public `pf_core.llm.tracking` surface instead of the private `_resolvers` module.

## 0.5.0

### Fixed
- **`claude_code` calls run isolated (`--safe-mode`) — required via the pf-core 0.5 floor.** pf-core's `ClaudeCodeClient` runs every `claude --print` subprocess with `--safe-mode` by default, so a conversion no longer auto-loads the working directory's `CLAUDE.md`, skills, or hooks — ambient context that could hijack a weak model into emitting skill text where an image caption (or normalized headings) belong. pagespeak's dependency floor rises to `pf-core ~= 0.5.0` (the old `~= 0.4.1` floor admitted un-isolated versions), pinned by a canary test on the `isolate=True` default.
- **`to_markdown()` now writes the final `<stem>.md` master itself.** The write was CLI-only, so a library consumer (or a split-only re-run driven through the library) produced sections and checkpoints but no master document. The library now owns the write — same guard as before: an early `stop_after` never clobbers the final document with an intermediate checkpoint.

### Added
- **Local sibling images are copied into the output during ingest.** An HTML bundle (saved webpage / doc-site export) ships the document plus a sibling `images/` dir with relative refs; nothing copied those files into the output, so the vision pass — which only reads `<out>/images/` — reported zero images and every figure was lost to captioning. HTML/markdown ingest now copies each locally-resolvable ref into `<out>/images/` (retargeting non-canonical refs to a flat collision-resistant name), the local counterpart of the existing remote-image download. Traversal-guarded: a ref escaping the source's own directory is ignored. Gated by `PAGESPEAK_COPY_LOCAL_IMAGES` (default on).

## 0.4.0

### Fixed
- **A `--vision-cache-only` skip no longer replaces the figure's authored alt with a placeholder.** An uncached image used to get `(no cached description; skipped under --vision-cache-only)` injected as its alt text — shipping a placeholder as content and destroying the source's own description on every skipped figure. A skip now produces no injection at all: the figure keeps its authored alt verbatim (the skip list is still logged via `vision_cache_only_skipped`). Same principle as the v0.2.1 failed-call fix: placeholders never ship as content.
- **The splitter's measurement-heading guard now also rejects uppercase-initial units.** A heading like `### 6.3 Hz notch`, `### 48 V phantom supply`, or `#### 2.4 GHz band` was mis-parsed as section number 6.3 / 48 / 2.4 (the existing guard only caught lowercase-initial units like `mm`/`ohm`), which spawned bogus numeric folders and could mis-nest unrelated sections under a false parent. A curated, word-boundaried unit whitelist (`Hz`/`V`/`GHz`/`W`/`Pa`/`Ω`/…) now catches these while leaving real Title-Case sections (`### 2.6 Vacuum Systems`, `### 3.2 Wireless Setup`) untouched.
- **A directory-mode re-run no longer degrades `source_file` to the `<stem>.md` fallback.** When the run record knows the original source (its persisted identity, or a file-mode record), the opt-in `source_file` provenance field and the `INDEX.md` source name keep the true filename across re-tags instead of being overwritten with the master-doc name.

### Added
- **Every split section now carries `source_id` + `source_sha256` — always-on source identity.** `source_id` is a stable slug of the source filename (constant however the out-dir is named — the cross-conversion join key for one source work); `source_sha256` is the SHA-256 of the exact source bytes the conversion ran on. Together they complete the identity block: a retrieved chunk can name its source work and version even when within-book hierarchy degrades, and a multi-source consumer can scope by work instead of by out-dir name. Resolved from the input file directly; in directory mode recovered from the out-dir's run record — which now persists a durable `source_identity` block that every dir-mode re-run carries forward, so identity survives any number of re-runs (and a pre-existing record without the block upgrades on its next run). Omitted, never guessed, when genuinely unrecoverable. Library note: `split_into_sections()` gained optional `source_id=` / `source_sha256=` passthrough kwargs.

## 0.3.1

### Fixed
- **Notation-dense equations with two-sided scripts and delimiters no longer flatten.** The presentation-MathML→LaTeX pre-pass (HTML ingest) now handles three more elements: `msubsup` (a base carrying **both** a subscript and a superscript — an integral's limits, an indexed-and-powered variable), `munderover` (an operator carrying **both** a lower and an upper limit — a summation/product), and `mfenced` (a delimiter wrapper). Previously all three fell through to concatenated atoms, so `x₁²` collapsed to `x12`, `∑` from `i=1` to `n` collapsed to `∑i=1n`, and `mfenced` silently dropped its brackets — shredding the body prose of calculus/physics-style documents. They now render `x_{1}^{2}`, `∑_{i=1}^{n}`, and `(x,y)`. Handling stays source-agnostic (standard W3C presentation MathML; unknown elements still fall back to their text, never dropped).

## 0.3.0

### Added
- **`--split-target-kb N` — size-targeted section packing.** An alternative to the fixed-depth split knobs: each branch of the heading tree decides for itself. A branch that fits N KB becomes one file (subsections inlined); an oversized branch splits one level deeper, child by child; an oversized section with **no** sub-headings is partitioned at paragraph/block boundaries into `Title (part i of k)` files that share its identity (`part_index` / `part_count` frontmatter, parts parented to part 1; fenced code and tables are never cut mid-block). One setting produces bounded, retrieval-sized sections across book shapes where no fixed level can — mixed-depth chapters, flat mega-sections — eliminating both monster files and per-heading dust. Mutually exclusive with `--split-max-level`; opt-in, off by default.
- **Every split section file now carries structural identity frontmatter — always on.** Each section leads with a YAML block of joinable keys: `doc_id` (the conversion/out-dir name), `section_id` (the section's own relative path — stable across re-runs), `parent_id` (the nearest ancestor actually written to disk), `section_title` / `section_path` / `section_number` / `heading_level`, `depth`, and `order` (1-based document order). A RAG consumer can scope retrieval to one document, walk from any chunk to its parent or siblings, and cite a stable id — without a second retrieval round-trip. The opt-in provenance source fields (`--provenance` / `--source-type` / `--source-label`) merge into the same block; the master document remains untouched without them. Library note: `split_into_sections()` gained `doc_id=` (defaults to the out-dir name) and dropped the superseded `frontmatter=` string parameter.

## 0.2.2

### Added
- **`audit` gains a `misaligned_table` check.** Flags a wide multi-column spec table whose cell boundaries drifted during extraction so a value lands under the wrong label. Reported as a **warning**, not an error: the defect is real RAG noise but not auto-fixable — Marker and Docling reproduce it identically (ambiguous multi-line-cell geometry in the source PDF), so it is report-only like `duplicate_heading`. Gated on a non-empty sibling value cell, so blank fill-in forms and worksheets are not flagged. Deterministic, $0, no LLM.

## 0.2.1

### Fixed
- **A failed vision read no longer caches a silent placeholder caption.** When the vision call fails or the model's reply can't be parsed, the figure is captioned with its authored alt text when one exists (a real description, so the figure stays retrievable) instead of a bare `(description unavailable)`. The failure is never written to the perceptual-hash cache, so a re-run re-attempts the real call rather than serving the placeholder forever, and parse failures now count toward the end-of-run `vision_failure_summary`. Existing caches keep any placeholder already written — re-vision a document (`--rerun-from vision`) to heal it.

## 0.2.0

### Added
- **`pagespeak vision-audit`** — a read-only command that flags likely-confabulated vision captions for review. It compares each figure's generated caption against the author's source alt text and flags a caption that keeps none of the alt's subject words — a figure described as the wrong thing, the failure a caption-only read can't catch. Deterministic, $0, no LLM; `--strict` exits non-zero to gate a delivery.

## 0.1.0 — initial public release

pagespeak converts documents into clean, LLM-friendly Markdown — with extracted diagrams rendered as embedded Mermaid and an optional per-section split for retrieval (RAG). CLI + Python library. The feature set, by area.

### Conversion
One entry point — `to_markdown(path)` / `pagespeak convert <file>` — dispatching on format: PDF through Marker or Docling, Office / HTML / EPUB / CSV through MarkItDown, and Markdown / plain text straight through. Embedded images are pulled from every source (office media, EPUB and HTML assets, remote `<img>` URLs downloaded and localized) so they can be described and referenced beside the text.

### Pipeline
Conversion runs as an ordered set of resumable stages — ingest → cleanup → heading-normalize → repair → structure → vision → split — each writing an on-disk checkpoint, so any contiguous slice can re-run (`--from` / `--stop-after`) without redoing the expensive steps. Cleanup strips converter artifacts and repeated decorations; an opt-in LLM heading-renormalization pass rebuilds the flattened hierarchies PDF extraction produces, and deterministic post-passes repair heading levels and demote misclassified headings at no cost. Large PDFs ingest in parallel page-range chunks (`--workers N`).

### Diagrams & vision
An optional vision pass describes every extracted image: diagram-shaped figures (flowcharts, sequence and class diagrams, …) get an embedded Mermaid representation; photos, screenshots, and logos get a caption that makes them retrievable. The backend is pluggable — Claude Code (`claude --print`, $0 against a Claude Max session), the Anthropic API, or OpenRouter — and a content-keyed cache, keyed by each image's perceptual hash, reuses descriptions across engines and re-runs.

### Structure for retrieval
`--split-sections` emits one Markdown file per section, each carrying a breadcrumb of its place in the document so a retrieved chunk identifies its own source. Optional source / citation frontmatter tags every section for multi-source knowledge bases.

### Quizzes
Canvas QTI exports (Classic Quizzes) and Top Hat quiz-export PDFs convert to one self-contained answer-key document per quiz, split one file per question, with provenance frontmatter — the correct answer marked when the export reveals it.

### Tooling
`convert`, `ingest`, `deliver` (reduce an output directory to its shippable Markdown + sections + images), `audit` (read-only output-defect detection), and `repair-tables` (splice a clean grid from Docling over a collapsed table) commands. A localhost web console (`pagespeak[web]`) drives the whole pipeline — upload, run any phase, watch images and cost. Optional LLM-call tracking writes one row per call to SQLite or Postgres.

### Packaging
A light default install plus opt-in extras: `[pdf]` (Marker), `[pdf-docling]` (Docling), `[docx-structured]` (structure-faithful DOCX reading), `[tophat]`, `[web]`, and `[postgres]`. Built on pf-core. Ships a PEP 561 `py.typed` marker. Requires Python 3.11+.
