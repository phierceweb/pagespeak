"""Tests for services._picture_name: which source texts are names, and what a use reads."""

from __future__ import annotations

from pathlib import Path

import pytest

from pagespeak.services._picture_name import is_name, named_text

_TWELVE = "Show the hidden tracks of every open song in the main window"


@pytest.mark.parametrize(
    "text",
    [
        "the Archive button",
        "Archive",
        "iCloud",
        "the row handle",
        "the Add\u00a0button",
        "a dark green oval",
        _TWELVE,
    ],
)
def test_is_name_accepts(text: str) -> None:
    assert is_name(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "7",
        "mouseleft",
        "PLACEHOLDER",
        "User-added image",
        "icon_add.png",
        f"{_TWELVE} pane",
        "the Edit button: a gray pencil icon",
        "An image of a gear",
        "photo showing a gear",
        "The diagram of a gear",
        "A gray gear AI-generated content may be incorrect.",
        "A gear Description automatically generated",
    ],
)
def test_is_name_refuses(text: str) -> None:
    assert not is_name(text)


@pytest.mark.parametrize(
    ("source", "caption", "expected"),
    [
        # The caption opens with another name: the source's goes in its place.
        (
            "the Archive button",
            "the Move button: a small folder icon.",
            "the Archive button: a small folder icon.",
        ),
        (
            "the Archive button",
            "The Move button (a small folder icon).",
            "the Archive button (a small folder icon).",
        ),
        (
            "the Archive button",
            "A Missing File icon, drawn as a folder.",
            "the Archive button, drawn as a folder.",
        ),
        (
            "the Archive button",
            "the Move button in the toolbar: a folder.",
            "the Archive button: a folder.",
        ),
        (
            "the Archive button",
            "the Move to Another Shared Team Folder Now button: a folder.",
            "the Archive button: a folder.",
        ),
        ("Tube", "Analog: a small dial.", "Tube: a small dial."),
        ("the row handle", "Small round icon: a gray ring.", "the row handle: a gray ring."),
        # It names nothing: the source's name goes in front.
        (
            "the Edit button",
            "Gray pencil icon, tip at the lower left.",
            "the Edit button: Gray pencil icon, tip at the lower left.",
        ),
        (
            "the Edit button",
            "a pencil that stands on its tip beside a long ruler icon: gray.",
            "the Edit button: a pencil that stands on its tip beside a long ruler icon: gray.",
        ),
        # It is nothing but a name.
        ("the Archive button", "the Move button.", "the Archive button"),
        # Same words, whatever the case, spacing, punctuation and articles: as it was.
        ("the WiFi button", "The Wi-Fi button: three arcs.", "The Wi-Fi button: three arcs."),
        ("Archive", "the Archive button: a folder.", "the Archive button: a folder."),
        ("AddToMyList", "Add to my list: a plus sign.", "Add to my list: a plus sign."),
        ("the Arc button", "the Archive button: a folder.", "the Arc button: a folder."),
        # The same words further on are not an opening.
        ("the Marker button", "the Add Marker button: a flag.", "the Marker button: a flag."),
        (
            "the volume slider",
            "Blue speaker icon, shown next to the volume slider.",
            "the volume slider: Blue speaker icon, shown next to the volume slider.",
        ),
        # An opening name runs to its colon; an arrow is a name too.
        (
            "the Layout button",
            "the Grid button button: a gray grid.",
            "the Layout button: a gray grid.",
        ),
        (
            "the Forward button",
            "the Next arrow: a small triangle.",
            "the Forward button: a small triangle.",
        ),
        # A closing clause that names a control goes, unless the caption opened with the name.
        (
            "the Silence button",
            "Crossed-out speaker, shown as the Mute button.",
            "the Silence button: Crossed-out speaker.",
        ),
        (
            "the Silence button",
            "Crossed-out speaker for the Mute or the Quiet Mode button.",
            "the Silence button: Crossed-out speaker for the Mute or the Quiet Mode button.",
        ),
        (
            "the Silence button",
            "Crossed-out speaker for the Mute button or the Quiet Mode button.",
            "the Silence button: Crossed-out speaker.",
        ),
        (
            "the Network icon",
            "Three gray arcs, shown as the Wi-Fi status menu icon.",
            "the Network icon: Three gray arcs.",
        ),
        (
            "the Insert button",
            "Light blue circle, the Add Column button or Add Row button.",
            "the Insert button: Light blue circle.",
        ),
        (
            "the Silence button",
            "Gray speaker, the Mute button above a small dot.",
            "the Silence button: Gray speaker, the Mute button above a small dot.",
        ),
        (
            "the Silence button",
            "The silence button: a speaker, used for the Mute button.",
            "The silence button: a speaker, used for the Mute button.",
        ),
        # Spaces joined, a final full stop dropped, nothing else touched.
        (" the  Add\u00a0button. ", "Gray plus sign.", "the Add button: Gray plus sign."),
    ],
)
def test_named_text(source: str, caption: str, expected: str) -> None:
    assert named_text(source, caption) == expected


@pytest.mark.parametrize(
    ("caption", "expected"),
    [
        # A later sentence goes whole; the ones around it stay.
        (
            "Gray arrow. It does not match the existing description. It points left.",
            "the Open button: Gray arrow. It points left.",
        ),
        (
            'Gray arrow. The "Open button" description is not confirmed here.',
            "the Open button: Gray arrow.",
        ),
        ("Gray arrow. This doesn't look like an open door.", "the Open button: Gray arrow."),
        (
            "Gray arrow. It shows no door, so the existing description may be wrong.",
            "the Open button: Gray arrow.",
        ),
        # The first keeps what stands before its last comma or semicolon ahead of the talk.
        (
            "Gray arrow, pointing left, though the source text says otherwise.",
            "the Open button: Gray arrow, pointing left.",
        ),
        (
            "Gray arrow; the given label names a door, not an arrow.",
            "the Open button: Gray arrow.",
        ),
        # With neither, nothing is left of it.
        ("The image does not match the source description.", "the Open button"),
        ("The Open button, as the source caption says.", "The Open button."),
    ],
)
def test_named_text_drops_talk_about_the_given_text(caption: str, expected: str) -> None:
    assert named_text("the Open button", caption) == expected


def test_named_text_keeps_the_pictures_own_text_and_labels() -> None:
    look = "Gray page with a title, a text label and a caption, like a document."
    assert named_text("the Open button", look) == f"the Open button: {look}"


def _picture(path: Path, size: tuple[int, int]) -> Path:
    from PIL import Image

    Image.new("L", size, 255).save(path)
    return path


@pytest.mark.parametrize(
    ("size", "expected"),
    [((200, 200), True), ((201, 40), False), ((40, 201), False), ((600, 600), False)],
)
def test_an_icon_is_small_on_both_sides(tmp_path, size, expected) -> None:
    from pagespeak.services._picture_name import is_icon

    assert is_icon(_picture(tmp_path / "a.png", size), 200) is expected


def test_a_picture_whose_size_cannot_be_read_is_no_icon(tmp_path, monkeypatch) -> None:
    from PIL import Image

    from pagespeak.services._picture_name import is_icon

    svg = tmp_path / "a.svg"
    svg.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    assert not is_icon(svg, 200)
    assert not is_icon(tmp_path / "gone.png", 200)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)  # the picture is now a "bomb" to Pillow
    assert not is_icon(_picture(tmp_path / "b.png", (100, 100)), 200)
