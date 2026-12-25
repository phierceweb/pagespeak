"""Tests for services._vision_inject."""

from __future__ import annotations

from pathlib import Path

import pytest

from pagespeak.models._models import Diagram
from pagespeak.services._vision_inject import inject_diagrams


def test_inject_matches_an_encoded_ref_and_a_name_holding_a_hash() -> None:
    def diagram(name: str) -> Diagram:
        return Diagram(
            image_path=Path(name), caption=f"cap {name}", mermaid=None, diagram_type=None
        )

    md = "![x](images/my%20shot.png)\n\n![y](images/C#.png)"
    out = inject_diagrams(md, {"my shot.png": diagram("my shot.png"), "C#.png": diagram("C#.png")})
    assert "![cap my shot.png](images/my%20shot.png)" in out
    assert "![cap C#.png](images/C#.png)" in out


# ── a small named picture in a sentence keeps the source's name ────────────

_CAPTION = "the Move button: a small folder icon."


@pytest.fixture
def icon(tmp_path) -> Path:
    from PIL import Image

    path = tmp_path / "folder.png"
    Image.new("L", (60, 60), 255).save(path)
    return path


def _inject(markdown: str, picture: Path, caption: str = _CAPTION, **kwargs: object) -> str:
    diagram = Diagram(image_path=picture, caption=caption, mermaid=None, diagram_type=None)
    return inject_diagrams(markdown, {picture.name: diagram}, **kwargs)  # type: ignore[arg-type]


def test_each_use_of_one_picture_reads_its_own_name(icon: Path) -> None:
    out = _inject(
        "Tap ![the Archive button](images/folder.png), then tap Done.\n\n"
        "Tap ![the Move button](images/folder.png) to move it.\n\n"
        "| ![the Files icon](images/folder.png) | Your files |",
        icon,
    )
    assert out == (
        "Tap ![the Archive button: a small folder icon.](images/folder.png), then tap Done.\n\n"
        "Tap ![the Move button: a small folder icon.](images/folder.png) to move it.\n\n"
        "| ![the Files icon: a small folder icon.](images/folder.png) | Your files |"
    )


@pytest.mark.parametrize(
    "markdown",
    [
        "![the Archive button](images/folder.png)",
        "2. ![the Archive button](images/folder.png)",
        "Tap ![](images/folder.png) to move it.",
        "Tap ![mouseleft](images/folder.png) to move it.",
        "Tap ![User-added image](images/folder.png) to move it.",
    ],
)
def test_a_use_with_no_sentence_or_no_name_reads_the_caption(icon: Path, markdown: str) -> None:
    assert f"![{_CAPTION}](images/folder.png)" in _inject(markdown, icon)


def test_a_larger_or_missing_picture_reads_the_caption(tmp_path) -> None:
    from PIL import Image

    large = tmp_path / "large.png"
    Image.new("L", (640, 60), 255).save(large)
    for picture in (large, tmp_path / "gone.png"):
        out = _inject(f"Tap ![the Archive button](images/{picture.name}) now.", picture)
        assert out == f"Tap ![{_CAPTION}](images/{picture.name}) now."


def test_an_icon_is_at_most_200_pixels_by_default(tmp_path) -> None:
    from PIL import Image

    for side, text in ((200, "the Archive button: a small folder icon."), (201, _CAPTION)):
        picture = tmp_path / f"side{side}.png"
        Image.new("L", (side, side), 255).save(picture)
        out = _inject(f"Tap ![the Archive button](images/{picture.name}) now.", picture)
        assert out == f"Tap ![{text}](images/{picture.name}) now."


def test_icon_size_env_var(icon: Path, monkeypatch) -> None:
    markdown = "Tap ![the Archive button](images/folder.png) now."
    named = "Tap ![the Archive button: a small folder icon.](images/folder.png) now."
    as_saved = f"Tap ![{_CAPTION}](images/folder.png) now."
    for value, expected in (("0", as_saved), ("-1", as_saved), ("59", as_saved), ("60", named)):
        monkeypatch.setenv("PAGESPEAK_ICON_MAX_PX", value)
        assert _inject(markdown, icon) == expected, value


def test_a_failed_call_is_written_as_it_is(icon: Path) -> None:
    failed = "Image at folder.png (extraction failed)."
    out = _inject("Tap ![Archive](images/folder.png) now.", icon, caption=failed)
    assert out == f"Tap ![{failed}](images/folder.png) now."


def test_preserve_alt_keeps_the_source_text_alone(icon: Path) -> None:
    markdown = "Tap ![the Archive button](images/folder.png) now."
    assert _inject(markdown, icon, preserve_alt=True) == markdown


def test_the_name_keeps_the_sources_escapes_and_the_caption_is_escaped(icon: Path) -> None:
    out = _inject(
        r"Press ![the \[ key](images/folder.png) now.", icon, caption="Gray cap\nshowing [ only."
    )
    assert out == r"Press ![the \[ key: Gray cap showing ( only.](images/folder.png) now."


def test_a_pictures_size_is_read_once(icon: Path, monkeypatch) -> None:
    from pagespeak.services import _picture_name

    read: list[Path] = []
    monkeypatch.setattr(_picture_name, "is_icon", lambda path, px: (read.append(path), True)[1])
    _inject("Tap ![Archive](images/folder.png) or ![Files](images/folder.png) now.", icon)
    assert read == [icon]


def test_a_named_diagram_keeps_its_mermaid_block(icon: Path) -> None:
    diagram = Diagram(
        image_path=icon, caption=_CAPTION, mermaid="graph TD; A-->B", diagram_type="flowchart"
    )
    out = inject_diagrams("See ![Archive](images/folder.png) here.", {icon.name: diagram})
    assert out.startswith("See ![Archive: a small folder icon.](images/folder.png)\n\n```mermaid")


def test_alt_text_by_basename_stays_importable() -> None:
    from pagespeak.services import _diagrams, _image_refs, _vision_inject

    assert _vision_inject.alt_text_by_basename is _image_refs.alt_text_by_basename
    assert _diagrams.alt_text_by_basename is _image_refs.alt_text_by_basename
