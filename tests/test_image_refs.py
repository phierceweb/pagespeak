"""Tests for services/_image_refs: the dangling-ref pass, ref names, and the sentence test."""

from __future__ import annotations

from pathlib import Path

import pytest

from pagespeak.services._image_refs import (
    degrade_missing_image_refs,
    parse_image_refs,
    stands_in_a_sentence,
)


def _mk_image(base: Path, rel: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"\x89PNG")


def test_missing_local_ref_degrades_to_italic_caption(tmp_path: Path) -> None:
    text = "Intro.\n\n![A bar chart of quarterly sales](images/x.webp)\n\nMore."
    out, n = degrade_missing_image_refs(text, base_dir=tmp_path)
    assert n == 1
    assert "![A bar chart of quarterly sales]" not in out
    assert "_A bar chart of quarterly sales_" in out


def test_existing_local_ref_is_kept(tmp_path: Path) -> None:
    _mk_image(tmp_path, "images/x.webp")
    text = "![alt](images/x.webp)"
    out, n = degrade_missing_image_refs(text, base_dir=tmp_path)
    assert n == 0
    assert out == text


def test_external_ref_is_kept(tmp_path: Path) -> None:
    text = "![alt](https://example.com/x.png) and ![b](data:image/png;base64,AAAA)"
    out, n = degrade_missing_image_refs(text, base_dir=tmp_path)
    assert n == 0
    assert out == text


def test_empty_alt_missing_ref_is_dropped(tmp_path: Path) -> None:
    text = "before ![](images/x.webp) after"
    out, n = degrade_missing_image_refs(text, base_dir=tmp_path)
    assert n == 1
    assert "![]" not in out
    assert "images/x.webp" not in out


def test_base_dir_none_is_noop() -> None:
    text = "![alt](images/x.webp)"
    out, n = degrade_missing_image_refs(text, base_dir=None)
    assert n == 0
    assert out == text


def test_idempotent(tmp_path: Path) -> None:
    text = "![alt](images/x.webp)\n\n![keep](https://e.com/y.png)"
    once, n1 = degrade_missing_image_refs(text, base_dir=tmp_path)
    twice, n2 = degrade_missing_image_refs(once, base_dir=tmp_path)
    assert n1 == 1
    assert n2 == 0
    assert twice == once


def test_angle_wrapped_target_is_resolved(tmp_path: Path) -> None:
    # The splitter angle-wraps targets containing spaces; a missing one still degrades.
    text = "![a caption](<images/my file.webp>)"
    out, n = degrade_missing_image_refs(text, base_dir=tmp_path)
    assert n == 1
    assert "_a caption_" in out


def test_mixed_present_and_missing(tmp_path: Path) -> None:
    _mk_image(tmp_path, "images/here.png")
    text = "![gone](images/gone.png)\n\n![here](images/here.png)\n\n![also gone](images/x.png)"
    out, n = degrade_missing_image_refs(text, base_dir=tmp_path)
    assert n == 2
    assert "![here](images/here.png)" in out  # present ref untouched
    assert "_gone_" in out
    assert "_also gone_" in out


def test_percent_encoded_target_matches_decoded_file(tmp_path: Path) -> None:
    # A ref may be %-encoded (`My%20Fig.png`) while the file on disk is decoded
    # (`My Fig.png`). It must NOT be treated as missing / degraded.
    _mk_image(tmp_path, "images/My Fig.png")
    text = "![real figure](images/My%20Fig.png)"
    out, n = degrade_missing_image_refs(text, base_dir=tmp_path)
    assert n == 0
    assert out == text


def test_ref_file_names_decode_and_drop_query_and_fragment() -> None:
    from pagespeak.services._image_refs import ref_file_names

    assert ref_file_names("images/a.png") == ("a.png",)
    assert ref_file_names("images/my%20shot.png") == ("my%20shot.png", "my shot.png")
    assert ref_file_names("images/q.png?raw=1") == ("q.png?raw=1", "q.png")
    assert ref_file_names("images/f.png#page=2") == ("f.png#page=2", "f.png")
    assert ref_file_names("images/sub/x.png") == ("x.png",)


def test_ref_paths_and_remote_targets() -> None:
    from pagespeak.services._image_refs import ref_file_names, ref_paths

    assert ref_paths("images/my%20shot.png?v=1") == (
        "images/my%20shot.png?v=1",
        "images/my shot.png?v=1",
        "images/my shot.png",
    )
    for remote in (
        "https://cdn.x.com/img/a.png?w=300",
        "HTTP://x/a.png",
        "//cdn/a.png",
        "data:image/png;base64,AA",
    ):
        assert ref_paths(remote) == () and ref_file_names(remote) == ()


def test_degrade_keeps_a_ref_whose_query_or_fragment_names_an_existing_file(tmp_path: Path) -> None:
    from pagespeak.services._image_refs import degrade_missing_image_refs

    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "my shot.png").write_bytes(b"x")
    (tmp_path / "images" / "f.png").write_bytes(b"x")
    md = "![a](images/my%20shot.png?v=1)\n\n![b](images/f.png#page=2)\n\n![c](images/gone.png?v=1)"
    out, n = degrade_missing_image_refs(md, base_dir=tmp_path)
    assert n == 1
    assert "![a](images/my%20shot.png?v=1)" in out and "![b](images/f.png#page=2)" in out
    assert "_c_" in out


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        ("Tap ![the Add button](images/a.png), then tap Done.", True),
        ("![the Add button](images/a.png) adds a layer.", True),
        ("| ![1](images/a.png) | Front camera |", True),
        ("Нажмите ![Добавить](images/a.png).", True),
        ("点按![添加](images/a.png)。", True),
        ("![the Add button](images/a.png)", False),
        ("3. ![the Add button](images/a.png).", False),
        ("| ![one](images/a.png) | ![two](images/b.png) |", False),
        ("Above.\n![the Add button](images/a.png)\nBelow.", False),
        ("![the Add\nbutton](images/a.png)\nBelow.", False),
        ("![the Add\nbutton](images/a.png) adds a layer.", True),
    ],
)
def test_stands_in_a_sentence(markdown: str, expected: bool) -> None:
    """Letters beside the picture decide, once every picture on the line is taken out."""
    assert stands_in_a_sentence(markdown, parse_image_refs(markdown)[0]) is expected


def test_stands_in_a_sentence_reads_the_line_of_the_given_ref() -> None:
    markdown = "Tap ![Add](images/a.png) now.\n\n![Add](images/a.png)\n\nTap ![Add](images/a.png)"
    found = [stands_in_a_sentence(markdown, ref) for ref in parse_image_refs(markdown)]
    assert found == [True, False, True]
