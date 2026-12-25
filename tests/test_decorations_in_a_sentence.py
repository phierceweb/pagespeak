"""A repeated picture inside a sentence leaves its text behind (services._decorations)."""

from __future__ import annotations

import pytest

from pagespeak.services._decorations import (
    DEFAULT_DECORATION_THRESHOLD,
    _strip_decoration_refs,
    detect_and_strip_decorations,
)
from pagespeak.services._image_refs import parse_image_refs, ref_file_names


def _strip_repeats(markdown: str) -> str:
    """`markdown` with every picture in it treated as a near-exact repeat."""
    names = {ref_file_names(ref.target)[-1] for ref in parse_image_refs(markdown)}
    return _strip_decoration_refs(markdown, names, names)


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        (
            "Tap ![the Customize button](images/i1.png), then tap Customize.",
            "Tap _the Customize button_, then tap Customize.",
        ),
        (
            "Tap ![the Info\u00a0button](images/i1.png) or ![ Back ](images/i2.png).",
            "Tap _the Info\u00a0button_ or _Back_.",
        ),
        (
            "| ![1](images/n1.png) | Front camera | ![2](images/n2.png) | Side button |",
            "| _1_ | Front camera | _2_ | Side button |",
        ),
        (
            "Click ![Options](images/i1.png)![More](images/i2.png) and wait.",
            "Click _Options_ _More_ and wait.",
        ),
        # Not only names: a word in small letters, a text longer than a name.
        ("Press ![mouseleft](images/i1.png) to draw.", "Press _mouseleft_ to draw."),
        (
            "Click ![the button at the far right end of the bar above the list of pages](images/i1.png).",
            "Click _the button at the far right end of the bar above the list of pages_.",
        ),
    ],
)
def test_repeat_in_a_sentence_leaves_its_text(markdown: str, expected: str) -> None:
    assert _strip_repeats(markdown) == expected


@pytest.mark.parametrize("alt", ["", "User-added image", "icon_add.png", "IMG_2034", "→"])
def test_repeat_in_a_sentence_whose_text_says_nothing_goes(alt: str) -> None:
    assert _strip_repeats(f"Tap ![{alt}](images/i1.png) to add.") == "Tap  to add."


def test_repeat_beside_nothing_but_pictures_goes() -> None:
    row = "| ![the Add button](images/i1.png) | ![the Edit button](images/i2.png) |"
    assert _strip_repeats(row) == "|  |  |"


def test_a_button_saved_as_a_file_per_use_keeps_its_name(tmp_path) -> None:
    """One icon file per use looks like a logo per page; the sentences must keep the name,
    and the logo alone on its line must still go."""
    from PIL import Image, ImageDraw

    images = []
    lines = []
    for i in range(DEFAULT_DECORATION_THRESHOLD + 1):
        icon, logo = tmp_path / f"icon{i}.png", tmp_path / f"logo{i}.png"
        im = Image.new("L", (40, 40), 255)
        ImageDraw.Draw(im).ellipse([8, 8, 30, 30], outline=0, width=4)
        im.save(icon)
        im = Image.new("L", (200, 60), 255)
        ImageDraw.Draw(im).rectangle([4, 4, 90, 56], fill=0)
        im.save(logo)
        images += [icon, logo]
        lines += [f"Tap ![the Add button](images/{icon.name}), then tap Done {i}."]
        lines += [f"![Company logo](images/{logo.name})"]
    out = detect_and_strip_decorations("\n\n".join(lines), images=images)
    assert "![" not in out
    assert "Company logo" not in out
    assert out.count("Tap _the Add button_, then tap Done") == DEFAULT_DECORATION_THRESHOLD + 1
