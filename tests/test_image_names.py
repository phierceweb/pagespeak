from __future__ import annotations

from pathlib import Path

import pytest

from pagespeak.backends._image_names import capped_name
from pagespeak.backends._remote_images import download_remote_images

_PNG = b"\x89PNG\r\n\x1a\n" + b"fake-png-body"
_URL = "https://example.com/x"


@pytest.mark.parametrize("name", ["a" * 196 + ".png", "é" * 98 + ".png", "figure.png"])
def test_a_name_at_the_limit_is_unchanged(name: str) -> None:
    assert capped_name(name, _URL) == name


def test_a_name_one_byte_over_the_limit_is_cut() -> None:
    assert len(capped_name("a" * 197 + ".png", _URL).encode()) == 200


def test_a_long_name_is_cut_and_keeps_its_extension() -> None:
    name = "a" * 300 + ".png"

    result = capped_name(name, _URL)

    assert len(result.encode()) <= 200
    assert result.startswith("aaaa") and result.endswith(".png")
    assert capped_name(name, _URL) == result


def test_two_urls_sharing_a_long_start_get_different_names() -> None:
    name = "a" * 300 + ".png"
    assert capped_name(name, f"{_URL}?v=1") != capped_name(name, f"{_URL}?v=2")


def test_a_long_name_with_no_extension_gets_none() -> None:
    result = capped_name("b" * 300, _URL)
    assert len(result.encode()) <= 200 and "." not in result


@pytest.mark.parametrize("lead", ["", "a"])
def test_a_long_name_is_cut_between_characters(lead: str) -> None:
    result = capped_name(lead + "é" * 150 + ".jpg", _URL)

    start = result.removesuffix(".jpg").rsplit("-", 1)[0]
    assert len(result.encode()) <= 200 and result.endswith(".jpg")
    assert start.removeprefix(lead).strip("é") == ""


def test_a_picture_with_a_300_character_url_segment_is_downloaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _PngFetcher:
        def get_bytes(self, url: str, *, timeout_s: float = 0.0) -> tuple[str, bytes]:
            return url, _PNG

    monkeypatch.setattr("pagespeak.backends._remote_images._make_fetcher", _PngFetcher)
    url = "https://example.com/" + "s" * 300 + ".png"

    out, saved = download_remote_images(f"![x]({url})\n", tmp_path)

    assert len(saved) == 1 and saved[0].read_bytes() == _PNG
    assert len(saved[0].name.encode()) <= 200
    assert out == f"![x](images/{saved[0].name})\n"
