"""Where `deliver` may write: the destination against the source and the links in it,
and making, emptying and removing the destination."""

from __future__ import annotations

import contextlib
import shutil
from collections.abc import Iterator
from pathlib import Path

from pw_foundation.exceptions import InvalidInputError


def _require_disjoint(src: Path, dst: Path) -> None:
    """The destination is emptied, so it must not be, contain, or sit inside the
    source — otherwise delivery deletes the tree it is about to read."""
    s, d = src.resolve(), dst.resolve()
    if _is_or_holds(s, d) or _is_or_holds(d, s):
        raise InvalidInputError(
            f"delivery destination must be outside the source tree: {d} overlaps {s}"
        )


def _is_or_holds(folder: Path, other: Path) -> bool:
    """Whether `folder` is `other` or a folder above it. Compared as files, not
    names: a case-insensitive disk spells one folder many ways."""
    return folder.exists() and any(
        p.exists() and p.samefile(folder) for p in (other, *other.parents)
    )


def _require_no_link_into(src: Path, dst: Path) -> None:
    """Delivery follows links in the source, so one that leads to the destination,
    into it, or to a folder above it would copy the destination into itself."""
    for link in _links_read(src):
        if _leads_into(link, dst):
            raise InvalidInputError(
                f"delivery destination must be outside the source tree: {link} leads to "
                f"{dst.resolve()}"
            )


def _links_read(src: Path) -> Iterator[Path]:
    """Every link in `src` and the folders under it, through folder links, skipping
    dot-named entries as delivery does."""
    seen: set[tuple[int, int]] = set()
    folders = [src]
    while folders:
        folder = folders.pop()
        try:
            info = folder.stat()
            if (info.st_dev, info.st_ino) in seen:
                continue
            seen.add((info.st_dev, info.st_ino))
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_symlink():
                yield entry
            if entry.is_dir():
                folders.append(entry)


def _leads_into(link: Path, dst: Path) -> bool:
    try:
        target, dest = link.resolve(), dst.resolve()
    except (OSError, RuntimeError):  # a link loop: delivery cannot follow it either
        return False
    # By path first, then by identity below for another name of the same folder.
    if target == dest or dest in target.parents or target in dest.parents:
        return True
    reached = next((p for p in (target, *target.parents) if p.exists()), None)
    return (reached is not None and _is_or_holds(dst, reached)) or _is_or_holds(target, dst)


def _empty(folder: Path) -> None:
    """Delete everything inside `folder`, keeping the folder and any link to it."""
    for child in folder.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def make_destination(dst: Path) -> list[Path]:
    """Make `dst` and any missing folder above it; return those made, outermost first.
    Made one at a time as spelled, so a `..` in `dst` never counts an existing folder
    as made; a failure removes what was made."""
    made: list[Path] = []
    try:
        for i in range(1, len(dst.parts) + 1):
            folder = Path(*dst.parts[:i])
            if not folder.exists():
                folder.mkdir()
                made.append(folder)
    except OSError:
        remove_made(made)
        raise
    return made


def remove_made(made: list[Path]) -> None:
    """Remove the folders `make_destination` made, innermost first; one no longer empty stays."""
    for folder in reversed(made):
        with contextlib.suppress(OSError):
            folder.rmdir()
