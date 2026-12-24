"""Typer subcommands for `pagespeak convict`: record a search that missed its
section, list the records, export them as a `qmd bench` fixture."""

from __future__ import annotations

import json
import shlex
from collections.abc import Sequence
from pathlib import Path

import typer
from pw_foundation.exceptions import AppError, FlowException
from pw_foundation.utils.io import atomic_write_text

from ..services import _convictions as convictions
from ..services._qmd_search import QmdNotInstalledError, SearchHit, search

_GOLD_DESCRIPTION = "Queries recorded with `pagespeak convict`"


def _version() -> str:
    from .. import __version__

    return __version__


def _refusal(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def _rank_text(record: convictions.Record) -> str:
    if not record.get("searched"):
        return "not searched"
    rank, k = record.get("rank"), record.get("k")
    return f"rank {rank} of {k}" if rank else f"not in the top {k}"


def _show_results(hits: Sequence[SearchHit], rank: int | None) -> None:
    if not hits:
        typer.echo("qmd returned no results")
    for hit in hits:
        score = f"{hit.score:.2f}" if hit.score is not None else "  — "
        mark = "   ← expected" if hit.rank == rank else ""
        typer.echo(f"{hit.rank:>3}  {score}  {hit.file}{mark}")


def _show_record(record: convictions.Record) -> None:
    cause = f"  [{record['cause']}]" if record.get("cause") else ""
    typer.echo(
        f"{record['id']}  {record.get('status')}  {record.get('time')}  "
        f"{record.get('doc')}  {_rank_text(record)}{cause}"
    )
    typer.echo(f"    query:    {record.get('query')}")
    typer.echo(f"    expected: {record.get('expected')}")
    if record.get("note"):
        typer.echo(f"    note:     {record['note']}")
    if record.get("status") == convictions.RESOLVED:
        typer.echo(f"    resolved: {record.get('resolved_time')} by {record.get('resolved_by')}")


def _no_such_doc(doc: str, named: Sequence[str]) -> str:
    message = f"no record names the document {doc!r}"
    return f"{message}; on record: {', '.join(named)}" if named else message


def _read_folded(log: Path) -> list[convictions.Record]:
    try:
        return convictions.fold(convictions.read_lines(log))
    except AppError as e:
        raise _refusal(str(e)) from e


def register(app: typer.Typer) -> None:
    """Hang the `convict` subcommands off the given Typer app."""
    convict = typer.Typer(
        name="convict",
        help=(
            "Record a search that did not return the section holding the answer, "
            "list the records, and export them as a `qmd bench` fixture. The log is "
            f"conversions/{convictions.LOG_FILENAME}, appended and never rewritten."
        ),
        no_args_is_help=True,
    )
    app.add_typer(convict)

    @convict.command(
        "add",
        help=(
            "Run QUERY through `qmd query`, show the top results and where the expected "
            "section file came, and append one record to the log."
        ),
    )
    def add(
        query: str = typer.Argument(..., help="The search, as typed into qmd."),
        expected: Path = typer.Option(
            ...,
            "--expected",
            exists=True,
            dir_okay=False,
            help="The section file that holds the answer.",
        ),
        collection: str | None = typer.Option(
            None, "--collection", help="Search this qmd collection only."
        ),
        k: int = typer.Option(convictions.DEFAULT_K, "-k", min=1, help="Results to ask for."),
        cause: str | None = typer.Option(
            None, "--cause", help="A short tag for why the search missed (your own word)."
        ),
        note: str | None = typer.Option(None, "--note", help="Text kept with the record."),
        no_search: bool = typer.Option(False, "--no-search", help="Record without running qmd."),
    ) -> None:
        log = convictions.log_path()
        if not log.parent.is_dir():
            raise _refusal(
                f"no conversions folder at {log.parent}; run from the folder that holds it "
                "or set PAGESPEAK_CONVERSIONS_DIR"
            )
        try:
            taken = {line["id"] for line in convictions.read_lines(log)}
            hits = None if no_search else search(query, k=k, collection=collection)
        except QmdNotInstalledError as e:
            raise _refusal(
                f"{e}. Install it, or pass --no-search to record without a search."
            ) from e
        except (FlowException, AppError) as e:
            raise _refusal(str(e)) from e
        record = convictions.new_record(
            query=query,
            expected=expected,
            k=k,
            collection=collection,
            hits=hits,
            cause=cause,
            note=note,
            version=_version(),
            taken_ids=taken,
        )
        if hits is not None:
            _show_results(hits, record["rank"])
        convictions.append(log, record)
        typer.echo(f"recorded conviction {record['id']} ({_rank_text(record)}) → {log}")

    @convict.command("list", help="Show the open records; --all includes resolved ones.")
    def list_records(
        doc: str | None = typer.Option(
            None, "--doc", help="Only records of this document (its folder name)."
        ),
        include_resolved: bool = typer.Option(False, "--all", help="Include resolved records."),
    ) -> None:
        records = _read_folded(convictions.log_path())
        if doc is not None:
            named = sorted({r["doc"] for r in records if isinstance(r.get("doc"), str)})
            records = [r for r in records if r.get("doc") == doc]
            if not records:
                typer.echo(_no_such_doc(doc, named))
        open_records = [r for r in records if r.get("status") != convictions.RESOLVED]
        for record in records if include_resolved else open_records:
            _show_record(record)
        summary = f"{len(open_records)} open"
        if include_resolved:
            summary += f", {len(records) - len(open_records)} resolved"
        typer.echo(summary)

    @convict.command(
        "export-gold",
        help=(
            "Write the records to FILE as a `qmd bench` fixture: each query with its "
            "expected section file. Recall is then `qmd bench FILE`."
        ),
    )
    def export_gold(
        file: Path = typer.Argument(..., help="The fixture to write. An existing file is kept."),
    ) -> None:
        log = convictions.log_path()
        records = _read_folded(log)
        if file.exists():
            raise _refusal(
                f"{file} exists and is not overwritten: a gold set is curated by hand. "
                "Export to a new file and merge the queries you want."
            )
        fixture = convictions.gold_fixture(records, description=_GOLD_DESCRIPTION)
        if not fixture["queries"]:
            raise _refusal(f"no convictions to export in {log}")
        file.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(file, json.dumps(fixture, indent=2, ensure_ascii=False) + "\n")
        typer.echo(
            f"wrote {len(fixture['queries'])} query(ies) → {file}; "
            f"measure recall with: qmd bench {shlex.quote(str(file))}"
        )
