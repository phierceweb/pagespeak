"""Tests for utils._caption_key — the name a picture's saved caption is filed under."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest
from PIL import UnidentifiedImageError

from pagespeak.utils._caption_key import caption_key
from pagespeak.utils._phash import compute_phash
from tests.fixtures.pictures import drawing, picture


def test_an_svg_is_keyed_by_its_bytes(tmp_path: Path) -> None:
    """The key names files on disk: another spelling of it loses every saved SVG caption."""
    svg = drawing(tmp_path / "a.svg")
    key = caption_key(svg)
    assert key == f"svg-{hashlib.sha256(svg.read_bytes()).hexdigest()}"
    assert caption_key(drawing(tmp_path / "copy.SVG")) == key
    assert caption_key(drawing(tmp_path / "other.svg", radius=5)) != key
    crlf = tmp_path / "crlf.svg"
    crlf.write_bytes(svg.read_bytes() + b"\r\n")
    assert caption_key(crlf) == f"svg-{hashlib.sha256(crlf.read_bytes()).hexdigest()}"


def test_a_raster_keeps_its_perceptual_hash_whatever_its_name(tmp_path: Path) -> None:
    png = picture(tmp_path / "a.png", 0)
    misnamed = Path(shutil.copy(png, tmp_path / "b.svg"))
    assert caption_key(png) == caption_key(misnamed) == compute_phash(png)


def test_a_damaged_picture_has_no_key(tmp_path: Path) -> None:
    damaged = tmp_path / "bad.png"
    damaged.write_bytes(b"not an image")
    with pytest.raises(UnidentifiedImageError):
        caption_key(damaged)
