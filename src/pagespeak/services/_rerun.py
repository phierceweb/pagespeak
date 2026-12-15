"""Cache invalidation for `--rerun-from <stage>` and `pagespeak invalidate`.

Thin shim over `pw_core.pipeline.cache`. Stages map to cache files.
Cascade rule: bust the target stage's OWN cache (whether
structural or content-keyed) plus every DOWNSTREAM stage's STRUCTURAL
files. Downstream content-keyed caches (`.vision-cache/`,
`.heading-normalize-cache/`, `.decoration-cache/`) self-invalidate via
their phash / content-hash key and are PRESERVED across cascade. Missing
files are silent no-ops.

Binds the pagespeak-specific stage registry and preserves the
positional-arg public API.

Pipeline order:
    ingest → cleanup → decorations → normalize → repair → structure → vision → split

The `decorations` stage covers phash deduplication and decoration
stripping, so users can rerun that step independently without
re-running the full ingest backend.

Structural files per stage (mtime-gated; cascade busts):
    ingest      : <stem>.raw.md, images/, chunks/, manifest.json
    cleanup     : <stem>.cleaned.md
    decorations : (none — content-keyed only)
    normalize   : <stem>.normalized.md
    repair      : <stem>.repaired.md  (post-LLM deterministic heading repair)
    structure   : <stem>.structured.md (holistic doc-level passes; flat-source rebalance)
    vision      : <stem>.visioned.md (post-inject + TOC)
    split       : sections/, INDEX.md

Content-keyed caches per stage (key encodes validity; cascade preserves):
    decorations: .decoration-cache/
    normalize  : .heading-normalize-cache/
    vision     : .vision-cache/
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, get_args

from pw_core.pipeline.cache import (
    StageDefinition,
    StageRegistry,
)
from pw_core.pipeline.cache import (
    files_to_invalidate as _files_to_invalidate,
)
from pw_core.pipeline.cache import (
    invalidate_caches as _invalidate_caches,
)
from pw_foundation.exceptions import InvalidInputError

RerunStage = Literal[
    "ingest", "cleanup", "decorations", "normalize", "repair", "structure", "vision", "split"
]
RERUN_STAGES: tuple[str, ...] = get_args(RerunStage)

PAGESPEAK_REGISTRY = StageRegistry(
    stages=(
        StageDefinition(
            name="ingest",
            structural_files=(
                "{stem}.raw.md",
                "images",
                "chunks",
                "manifest.json",
                # Ingest-written; a stale copy would gate repair passes off after
                # a re-ingest switches backends.
                ".pagespeak-hierarchy.json",
            ),
        ),
        StageDefinition(
            name="cleanup",
            structural_files=("{stem}.cleaned.md",),
        ),
        StageDefinition(
            name="decorations",
            content_keyed_files=(".decoration-cache",),
        ),
        StageDefinition(
            name="normalize",
            structural_files=("{stem}.normalized.md",),
            content_keyed_files=(".heading-normalize-cache",),
        ),
        StageDefinition(
            name="repair",
            structural_files=("{stem}.repaired.md",),
        ),
        StageDefinition(
            name="structure",
            structural_files=("{stem}.structured.md",),
        ),
        StageDefinition(
            name="vision",
            structural_files=("{stem}.visioned.md",),
            content_keyed_files=(".vision-cache",),
        ),
        StageDefinition(
            name="split",
            structural_files=("sections", "INDEX.md"),
        ),
    ),
)


CHECKPOINT_SUFFIXES: tuple[str, ...] = tuple(
    template.removeprefix("{stem}")
    for stage in PAGESPEAK_REGISTRY.stages
    for template in stage.structural_files
    if template.startswith("{stem}")
)


def checkpoint_stems(output_dir: Path) -> set[str]:
    """The document names the folder's stage checkpoints carry."""
    if not output_dir.is_dir():
        return set()
    return {
        path.name.removesuffix(suffix)
        for path in output_dir.iterdir()
        for suffix in CHECKPOINT_SUFFIXES
        if path.name.endswith(suffix) and path.is_file()
    }


def require_checkpoint_stem(output_dir: Path, source_stem: str) -> None:
    """Refuse a document name the folder's checkpoints do not carry.

    Several stages delete files that carry no name (`images/`, `sections/`), so a wrong
    name would delete those and keep every checkpoint. A folder with no checkpoint is
    only checked for a name no document can have.

    Raises:
        InvalidInputError: the name is not a file stem, or no checkpoint carries it.
    """
    separators = {sep for sep in ("/", os.sep, os.altsep) if sep}
    if source_stem in ("", ".", "..") or any(sep in source_stem for sep in separators):
        raise InvalidInputError(
            f"{source_stem!r} cannot name a document: a stem is a file name without its extension"
        )
    stems = checkpoint_stems(output_dir)
    if stems and source_stem not in stems:
        held = ", ".join(repr(stem) for stem in sorted(stems))
        raise InvalidInputError(
            f"{output_dir} holds the checkpoints of {held}, "
            f"and none named {source_stem!r}; nothing was deleted"
        )


def files_to_invalidate(output_dir: Path, stage: RerunStage, source_stem: str) -> list[Path]:
    """All files to delete for `--rerun-from <stage>`.

    Rule: bust the target stage's own content-keyed cache AND every
    structural file from the target stage onward. Downstream stages'
    content-keyed caches are PRESERVED — they self-invalidate.
    """
    if stage not in RERUN_STAGES:
        raise ValueError(f"unknown rerun stage: {stage!r}. Valid: {RERUN_STAGES}")
    paths: list[Path] = _files_to_invalidate(
        output_dir,
        stage=stage,
        registry=PAGESPEAK_REGISTRY,
        source_stem=source_stem,
    )
    return paths


def invalidate_caches(output_dir: Path, stage: RerunStage, source_stem: str) -> list[Path]:
    """Delete caches per the cascade rule. Returns the list of paths
    that actually existed and were removed.

    Raises:
        InvalidInputError: see `require_checkpoint_stem`; nothing is deleted.
    """
    if stage not in RERUN_STAGES:
        raise ValueError(f"unknown rerun stage: {stage!r}. Valid: {RERUN_STAGES}")
    require_checkpoint_stem(output_dir, source_stem)
    deleted: list[Path] = _invalidate_caches(
        output_dir,
        stage=stage,
        registry=PAGESPEAK_REGISTRY,
        source_stem=source_stem,
    )
    return deleted


def refuse_reingest_of_output_folder(src: Path, stage: str | None, *, qti_mode: bool) -> None:
    """`convert` reads a folder as an output folder, which holds no source document, so
    re-running from ingest on one could only delete its checkpoints and then fail."""
    if stage == "ingest" and src.is_dir() and not qti_mode:
        raise InvalidInputError(
            f"re-running from ingest reads a source document again, and {src} is a folder: "
            "give `convert` the document itself, "
            "`pagespeak convert <document> -o <output folder> --rerun-from ingest`"
        )


__all__ = [
    "CHECKPOINT_SUFFIXES",
    "PAGESPEAK_REGISTRY",
    "RERUN_STAGES",
    "RerunStage",
    "checkpoint_stems",
    "files_to_invalidate",
    "invalidate_caches",
    "refuse_reingest_of_output_folder",
    "require_checkpoint_stem",
]
