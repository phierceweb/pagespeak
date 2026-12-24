# `pagespeak scalpel` — change one heading by hand

Change one heading in a converted document by hand: raise it a level, lower it, or make it a plain line. `scalpel` edits the document's `<stem>.structured.md` checkpoint, logs the edit in the document's folder, and prints the command that rebuilds the document from that checkpoint with no LLM call.

It is a person's edit to one named line, not a pass that looks for headings to fix. pagespeak's readers and cleanup still transfer the source's structure and do not guess at it.

---

## Table of Contents

- [When to use it](#when-to-use-it)
- [The loop](#the-loop)
- [Picking the heading](#picking-the-heading)
- [Raising and lowering](#raising-and-lowering)
- [Making a heading a plain line](#making-a-heading-a-plain-line)
- [Rebuilding the document](#rebuilding-the-document)
- [The log](#the-log)
- [Replaying the log](#replaying-the-log)
- [What it does not do](#what-it-does-not-do)
- [Adding an operation](#adding-an-operation)

## When to use it

Use it when a heading in a finished conversion sits at the wrong level, or is not a heading at all (a page header, a call-out title), and the pipeline's own passes do not fix it. A search that missed its section is the usual way such a heading is found: record the miss first with [`pagespeak convict`](convict.md).

Do not use it for a defect that repeats across documents. That is a pipeline fix; a hand edit hides it in one document and leaves it in the rest.

## The loop

```bash
pagespeak convict add "<query>" --expected conversions/delivery/<doc>/sections/<path>.md   # record the miss
pagespeak scalpel demote conversions/out/<doc> "<heading text>" --dry-run                  # look at the change
pagespeak scalpel demote conversions/out/<doc> "<heading text>" --conviction <id>          # make it, close the record
pagespeak convert conversions/out/<doc> --from vision --vision-cache-only                  # rebuild
pagespeak verify conversions/out/<doc>                                                     # PASS/FAIL the rebuilt document
pagespeak deliver conversions/out/<doc>                                                    # refill the delivered copy
```

The edit and the rebuild make no LLM call. Re-index the search collection after `deliver`: a changed heading level can move or rename section files, so an index built before the edit names files that are no longer there.

## Picking the heading

```bash
pagespeak scalpel promote|demote|dehead <out folder> "<heading text>"
```

- The text must be the heading's text exactly: what follows its hash marks, without the spaces at the end of the line. Closing hash marks on the line are part of the text.
- A text that starts with a dash goes after `--`, which ends the options: `pagespeak scalpel dehead <out folder> -- "- note"`.
- A line inside a code fence is never matched.
- When no heading line has the text, the command is refused, and the refusal lists the first ten heading lines that contain the typed text in any letter case.
- When more than one heading line has the text, the command is refused and lists each one with its line number, unless `--occurrence`, `--line` or `--all` is given.
- `--occurrence N` picks the Nth heading line with the text, counted from the top. `--line N` picks the one on line N of `<stem>.structured.md`. `--all` changes every one.
- `--dry-run` prints each line as it stands and as it would be written, and writes nothing.

The folder must hold one document. Its name is taken from the folder's `<stem>.raw.md`, else from the input its `.pagespeak-run.json` names, the way `pagespeak invalidate` finds it. A folder with no `<stem>.structured.md` is refused. A folder with no `<stem>.raw.md` can be edited, but the command `scalpel` prints does not rebuild it.

## Raising and lowering

`promote` raises the heading one level (`###` becomes `##`) and `demote` lowers it one. `--levels N` moves it N levels.

Only the heading's own line is rewritten, so the headings under it keep their levels. `--subtree` moves them too: every heading after it, up to the next one at its level or above, by the same number of levels.

A move that would put the heading, or with `--subtree` a heading under it, above level 1 or below level 6 is refused and nothing is written. To take a heading out of the outline, use `dehead`.

With `--all` and `--subtree`, each heading is moved once: a heading with the text that sits under another heading with the text moves with that one and is not picked on its own.

## Making a heading a plain line

`dehead` removes the heading's hash marks and leaves its text on the same line, which is what the pipeline's own de-headify pass writes. No other line of the checkpoint changes: the text that was its section, and the headings that were under it, fall under the heading before it.

`dehead` takes no `--levels` and no `--subtree`.

The text is written as it stands. A heading whose text begins like a list item, a bullet or a quote (`## 1. Setup`, `## - note`, `## > quote`) reads as one once its hash marks are gone.

A heading that comes straight after a table of contents is where the contents list ends. As a plain line it can be taken for part of that list when the document is rebuilt, along with short lines and lists under it, and the rebuild writes its own contents list over them. `dehead` can refuse that heading, writing nothing, when its text reads as a contents entry, such as a list item, a table row, a line that ends in a page number, or a short line that is not a sentence. `promote` and `demote` take it as they take any heading.

`dehead` judges the checkpoint as it stands. A picture between the contents list and the heading can change where the rebuild ends the list: there `dehead` can refuse a heading the rebuild would keep, or take one whose line the rebuild then replaces. Where a picture sits there, rebuild a copy of the folder and compare.

## Rebuilding the document

An edit changes `<stem>.structured.md` and the log. The master document and `sections/` hold the old heading until the document is rebuilt:

```bash
pagespeak convert <out folder> --from vision --vision-cache-only
```

Each edit prints this command and does not run it. `--from vision` starts at the stage that reads `<stem>.structured.md`, so no earlier stage runs and the edit is kept; that stage and the ones after it rewrite the vision checkpoint, the master `<stem>.md` and, when the folder's run record says the document was split, `sections/`; otherwise a `sections/` folder is left as it is. `--vision-cache-only` is there because picture captioning is on unless it is turned off on the command line, whatever the folder's first run used: without it, a picture with no cached caption is sent to the vision model. With it no vision backend is started, so the rebuild runs where the `claude` command is not installed and no API key is set.

A rebuild writes those files again from the checkpoint and the caption cache, so it can change more than the edited heading: for example where a picture has no cached caption, where one picture is used twice with different captions, where the section files were written by an older pagespeak, or where the folder had no master document. Where that matters, rebuild a copy of the folder first and compare it with the original.

The rebuild can put a `Table of Contents` heading back at level 2, so a `promote` or `demote` of one may not last.

Do not rebuild with `--rerun-from vision`. It deletes the caption cache first.

**The edit lives in one checkpoint.** A run that writes `<stem>.structured.md` afresh loses the edit: a plain `pagespeak convert <out folder>`, `--from` at `structure` or a stage before it, and `--rerun-from` at any stage. `pagespeak invalidate` at `structure` or a stage before it deletes the file. Bring it back with [`replay`](#replaying-the-log), then rebuild.

## The log

Each edit appends one line to `<out folder>/.pagespeak-scalpel.jsonl`: the time, the operation, the heading's text, its occurrence, its line number, the level it was at and the level it was moved to (0 for a plain line), whether `--subtree` was given, the conviction it closed, and the pagespeak version. An `--all` edit appends one line for each heading it picks.

The logged occurrence counts every line that holds exactly the heading's text, plain lines included, from the top of the file. It stays the line's own number after another line with the same text is made plain, and it can differ from the number given to `--occurrence`, which counts heading lines only.

The log is only ever appended to. `replay` reads it and does not change it, `deliver` does not copy it, and `invalidate`, `--rerun-from` and a folder-mode `convert` leave it in place. Do not edit or delete lines by hand: nothing restores a removed line.

## Replaying the log

```bash
pagespeak scalpel replay <out folder>
```

Run it after `<stem>.structured.md` has been written afresh. It takes the log's entries in order. An entry's line is the one at its logged occurrence among the lines holding its text, and each entry is reported as one of three:

- **applied**: the line is a heading at the level the entry moved it from, and the edit is made again.
- **already in place**: the line is at the level the entry moved it to (a plain line, for `dehead`), and nothing is done.
- **no longer matching**: anything else. No line at that occurrence holds the text, the line is at another level, a heading under it would pass level 1 or 6, or the entry is a `dehead` that [`dehead` would refuse](#making-a-heading-a-plain-line). Nothing is done for that entry.

`replay` writes `<stem>.structured.md` once, after the last entry, when the entries changed it, and then prints the rebuild command. It exits 1 when an entry no longer matches, after writing the ones that applied. A log line it cannot read stops it with the file and line number, and nothing is written.

For an entry that no longer matches, look at the heading and make the edit again if it is still wanted. The document may have changed under the edit: another reader, or a pipeline fix that already moved the heading.

Over a checkpoint written afresh from the same input, every entry is applied and the file comes back byte for byte as the edits left it. Over a file that still holds the edits, every entry is already in place and nothing is written, as long as each heading was changed by one entry. Each entry is judged alone: where a heading was changed by more than one (edited twice, or edited and then moved with a parent's `--subtree`), replaying over a file that still holds the edits can apply an earlier entry again or report it as no longer matching. A `dehead` that pagespeak 0.28.0 logged for the heading that ends a table of contents can be the exception to the first rule: where `dehead` refuses that heading now, `replay` reports the entry as no longer matching.

## What it does not do

- It does not merge or split headings, or change a heading's text.
- It does not rebuild the document. It prints the command.
- It does not edit another checkpoint, the master document or `sections/`.
- It does not check the outline an edit leaves. A heading raised above the ones after it takes them as its children.

## Adding an operation

Follow the shape the three operations share, so the log and `replay` need no second rule:

1. Add the operation to `Operation` in `services/_scalpel.py` and make `edit()` return one `Change` per heading line picked. Rewrite only the lines the operation names; every other byte of the text is kept.
2. Give the edit an old and a new level that `replay` can read off the line. An operation whose result cannot be told from its starting point by the line's level needs its own replay rule: add that rule and its statuses to this page first.
3. Add the subcommand in `cli/_scalpel.py`. Refuse an option that does not apply in words; do not leave it to the parser.
4. Extend `tests/test_scalpel.py` (the edit, and replay over a regenerated and an already-edited text), `tests/test_cli_scalpel.py` (dry run writes nothing, the log grows by one line per pick) and the docs indexes that list the subcommands.
