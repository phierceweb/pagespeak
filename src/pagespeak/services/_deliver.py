"""Strip a converted output tree down to delivery-ready files.

A converted document dir holds the master `.md`, per-stage checkpoints
(`<stem>.raw/cleaned/normalized/repaired/visioned.md`), a run record, content
caches (`.vision-cache/` …), and the deliverables `images/` + `sections/`.
`strip_for_delivery` mirrors such a tree into a parallel dir keeping ONLY the
deliverables — the master `.md`, `sections/`, and `images/` — and dropping the
working files. It handles a single document dir or a fan-out export (one
sub-dir per document, e.g. a Canvas QTI export). An existing destination folder,
or a symlink to one, is emptied and refilled on every run; the source is never
modified.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pw_foundation.exceptions import FlowException, InvalidInputError, PreconditionError
from pw_foundation.log import get_logger

from ._deliver_paths import (
    _empty,
    _is_or_holds,
    _require_disjoint,
    _require_no_link_into,
    make_destination,
    named_folder,
    remove_made,
)
from ._deliver_paths import _links_read as _links_read
from ._rerun import PAGESPEAK_REGISTRY

logger = get_logger(__name__)

# What `deliver` raises when it refuses its arguments; a caller shows the message alone.
REFUSALS: tuple[type[Exception], ...] = (FlowException, NotADirectoryError)

# Deliverable subdirs copied wholesale; everything else is filtered.
_DELIVERABLE_DIRS: frozenset[str] = frozenset({"images", "sections"})
# Non-deliverable structural dirs we never recurse into or copy.
_SKIP_DIRS: frozenset[str] = frozenset({"chunks"})


def _checkpoint_md_suffixes() -> frozenset[str]:
    """Stage-checkpoint `.md` suffixes (``.raw.md`` …), read from the stage registry."""
    return frozenset(
        tmpl.replace("{stem}", "")
        for stage in PAGESPEAK_REGISTRY.stages
        for tmpl in stage.structural_files
        if tmpl.startswith("{stem}.") and tmpl.endswith(".md")
    )


_CHECKPOINT_MD_SUFFIXES = _checkpoint_md_suffixes()


def is_master_md(name: str) -> bool:
    """A `.md` deliverable: the master doc, not a stage checkpoint or a dot-file
    (a verify verdict sits beside the master)."""
    return (
        name.endswith(".md")
        and not name.startswith(".")
        and not any(name.endswith(suffix) for suffix in _CHECKPOINT_MD_SUFFIXES)
    )


def is_delivered(rel: Path) -> bool:
    """Whether deliver hands off `rel`, a path relative to its document's folder:
    inside `images/` or `sections/`, with no dot-named part."""
    parts = rel.parts
    return (
        len(parts) > 1
        and parts[0] in _DELIVERABLE_DIRS
        and not any(p.startswith(".") for p in parts)
    )


def _left_behind(root: Path) -> Callable[[str, list[str]], set[str]]:
    """`copytree`'s ignore for a document folder `root`: what `is_delivered` turns away."""

    def ignore(folder: str, names: list[str]) -> set[str]:
        return {n for n in names if not is_delivered(Path(folder, n).relative_to(root))}

    return ignore


@dataclass
class _Counts:
    documents: int = 0
    files: int = 0


@dataclass(frozen=True)
class DeliveryResult:
    """Outcome of a delivery strip: where it landed and how much was copied."""

    dest: Path
    documents: int
    files: int


def _read_folders(folder: Path) -> tuple[list[Path], list[Path]]:
    """The folders delivery reads in `folder`: the deliverable folders it copies
    (when `folder` holds a master) and the folders it walks for nested documents."""
    entries = sorted(folder.iterdir())
    folders = [e for e in entries if e.is_dir()]
    has_master = any(e.is_file() and is_master_md(e.name) for e in entries)
    copied = [e for e in folders if e.name in _DELIVERABLE_DIRS] if has_master else []
    walked = [
        e
        for e in folders
        if e.name not in _DELIVERABLE_DIRS | _SKIP_DIRS and not e.name.startswith(".")
    ]
    return copied, walked


_Node = tuple[int, int, bool]


def _subfolders(folder: Path, copying: bool) -> list[tuple[Path, bool]]:
    """What delivery reads under `folder`; inside a copied folder, every subfolder not
    dot-named (what `copytree` with `_left_behind` reads)."""
    if copying:
        entries = sorted(folder.iterdir())
        return [(e, True) for e in entries if e.is_dir() and not e.name.startswith(".")]
    copied, walked = _read_folders(folder)
    return [(e, True) for e in copied] + [(e, False) for e in walked]


def _holding_target(link: Path, home: Path) -> Path | None:
    """The target of folder link `link` when it is `home` or a folder above it."""
    if not link.is_symlink():
        return None
    try:
        target = link.resolve()
    except (OSError, RuntimeError):
        return None
    return target if _is_or_holds(target, home) else None


def _require_no_loop(src: Path) -> None:
    """Delivery follows folder links, so one that leads back to a folder it is still
    reading would copy without end. A link to `src` or above it is refused unwalked."""
    home = src.resolve()
    on_path: dict[_Node, Path] = {}
    done: set[_Node] = set()
    stack: list[tuple[Path, bool, _Node | None]] = [(src, False, None)]
    while stack:
        folder, copying, leaving = stack.pop()
        if leaving is not None:
            del on_path[leaving]
            done.add(leaving)
            continue
        try:
            info = folder.stat()
        except OSError:
            continue
        node = (info.st_dev, info.st_ino, copying)
        if node in on_path:
            raise InvalidInputError(
                "delivery source holds a folder link that leads back into itself: "
                f"{folder} is {on_path[node]}"
            )
        if node in done:
            continue
        try:
            subs = _subfolders(folder, copying)
        except OSError:
            continue
        on_path[node] = folder
        stack.append((folder, copying, node))
        for sub, sub_copying in reversed(subs):
            if (target := _holding_target(sub, home)) is not None:
                raise InvalidInputError(
                    "delivery source holds a folder link that leads back to a folder "
                    f"holding it: {sub} -> {target}"
                )
            stack.append((sub, sub_copying, None))


def _prepare(src: Path, dst: Path) -> list[Path]:
    """Every refusal, before anything is read or written; returns the folders made
    for `dst`."""
    if not src.is_dir():
        raise NotADirectoryError(f"delivery source is not a directory: {src}")
    if dst.is_symlink() and not dst.exists():
        raise NotADirectoryError(
            f"delivery destination is a broken symlink: {dst} -> {dst.readlink()}"
        )
    if dst.exists() and not dst.is_dir():
        raise NotADirectoryError(f"delivery destination is not a directory: {dst}")
    _require_disjoint(src, dst)
    _require_no_loop(src)
    made = make_destination(dst)
    try:
        _require_no_link_into(src, dst)
    except InvalidInputError:
        remove_made(made)
        raise
    return made


def _fill(src: Path, dst: Path, *, refill: bool) -> DeliveryResult:
    if refill:
        _empty(dst)
    counts = _Counts()
    _deliver_tree(src, dst, counts)
    logger.info(
        "delivery_complete dest=%s documents=%d files=%d", dst, counts.documents, counts.files
    )
    return DeliveryResult(dest=dst, documents=counts.documents, files=counts.files)


def strip_for_delivery(source: str | Path, dest: str | Path) -> DeliveryResult:
    """Mirror `source` into `dest`, keeping only the master `.md`(s),
    `sections/`, and `images/`. Drops stage checkpoints, run records, content
    caches, chunks, and manifests.

    An existing `dest` — a folder, or a symlink to one — is emptied and refilled
    in place, so a finished delivery matches the current source (no stale orphans)
    and a `dest` that is a link keeps pointing at the same folder. A `dest` written
    with `..` is the folder that path names. A broken symlink or a file at `dest`, or
    on the way to a `dest` written with `..`, is refused, and so is a `source` holding
    a folder link that leads back into it, or a link that leads to `dest`, into it, or
    to a folder above it. Folders made for `dest` are removed again on a refusal or
    when `source` holds no document. Only `dest`'s contents are ever deleted; `source`
    is read-only. A run that stops partway leaves `dest` incomplete.
    """
    src, dst = Path(source), named_folder(Path(dest))
    made = _prepare(src, dst)
    result = _fill(src, dst, refill=not made)
    if not result.documents:
        remove_made(made)
    return result


def deliver(source: str | Path, dest: str | Path, *, in_dir: Path | None = None) -> DeliveryResult:
    """`strip_for_delivery` behind the verify gate: the paths are checked first,
    then verify; raises PreconditionError, naming each verdict file, while any
    document under `source` fails verify. A source holding no document delivers
    nothing and leaves `dest` as it is. `in_dir` is where verify looks for source
    PDFs (default: beside each document's `out` folder, see `default_in_dir`)."""
    from ._verify import require_deliverable  # _verify imports this module

    if Path(source).name in _DELIVERABLE_DIRS | _SKIP_DIRS:
        raise PreconditionError(
            f"delivery refused: {source} is part of a document; deliver its folder instead"
        )
    src, dst = Path(source), named_folder(Path(dest))
    made = _prepare(src, dst)
    try:
        ready = require_deliverable(src, in_dir=in_dir)
    except BaseException:
        remove_made(made)
        raise
    if not ready:
        remove_made(made)
        return DeliveryResult(dest=dst, documents=0, files=0)
    return _fill(src, dst, refill=not made)


def _deliver_tree(src_dir: Path, dest_dir: Path, counts: _Counts) -> None:
    """Recursively copy deliverables from `src_dir` to `dest_dir`. A dir with a
    master `.md` is one document, delivered with its `sections/` and `images/`;
    dirs without are traversed for nested documents (the export → per-exam
    fan-out), and their own `sections/` or `images/` are not a document."""
    masters = sorted(e for e in src_dir.iterdir() if e.is_file() and is_master_md(e.name))
    copied, walked = _read_folders(src_dir)
    if masters:
        dest_dir.mkdir(parents=True, exist_ok=True)
        counts.documents += 1
        for master in masters:
            shutil.copy2(master, dest_dir / master.name)
            counts.files += 1
    for sub in copied:
        target = dest_dir / sub.name
        shutil.copytree(sub, target, ignore=_left_behind(src_dir))
        counts.files += sum(1 for p in target.rglob("*") if p.is_file())
    for entry in walked:
        _deliver_tree(entry, dest_dir / entry.name, counts)


__all__ = [
    "REFUSALS",
    "DeliveryResult",
    "deliver",
    "is_delivered",
    "is_master_md",
    "strip_for_delivery",
]
