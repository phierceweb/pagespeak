"""Run a search through the `qmd` command and read its results.

The only module that runs `qmd`.
"""

from __future__ import annotations

import json
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from pw_foundation.exceptions import ClientError, PreconditionError

_VIRTUAL_PREFIX = "qmd://"


class QmdNotInstalledError(PreconditionError):
    """The `qmd` command is not on PATH."""


class QmdSearchError(ClientError):
    """`qmd` ran and gave no results that can be read."""


@dataclass(frozen=True)
class SearchHit:
    """One search result. `file` is the absolute path on disk, or qmd's own
    `qmd://` name for a file that is no longer there."""

    rank: int
    file: str
    score: float | None
    title: str | None


def search_command(query: str, *, k: int, collection: str | None = None) -> list[str]:
    argv = ["qmd", "query", query, "--format", "json", "-n", str(k), "--full-path"]
    if collection:
        argv += ["-c", collection]
    return argv


def search(query: str, *, k: int, collection: str | None = None) -> list[SearchHit]:
    """The top `k` results of `qmd query`, best first.

    Raises:
        QmdNotInstalledError: `qmd` is not on PATH.
        QmdSearchError: `qmd` failed, or printed something that is not its result list.
    """
    argv = search_command(query, k=k, collection=collection)
    try:
        # stderr is left on the terminal: qmd reports its progress there.
        proc = subprocess.run(argv, stdout=subprocess.PIPE, text=True, check=False)
    except FileNotFoundError as e:
        raise QmdNotInstalledError(
            "qmd is not installed (no `qmd` command on PATH); pagespeak runs searches through it"
        ) from e
    if proc.returncode != 0:
        raise QmdSearchError(f"`{shlex.join(argv)}` exited with status {proc.returncode}")
    try:
        rows = json.loads(proc.stdout)
    except ValueError as e:
        raise QmdSearchError(f"`{shlex.join(argv)}` did not print a JSON result list") from e
    if not isinstance(rows, list):
        raise QmdSearchError(f"`{shlex.join(argv)}` did not print a JSON result list")
    return [_hit(rank, row) for rank, row in enumerate(rows, 1)]


def _hit(rank: int, row: object) -> SearchHit:
    file = row.get("file") if isinstance(row, dict) else None
    if not isinstance(file, str) or not file:
        raise QmdSearchError(f"qmd result {rank} names no file: {row!r}")
    assert isinstance(row, dict)
    # qmd prints a file under the working directory as `./relative`.
    on_disk = file if file.startswith(_VIRTUAL_PREFIX) else str(Path(file).resolve())
    score, title = row.get("score"), row.get("title")
    return SearchHit(
        rank=rank,
        file=on_disk,
        score=float(score) if isinstance(score, int | float) else None,
        title=title if isinstance(title, str) else None,
    )
