"""Provenance defaults for a first conversion, from a pagespring `manifest.json`.

pagespring stages each document beside a manifest. `convert` takes
`provenance` and the document's title from it while the output folder has no
run record; from then on the record carries them.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any

from ..services._presets import resolve_preset
from ..services._run_record import RUN_RECORD_FILENAME

MANIFEST_FILENAME = "manifest.json"
_PAGESPRING_KEY = "pagespring_version"


def read_pagespring_manifest(folder: Path) -> dict[str, Any] | None:
    """The folder's `manifest.json` when pagespring wrote it, else None."""
    try:
        data = json.loads((folder / MANIFEST_FILENAME).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) and _PAGESPRING_KEY in data else None


def apply_manifest_defaults(
    input_path: Path,
    *,
    output_dir: Path,
    explicit: Collection[str],
    provenance: bool,
    preset: str | None,
    echo: Callable[[str], None],
) -> dict[str, Any]:
    """Return the defaults a first conversion takes from the manifest beside its input.

    `provenance` and `preset` are the command line's values and count only
    when named in `explicit`: a typed flag wins, and a typed preset decides
    `provenance`. The title is taken only when `provenance` comes out on,
    since a label alone turns frontmatter on.
    """
    if not input_path.is_file() or (output_dir / RUN_RECORD_FILENAME).exists():
        return {}
    manifest = read_pagespring_manifest(input_path.parent)
    if manifest is None:
        return {}
    seeded: dict[str, Any] = {}
    if "provenance" in explicit:
        frontmatter_on = provenance
    elif "preset" in explicit and preset is not None:
        frontmatter_on = resolve_preset(preset).provenance
    else:
        frontmatter_on = seeded["provenance"] = True
    title = manifest.get("title")
    label = title.strip() if isinstance(title, str) else ""
    if frontmatter_on and label and "source_label" not in explicit:
        seeded["source_label"] = label
    if seeded:
        taken = ", ".join(f"{name}={value!r}" for name, value in seeded.items())
        echo(
            f"defaults inherited from {input_path.parent / MANIFEST_FILENAME}: {taken} "
            "(explicit flags win; --no-inherit for bare defaults)"
        )
    return seeded
