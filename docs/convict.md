# `pagespeak convict` — record a search that missed

Record a search that did not return the section holding the answer: the query, the section file that should have come back, where it came among the results (or that it did not), and the results that came instead. The records are the work list for repairs with [`pagespeak scalpel`](scalpel.md) and the raw material for a gold set that `qmd bench` measures recall over.

`convict` reads search results. It builds no index and changes no document: pagespeak still emits markdown and leaves chunking, embedding and search to the consumer. Searches run through the [qmd](https://github.com/tobi/qmd) command; nothing else in pagespeak calls it.

---

## Table of Contents

- [When to use it](#when-to-use-it)
- [Recording a miss](#recording-a-miss)
- [Listing records](#listing-records)
- [The log](#the-log)
- [Gold sets and recall](#gold-sets-and-recall)
- [What it does not do](#what-it-does-not-do)

## When to use it

Use it when a question put to a search index over delivered documents comes back without the section a reader would need, and you know which section file that is. Record the miss at the moment you see it; the record carries what the search returned then, which a later re-index or repair will change.

Do not use it for a document that converted badly as a whole. [`pagespeak audit`](audit.md) and [`pagespeak verify`](verify.md) find conversion defects without a query.

## Recording a miss

```bash
pagespeak convict add "how do I set the compressor knee?" \
    --expected conversions/delivery/<doc>/sections/<path>/knee.md \
    --collection <qmd collection> --cause heading-level --note "filed under Controls"
```

`add` runs `qmd query "<query>" --format json -n <k> --full-path` (with `-c <collection>` when `--collection` is given), prints the results in rank order with the expected file marked, and appends one record. It records whatever the rank is, the first place included, so a re-check after a repair is one more `add` with the same query.

- `--expected` must name a file that exists. Type it through the delivery folder or the collection's own copy: the record keeps the path as typed and the real path it resolves to, and the rank is found by comparing real files.
- A file typed in its working folder (`conversions/out/<doc>/sections/...`) is not the file a search returns. When no result is that file, its delivered copy stands for it: the file at the same path under `conversions/delivery/<doc>/`, when there is one. With no delivered copy the record has no rank.
- `-k` sets how many results to ask for (default 10). A file that does not come back within `k` is recorded with no rank.
- `--cause` is a short tag in your own words and `--note` is free text. Neither is checked against a list.
- `--no-search` records the query and the expected file without running qmd, for a miss seen somewhere else.

`qmd query` loads qmd's local models before it answers; its progress goes to the terminal as it runs. When `qmd` is not installed, `add` says so and records nothing; pass `--no-search` to record anyway.

## Listing records

```bash
pagespeak convict list                 # open records
pagespeak convict list --doc <doc>     # one document's
pagespeak convict list --all           # resolved ones too
```

`--doc` takes the document's folder name: the folder that holds the expected file's `sections/`, named as it was typed (a delivery link keeps its own name). The last line counts the open records, and with `--all` the resolved ones. When no record, open or resolved, has the name given, `list` says so and prints the names that are on record.

A record is closed by `pagespeak scalpel ... --conviction <id>`, which resolves it when the edit is written. `convict` has no command that closes one. The line that reports the close gives the record's query and document. A `note:` line follows when the record's document is not the name of the folder edited; the record is closed all the same.

## The log

The log is `convictions.jsonl` in the conversions folder (`./conversions`, or `PAGESPEAK_CONVERSIONS_DIR`). `add` refuses when that folder does not exist, so a command typed in the wrong directory does not start a second log.

It is one JSON object per line and is only ever appended to. Closing a record appends a second line with the same `id` and `status: resolved`; readers fold the lines by `id`. A line that is not a JSON object with an `id` stops every command with the file and line number.

Do not edit or delete lines by hand: the commands never rewrite the file, and nothing restores a removed line.

## Gold sets and recall

```bash
pagespeak convict export-gold gold/<name>.json
qmd bench gold/<name>.json
```

`export-gold` writes the records, open and resolved, as a `qmd bench` fixture: each query with its expected file and its `k`. pagespeak has no recall command; `qmd bench` runs the fixture's queries and reports recall.

- Each expected file is written from the document's folder down (`<doc>/sections/...`). `qmd bench` matches by path suffix, so a bare file name would match every file of that name in the collection.
- A query recorded more than once for the same file is exported once. The fixture names a collection only when every exported record names the same one; otherwise pass `-c` to `qmd bench`.
- Every query is exported with the type `semantic`. qmd uses the type to group results; change it by hand where another of qmd's types fits.
- An existing file is never overwritten. A gold set is curated by hand: export to a new file and merge the queries you want. The folder of a new file is made when it does not exist.

## What it does not do

- It does not fix anything. The repair is a hand edit with [`pagespeak scalpel`](scalpel.md), followed by a rebuild.
- It does not say why a search missed. `--cause` holds your own judgement.
- It does not search by itself: without `qmd` installed only `--no-search`, `list` and `export-gold` work.
