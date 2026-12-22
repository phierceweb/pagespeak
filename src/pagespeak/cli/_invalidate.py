"""pagespeak invalidate subcommand: bust pipeline caches without re-running."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import typer
from pw_foundation.exceptions import InvalidInputError

from ..orchestrators._dispatch_setup import resolve_dir_mode_stem
from ..services._rerun import RERUN_STAGES, RerunStage, invalidate_caches
from ..services._run_record import RUN_RECORD_FILENAME, read_run_record

_RAW_SUFFIX = ".raw.md"


def recorded_stem(output_dir: Path) -> str | None:
    """The document's name, from the input the folder's run record names.

    Raises:
        ValueError: the record is not UTF-8 or holds an over-long integer.
    """
    recorded = (read_run_record(output_dir) or {}).get("input")
    if not isinstance(recorded, str) or not recorded:
        return None
    name = Path(recorded).name
    return name.removesuffix(_RAW_SUFFIX) if name.endswith(_RAW_SUFFIX) else Path(name).stem


def _recorded_stem(output_dir: Path) -> str:
    try:
        stem = recorded_stem(output_dir)
    except ValueError as e:
        raise typer.BadParameter(f"could not read run record: {e}; pass --source-stem") from e
    if stem is None:
        raise typer.BadParameter(
            f"no <stem>{_RAW_SUFFIX} in {output_dir}, and no input named by a readable "
            f"{RUN_RECORD_FILENAME}; pass --source-stem"
        )
    return stem


def _infer_stem(output_dir: Path) -> str:
    """The folder's own `<stem>.raw.md`, else the input its run record names."""
    try:
        return resolve_dir_mode_stem(output_dir)
    except ValueError as e:
        names = ", ".join(sorted(p.name for p in output_dir.glob(f"*{_RAW_SUFFIX}")))
        raise typer.BadParameter(
            f"{output_dir} holds more than one <stem>{_RAW_SUFFIX} ({names}); pass --source-stem"
        ) from e
    except FileNotFoundError:
        return _recorded_stem(output_dir)


def register(app: typer.Typer) -> None:
    """Register the `invalidate` subcommand on `app`."""

    @app.command("invalidate")
    def invalidate(
        output_dir: Path = typer.Argument(
            ...,
            exists=True,
            file_okay=False,
            dir_okay=True,
            help="Output directory whose caches should be invalidated.",
        ),
        stage: str = typer.Argument(
            ...,
            help=(
                f"Pipeline stage. One of: {' | '.join(RERUN_STAGES)}. "
                "Selecting a stage deletes that stage's cache plus every "
                "downstream stage's cache."
            ),
        ),
        source_stem: str | None = typer.Option(
            None,
            "--source-stem",
            help=(
                "Source filename stem (without extension). Default: the folder's "
                f"<stem>{_RAW_SUFFIX}, else the input its {RUN_RECORD_FILENAME} names. "
                "Refused when the folder's checkpoints carry another name."
            ),
        ),
    ) -> None:
        """Bust pipeline caches without re-running."""
        if stage not in RERUN_STAGES:
            raise typer.BadParameter(f"stage must be one of {RERUN_STAGES}; got {stage!r}")
        if source_stem is None:
            source_stem = _infer_stem(output_dir)
        try:
            deleted = invalidate_caches(output_dir, cast(RerunStage, stage), source_stem)
        except InvalidInputError as e:
            raise typer.BadParameter(str(e)) from e
        if not deleted:
            typer.echo(f"no caches to invalidate at stage={stage}", err=True)
            return
        for path in deleted:
            typer.echo(str(path))
