"""Tests for services._vision_parse — telling a failed call's text from a caption.

The reply parsing itself is tested in test_diagrams, which imports it re-exported.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pagespeak.services._vision_parse import _failure_caption, failure_in_caption


@pytest.mark.parametrize("name", ["a.png", "Fig 6.9 (left).png", "no-extension", "ünïcode 图.svg"])
def test_the_text_a_failed_call_leaves_is_told_from_a_caption(name: str) -> None:
    assert failure_in_caption(_failure_caption(Path(name), "")) == "extraction failed"
    assert failure_in_caption(_failure_caption(Path(name), "A lighthouse at dusk.")) is None


def test_the_text_a_failed_call_leaves_names_the_file_not_its_folder(tmp_path: Path) -> None:
    assert _failure_caption(tmp_path / "a.png", "") == "Image at a.png (extraction failed)."


@pytest.mark.parametrize(
    ("text", "failure"),
    [
        ("Image at a.png (extraction failed).", "extraction failed"),
        ("Image at a.png (description unavailable).", "description unavailable"),
        ("  Image at a.png (extraction failed).\n", "extraction failed"),
        ("Image at a.png (extraction failed). A log lists three files.", None),
        ("A dialog. Image at left is blank (extraction failed).", None),
        ("Image at the top of the page (a red mailbox).", None),
        ("", None),
    ],
)
def test_only_the_whole_failure_text_counts(text: str, failure: str | None) -> None:
    assert failure_in_caption(text) == failure
