"""The name a picture's saved caption is filed under in `.vision-cache/`."""

from __future__ import annotations

from pathlib import Path

from PIL import UnidentifiedImageError
from pw_foundation.utils.hashing import content_hash

from ._phash import compute_phash


def caption_key(image_path: Path) -> str:
    """The picture's perceptual hash; for an SVG, which has none, `svg-` and a hash of its bytes.

    Raises what `compute_phash` raises for any other file it cannot read.
    """
    try:
        phash: str = compute_phash(image_path)
    except UnidentifiedImageError:
        if image_path.suffix.lower() != ".svg":
            raise
        return f"svg-{content_hash(image_path.read_bytes())}"
    return phash
