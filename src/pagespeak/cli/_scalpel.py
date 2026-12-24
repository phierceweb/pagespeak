"""Typer subcommands for `pagespeak scalpel`: change one heading's level by
hand in a converted document's `<stem>.structured.md`, and replay the log."""

from __future__ import annotations

import os
import shlex
from pathlib import Path

import typer
from pw_foundation.exceptions import AppError, FlowException
from pw_foundation.utils.io import atomic_write_bytes

from ..orchestrators._dispatch_setup import resolve_dir_mode_stem
from ..services import _convictions as convictions
from ..services import _scalpel as scalpel
from ..services import _scalpel_log as scalpel_log
from ..services._run_record import RUN_RECORD_FILENAME
from ._invalidate import recorded_stem

_OUT = typer.Argument(
    ..., exists=True, file_okay=False, help="The converted document's output folder."
)
_TEXT = typer.Argument(..., help="The heading's text, exactly as it reads after its hash marks.")
_OCCURRENCE = typer.Option(
    None, "--occurrence", min=1, help="Which one, counted from the top, when the text repeats."
)
_LINE = typer.Option(
    None, "--line", min=1, help="The line number of the one to change, when the text repeats."
)
_ALL = typer.Option(False, "--all", help="Change every heading line with this text.")
_LEVELS = typer.Option(1, "--levels", min=1, help="How many levels to move it.")
_SUBTREE = typer.Option(False, "--subtree", help="Move the headings under it by the same amount.")
_DRY_RUN = typer.Option(False, "--dry-run", help="Print the change and write nothing.")
# Declared on `dehead` only to be refused in words: Typer's own refusal suggests --all.
_NO_LEVELS = typer.Option(None, "--levels", hidden=True)
_NO_SUBTREE = typer.Option(False, "--subtree", hidden=True)
_CONVICTION = typer.Option(
    None, "--conviction", help="Close this `pagespeak convict` record with the edit."
)


def _version() -> str:
    from .. import __version__

    return __version__


def _refusal(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def _stem(out: Path) -> str:
    """The folder's own `<stem>.raw.md`, else the input its run record names."""
    try:
        return resolve_dir_mode_stem(out)
    except ValueError as e:
        names = ", ".join(sorted(p.name for p in out.glob("*.raw.md")))
        raise _refusal(
            f"{out} holds more than one <stem>.raw.md ({names}); scalpel edits a folder "
            "that holds one document"
        ) from e
    except FileNotFoundError:
        pass
    try:
        stem = recorded_stem(out)
    except ValueError as e:
        raise _refusal(
            f"{out} has no <stem>.raw.md, and its {RUN_RECORD_FILENAME} could not be read: {e}"
        ) from e
    if stem is None:
        raise _refusal(
            f"{out} is not a converted document's folder: no <stem>.raw.md, and no input "
            f"named by a readable {RUN_RECORD_FILENAME}"
        )
    return stem


def _structured(out: Path) -> Path:
    path = out / f"{_stem(out)}.structured.md"
    if not path.is_file():
        raise _refusal(f"{out} has no {path.name}, the file scalpel edits")
    return path


def _read(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        raise _refusal(f"{path} is not UTF-8 text") from e


def _rebuild_hint(out: Path) -> str:
    # The full path: `convert` names the document after the folder as typed, and `.` has no name.
    folder = shlex.quote(os.path.abspath(out))
    return f"rebuild with: pagespeak convert {folder} --from vision --vision-cache-only"


def _edit(
    op: scalpel.Operation,
    out: Path,
    text: str,
    *,
    occurrence: int | None,
    line: int | None,
    every: bool,
    dry_run: bool,
    conviction: str | None,
    levels: int = 1,
    subtree: bool = False,
) -> None:
    path = _structured(out)
    before = _read(path)
    record = None
    try:
        if conviction is not None:
            record = convictions.find_open(convictions.log_path(), conviction)
        after, changes = scalpel.edit(
            before, op, text, occurrence=occurrence, line=line, every=every, levels=levels,
            subtree=subtree,
        )  # fmt: skip
    except (FlowException, AppError) as e:
        raise _refusal(str(e)) from e
    for change in changes:
        for number, old, new in change.lines:
            typer.echo(f"line {number}: {old} → {new}")
    if dry_run:
        typer.echo("dry run: nothing written")
        return
    atomic_write_bytes(path, after.encode("utf-8"))
    scalpel_log.append(out, changes, conviction=conviction, version=_version())
    moved = len({number for change in changes for number, _, _ in change.lines})
    typer.echo(f"changed {moved} heading(s) in {path}; logged in {scalpel_log.log_path(out)}")
    if conviction is not None and record is not None:
        convictions.resolve(
            convictions.log_path(), conviction, by=f"scalpel {op}", version=_version()
        )
        doc, folder = record.get("doc"), Path(os.path.abspath(out)).name
        typer.echo(f"resolved conviction {conviction}: {record.get('query')!r} ({doc})")
        if doc != folder:
            typer.echo(f"note: that record names the document {doc!r}; this folder is {folder!r}")
    typer.echo(_rebuild_hint(out))


def _entry_text(entry: scalpel_log.Entry) -> str:
    to = "plain line" if entry["new_level"] == scalpel.PLAIN_LINE else f"level {entry['new_level']}"
    return (
        f"{entry['op']} {entry['text']!r} (occurrence {entry['occurrence']}): "
        f"level {entry['old_level']} → {to}"
    )


def register(app: typer.Typer) -> None:
    """Hang the `scalpel` subcommands off the given Typer app."""
    sub = typer.Typer(
        name="scalpel",
        help=(
            "Change one heading by hand in a converted document: raise it, lower it, or "
            "make it a plain line. Edits <stem>.structured.md only, logs each edit in "
            f"<out folder>/{scalpel_log.LOG_FILENAME}, and prints the command that rebuilds "
            "the document with no LLM call."
        ),
        no_args_is_help=True,
    )
    app.add_typer(sub)

    @sub.command("promote", help="Raise the heading with this exact text one level.")
    def promote(
        out: Path = _OUT,
        text: str = _TEXT,
        occurrence: int | None = _OCCURRENCE,
        line: int | None = _LINE,
        every: bool = _ALL,
        levels: int = _LEVELS,
        subtree: bool = _SUBTREE,
        dry_run: bool = _DRY_RUN,
        conviction: str | None = _CONVICTION,
    ) -> None:
        _edit(
            "promote", out, text, occurrence=occurrence, line=line, every=every, levels=levels,
            subtree=subtree, dry_run=dry_run, conviction=conviction,
        )  # fmt: skip

    @sub.command("demote", help="Lower the heading with this exact text one level.")
    def demote(
        out: Path = _OUT,
        text: str = _TEXT,
        occurrence: int | None = _OCCURRENCE,
        line: int | None = _LINE,
        every: bool = _ALL,
        levels: int = _LEVELS,
        subtree: bool = _SUBTREE,
        dry_run: bool = _DRY_RUN,
        conviction: str | None = _CONVICTION,
    ) -> None:
        _edit(
            "demote", out, text, occurrence=occurrence, line=line, every=every, levels=levels,
            subtree=subtree, dry_run=dry_run, conviction=conviction,
        )  # fmt: skip

    @sub.command(
        "dehead",
        help=(
            "Make the heading with this exact text a plain line: its hash marks go, its "
            "text stays on the same line, and no other line changes."
        ),
    )
    def dehead(
        out: Path = _OUT,
        text: str = _TEXT,
        occurrence: int | None = _OCCURRENCE,
        line: int | None = _LINE,
        every: bool = _ALL,
        dry_run: bool = _DRY_RUN,
        conviction: str | None = _CONVICTION,
        levels: int | None = _NO_LEVELS,
        subtree: bool = _NO_SUBTREE,
    ) -> None:
        if levels is not None:
            raise _refusal(
                "dehead takes no --levels: it makes the heading a plain line, whatever its level"
            )
        if subtree:
            raise _refusal(
                "dehead takes no --subtree: it changes the one line, and the headings "
                "under it stay as they are"
            )
        _edit(
            "dehead", out, text, occurrence=occurrence, line=line, every=every, dry_run=dry_run,
            conviction=conviction,
        )  # fmt: skip

    @sub.command(
        "replay",
        help=(
            "Make the folder's logged edits again, in order, on a regenerated "
            "<stem>.structured.md. Each entry is reported as applied, already in place, "
            "or no longer matching; the log is not changed."
        ),
    )
    def replay(out: Path = _OUT) -> None:
        path = _structured(out)
        before = _read(path)
        try:
            entries = scalpel_log.read(out)
        except AppError as e:
            raise _refusal(str(e)) from e
        if not entries:
            typer.echo(f"nothing to replay: no entries in {scalpel_log.log_path(out)}")
            return
        after, statuses = scalpel.replay(before, entries)
        for number, (entry, status) in enumerate(zip(entries, statuses, strict=True), 1):
            typer.echo(f"{number:>3}. {status}: {_entry_text(entry)}")
        unmatched = statuses.count(scalpel.NO_MATCH)
        typer.echo(
            f"{statuses.count(scalpel.APPLIED)} applied, "
            f"{statuses.count(scalpel.IN_PLACE)} already in place, {unmatched} no longer matching"
        )
        if after != before:
            atomic_write_bytes(path, after.encode("utf-8"))
            typer.echo(f"wrote {path}")
            typer.echo(_rebuild_hint(out))
        elif unmatched:
            typer.echo("nothing written")
        else:
            typer.echo(f"nothing written: {path} is as the edits leave it")
        if unmatched:
            raise typer.Exit(code=1)
