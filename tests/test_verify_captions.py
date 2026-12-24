"""Tests for services._verify_captions — captions present, shared, and doubting their label."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from pagespeak.services._verify_captions import (
    check_captions,
    check_doubting_captions,
    check_shared_captions,
)
from pagespeak.services._verify_doc import VerifyDoc
from pagespeak.services._verify_output import caption_keys_by_image
from pagespeak.utils._phash import compute_phash
from tests.fixtures.pictures import NoAnswer, caption_with, drawing, picture, save_caption

VISION_ON: dict[str, object] = {"diagrams": True}


def _doc(root: Path, master: str, *, flags: dict[str, object] | None = None) -> VerifyDoc:
    root.mkdir(parents=True, exist_ok=True)
    (root / "book.md").write_text(master, encoding="utf-8")
    if flags is not None:
        record = {"resolved_flags": flags}
        (root / ".pagespeak-run.json").write_text(json.dumps(record), encoding="utf-8")
    return VerifyDoc(root, root / "book.md")


def _cache(doc: VerifyDoc, image: Path, caption: str = "A caption.") -> None:
    cache = doc.root / ".vision-cache"
    cache.mkdir(exist_ok=True)
    (cache / f"{compute_phash(image)}.json").write_text(json.dumps({"caption": caption}))


def test_captions_need_vision_on(tmp_path: Path) -> None:
    master = "![Image at a.png (extraction failed).](images/a.png)\n"
    doc = _doc(tmp_path, master, flags={"diagrams": False})
    picture(tmp_path / "images" / "a.png", 0)
    assert check_captions(doc, caption_keys_by_image(doc)).skipped == "vision was off for this run"
    faithful = _doc(tmp_path / "f", master, flags={"diagrams": True, "preserve_alt": True})
    picture(tmp_path / "f" / "images" / "a.png", 0)
    assert "source alt" in (check_captions(faithful, caption_keys_by_image(faithful)).skipped or "")


def test_a_picture_with_no_caption_and_a_bare_label_blocks(tmp_path: Path) -> None:
    master = (
        "![Figure 6.9 image](images/a.png)\n\n![Sidebar 19.4 image](images/b.png)\n\n"
        "![A photo of a lighthouse.](images/c.png)\n"
    )
    doc = _doc(tmp_path, master, flags={"diagrams": True})
    a = picture(tmp_path / "images" / "a.png", 0)
    picture(tmp_path / "images" / "b.png", 1)
    picture(tmp_path / "images" / "c.png", 2)
    _cache(doc, a)

    result = check_captions(doc, caption_keys_by_image(doc))

    assert [f.key for f in result.findings] == ["captions:b.png"]


def test_an_svg_needs_a_caption_like_any_other_picture(tmp_path: Path) -> None:
    master = (
        "![Figure 6.9 image](images/a.svg)\n\n![Sidebar 19.4 image](images/b.svg)\n\n"
        "![A drawing of a lighthouse.](images/c.svg)\n"
    )
    doc = _doc(tmp_path, master, flags={"diagrams": True})
    for i, name in enumerate("abc"):
        drawing(tmp_path / "images" / f"{name}.svg", radius=i)
    save_caption(tmp_path, tmp_path / "images" / "a.svg")

    result = check_captions(doc, caption_keys_by_image(doc))

    assert [(f.key, f.blocking) for f in result.findings] == [("captions:b.svg", True)]


@pytest.mark.parametrize("name", ["a.png", "a.svg", "Figure_6.9-(left).png", "unreadable.png"])
def test_a_picture_whose_caption_call_failed_has_no_caption(tmp_path: Path, name: str) -> None:
    image = tmp_path / "images" / name
    if name.endswith(".svg"):
        drawing(image)
    else:
        picture(image, 0)
    if name.startswith("unreadable"):
        image.write_bytes(b"not an image")
    master = f"![Figure 6.9](<images/{name}>)\n"
    doc = _doc(tmp_path, caption_with(NoAnswer(), tmp_path, master, image), flags=VISION_ON)

    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings

    assert (finding.key, finding.where) == (f"captions:{name}", f"images/{name}")
    assert finding.blocking
    assert finding.message.endswith('the text shows "extraction failed" in its place')


def test_a_failed_caption_is_read_from_the_text_not_from_the_source(tmp_path: Path) -> None:
    """A run leaves the source's own title in the checkpoint beside the text."""
    source = "![Dashboard](images/a.png)\n"
    image = picture(tmp_path / "images" / "a.png", 0)
    doc = _doc(tmp_path, caption_with(NoAnswer(), tmp_path, source, image), flags=VISION_ON)
    (tmp_path / "book.structured.md").write_text(source, encoding="utf-8")

    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings

    assert finding.blocking
    assert finding.message.endswith('the text shows "extraction failed" in its place')


def test_a_failed_caption_at_the_first_use_blocks_whatever_a_later_use_shows(
    tmp_path: Path,
) -> None:
    failed, caption = "Image at a.png (extraction failed).", "A dial with ten marks."
    master = f"![{failed}](images/a.png)\n\n![{caption}](images/a.png)\n"
    doc = _doc(tmp_path, master, flags=VISION_ON)
    picture(tmp_path / "images" / "a.png", 0)

    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings

    assert (finding.key, finding.blocking) == ("captions:a.png", True)
    assert finding.message.endswith('the text shows "extraction failed" in its place')


def test_a_failure_text_saved_as_a_caption_is_no_caption(tmp_path: Path) -> None:
    """Rebuilding from the saved captions shows it again, so the finding names the file."""
    failed = "Image at a.png (description unavailable)."
    doc = _doc(tmp_path, f"![{failed}](images/a.png)\n", flags=VISION_ON)
    a = picture(tmp_path / "images" / "a.png", 0)
    _cache(doc, a, failed)

    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings

    assert finding.blocking
    assert finding.message.endswith(
        'the text shows "description unavailable" in its place; '
        f"its saved caption, .vision-cache/{compute_phash(a)}.json, is a failed one too: "
        "delete that file, then run vision again"
    )


def test_a_failed_caption_says_what_its_own_saved_file_holds(tmp_path: Path) -> None:
    """Deleting a good caption loses it, so only a failed one is named for deleting."""
    good, about = "A valve, side view.", "A dialog. Image at left is blank (extraction failed)."
    about_too = "A menu. Image at right is grey (description unavailable)."
    pictures = [picture(tmp_path / "images" / f"{i}.png", i) for i in range(3)]
    drawings = [drawing(tmp_path / "images" / f"{i}.svg", radius=i) for i in range(4)]
    shown = [*["extraction failed", "description unavailable"] * 3, "extraction failed"]
    images = [*pictures, *drawings]
    master = "".join(
        f"![Image at {image.name} ({why}).](images/{image.name})\n\n"
        for image, why in zip(images, shown, strict=True)
    )
    doc = _doc(tmp_path, master, flags=VISION_ON)
    save_caption(tmp_path, pictures[0], "Image at 0.png (description unavailable).")
    save_caption(tmp_path, pictures[1], good)
    save_caption(tmp_path, drawings[0], "Image at 0.svg (extraction failed).")
    save_caption(tmp_path, drawings[1], about)
    save_caption(tmp_path, drawings[3], about_too)
    png = [f".vision-cache/{compute_phash(p)}.json" for p in pictures]
    svg = [f".vision-cache/svg-{hashlib.sha256(d.read_bytes()).hexdigest()}.json" for d in drawings]

    found = check_captions(doc, caption_keys_by_image(doc)).findings

    failed_too = "is a failed one too: delete that file, then run vision again"
    good_one = "holds a caption the text does not show: rebuild the text from the saved captions"
    assert [(f.where, f.message.split(" in its place")) for f in found] == [
        (f"images/{image.name}", [f'picture has no caption: the text shows "{why}"', clause])
        for image, why, clause in zip(
            images,
            shown,
            [
                f"; its saved caption, {png[0]}, {failed_too}",
                f"; {png[1]} {good_one}",
                "",
                f"; its saved caption, {svg[0]}, {failed_too}",
                f"; {svg[1]} {good_one}",
                "",
                f"; {svg[3]} {good_one}",
            ],
            strict=True,
        )
    ]
    assert all(f.blocking for f in found)


def test_the_good_caption_of_an_identical_picture_is_not_named_for_deleting(tmp_path: Path) -> None:
    good = "A valve, side view."
    master = f"![{good}](images/a.png)\n\n![Image at b.png (extraction failed).](images/b.png)\n"
    doc = _doc(tmp_path, master, flags=VISION_ON)
    a = picture(tmp_path / "images" / "a.png", 0)
    shutil.copy(a, tmp_path / "images" / "b.png")
    save_caption(tmp_path, a, good)

    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings

    assert (finding.key, finding.blocking) == ("captions:b.png", True)
    assert finding.message.endswith(
        f"; .vision-cache/{compute_phash(a)}.json holds a caption the text does not show: "
        "rebuild the text from the saved captions"
    )


def test_a_failed_caption_that_names_an_identical_picture_is_named_for_deleting(
    tmp_path: Path,
) -> None:
    """Two identical pictures share one saved file, and its words name one of them."""
    master = "".join(
        f"![Image at {n} (extraction failed).](images/{n})\n\n" for n in ("a.png", "b.png")
    )
    doc = _doc(tmp_path, master, flags=VISION_ON)
    a = picture(tmp_path / "images" / "a.png", 0)
    shutil.copy(a, tmp_path / "images" / "b.png")
    save_caption(tmp_path, a, "Image at a.png (description unavailable).")

    found = check_captions(doc, caption_keys_by_image(doc)).findings

    clause = (
        f"; its saved caption, .vision-cache/{compute_phash(a)}.json, is a failed one too: "
        "delete that file, then run vision again"
    )
    assert [(f.key, f.message.partition(" in its place")[2]) for f in found] == [
        ("captions:a.png", clause),
        ("captions:b.png", clause),
    ]


@pytest.mark.parametrize(("before", "after"), [(" ", ""), ("", "\n")])
def test_white_space_round_a_saved_failure_text_does_not_hide_it(
    tmp_path: Path, before: str, after: str
) -> None:
    doc = _doc(tmp_path, "![Image at a.png (extraction failed).](images/a.png)\n", flags=VISION_ON)
    a = picture(tmp_path / "images" / "a.png", 0)
    _cache(doc, a, f"{before}Image at a.png (description unavailable).{after}")

    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings

    assert finding.message.endswith(
        f"; its saved caption, .vision-cache/{compute_phash(a)}.json, is a failed one too: "
        "delete that file, then run vision again"
    )


def test_a_folder_named_like_a_saved_caption_is_not_one(tmp_path: Path) -> None:
    doc = _doc(tmp_path, "![Image at a.png (extraction failed).](images/a.png)\n", flags=VISION_ON)
    a = picture(tmp_path / "images" / "a.png", 0)
    (tmp_path / ".vision-cache" / f"{compute_phash(a)}.json").mkdir(parents=True)

    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings

    assert finding.message.endswith('the text shows "extraction failed" in its place')


def test_a_picture_shown_with_a_caption_passes_whatever_is_saved_for_it(tmp_path: Path) -> None:
    doc = _doc(tmp_path, "![A valve, side view.](images/a.png)\n", flags=VISION_ON)
    a = picture(tmp_path / "images" / "a.png", 0)
    save_caption(tmp_path, a, "Image at a.png (extraction failed).")
    assert check_captions(doc, caption_keys_by_image(doc)).findings == ()


@pytest.mark.parametrize(
    "held",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"Image at a.png (extraction failed).", id="not-json"),
        pytest.param(b'["Image at a.png (extraction failed)."]', id="not-an-object"),
        pytest.param(b'{"mermaid": null}', id="no-caption"),
        pytest.param(b'{"caption": null}', id="null"),
        pytest.param(b'{"caption": " \\n"}', id="blank"),
        pytest.param(b'{"caption": ["Image at a.png (extraction failed)."]}', id="a-list"),
        pytest.param(b'{"caption": "Caf\xe9"}', id="not-utf-8"),
        pytest.param(b'{"caption": ' + b"1" * 5000 + b"}", id="number-too-long"),
        pytest.param(b'{"caption": ' + b"[" * 100_000, id="nested-too-deep"),
    ],
)
def test_a_saved_file_that_holds_no_caption_is_named_and_no_more(
    tmp_path: Path, held: bytes
) -> None:
    doc = _doc(tmp_path, "![Image at a.png (extraction failed).](images/a.png)\n", flags=VISION_ON)
    a = picture(tmp_path / "images" / "a.png", 0)
    saved = tmp_path / ".vision-cache" / f"{compute_phash(a)}.json"
    saved.parent.mkdir()
    saved.write_bytes(held)

    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings

    assert finding.blocking
    assert finding.message.endswith(
        f'"extraction failed" in its place; its saved caption is .vision-cache/{saved.name}'
    )


def test_a_caption_about_a_failure_is_a_caption(tmp_path: Path) -> None:
    alts = [
        "Image at the top: an unzip error (extraction failed). Three files are listed.",
        "Installer window. Image at left is blank (extraction failed).",
        "Image at a.png shows a dialog that reads extraction failed.",
    ]
    master = "".join(f"![{alt}](images/{i}.png)\n\n" for i, alt in enumerate(alts))
    doc = _doc(tmp_path, master, flags=VISION_ON)
    for i in range(len(alts)):
        picture(tmp_path / "images" / f"{i}.png", i)
    assert check_captions(doc, caption_keys_by_image(doc)).findings == ()


def test_a_picture_nothing_can_read_is_a_note(tmp_path: Path) -> None:
    doc = _doc(tmp_path, "![Figure 6.9 image](images/a.png)\n", flags={"diagrams": True})
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.png").write_bytes(b"not an image")
    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings
    assert "could not read this picture" in finding.message
    assert not finding.blocking


def test_a_picture_outside_the_document_folder_is_named_by_its_path(tmp_path: Path) -> None:
    outside = picture(tmp_path / "elsewhere" / "pic.png", 0)
    doc = _doc(tmp_path / "book", f"![Figure 2.1 image]({outside})\n", flags={"diagrams": True})
    (finding,) = check_captions(doc, caption_keys_by_image(doc)).findings
    assert finding.where == str(outside)


def test_two_titles_sharing_one_picture_hash_block(tmp_path: Path) -> None:
    caption = "Table 7.2 panel: the cached caption"
    master = (
        f"![{caption}](images/a.png)\n\n![{caption}](images/b.png)\n\n![{caption}](images/c.png)\n"
    )
    doc = _doc(tmp_path, master, flags={"diagrams": True})
    a = picture(tmp_path / "images" / "a.png", 0)
    shutil.copy(a, tmp_path / "images" / "b.png")
    shutil.copy(a, tmp_path / "images" / "c.png")
    (tmp_path / "book.structured.md").write_text(
        "![Table 7.2 panel](images/a.png)\n![Table 7.3 panel](images/b.png)\n![Table 7.2 panel](images/c.png)\n",
        encoding="utf-8",
    )

    result = check_shared_captions(doc, caption_keys_by_image(doc))

    assert len(result.findings) == 1
    assert "Table 7.2 panel" in result.findings[0].message
    assert "Table 7.3 panel" in result.findings[0].message


def test_every_shared_caption_group_is_reported(tmp_path: Path) -> None:
    titles = {"a": "Table 7.2", "b": "Table 7.3", "c": "Figure 2.1", "d": "Figure 2.2"}
    shown = {
        "a": "Table 7.2 panel",
        "b": "Table 7.2 panel",
        "c": "Figure 2.1 shows",
        "d": "Figure 2.1 shows",
    }
    doc = _doc(
        tmp_path,
        "".join(f"![{shown[n]}](images/{n}.png)\n\n" for n in "abcd"),
        flags={"diagrams": True},
    )
    for i, n in enumerate("abcd"):
        picture(tmp_path / "images" / f"{n}.png", i // 2)
    (tmp_path / "book.structured.md").write_text(
        "".join(f"![{titles[n]}](images/{n}.png)\n" for n in "abcd"), encoding="utf-8"
    )
    assert len(check_shared_captions(doc, caption_keys_by_image(doc)).findings) == 2


def test_two_descriptions_of_one_photo_may_share_a_caption(tmp_path: Path) -> None:
    caption = "A lighthouse photographed at dusk."
    doc = _doc(
        tmp_path,
        f"![{caption}](images/a.png)\n\n![{caption}](images/b.png)\n",
        flags={"diagrams": True},
    )
    a = picture(tmp_path / "images" / "a.png", 0)
    shutil.copy(a, tmp_path / "images" / "b.png")
    (tmp_path / "book.structured.md").write_text(
        "![A lighthouse at dusk.](images/a.png)\n![A coastal lighthouse.](images/b.png)\n",
        encoding="utf-8",
    )
    assert check_shared_captions(doc, caption_keys_by_image(doc)).findings == ()


def test_identical_pictures_that_kept_their_own_text_are_fine(tmp_path: Path) -> None:
    """With no caption injected, each picture still shows its own description."""
    doc = _doc(
        tmp_path, "![Graph A](images/a.png)\n\n![Graph B](images/b.png)\n", flags={"diagrams": True}
    )
    a = picture(tmp_path / "images" / "a.png", 0)
    shutil.copy(a, tmp_path / "images" / "b.png")
    (tmp_path / "book.structured.md").write_text(
        "![Graph A](images/a.png)\n![Graph B](images/b.png)\n", encoding="utf-8"
    )
    assert check_shared_captions(doc, caption_keys_by_image(doc)).findings == ()


def test_one_title_on_two_identical_pictures_is_fine(tmp_path: Path) -> None:
    doc = _doc(tmp_path, "![x](images/a.png)\n\n![x](images/b.png)\n", flags={"diagrams": True})
    a = picture(tmp_path / "images" / "a.png", 0)
    shutil.copy(a, tmp_path / "images" / "b.png")
    (tmp_path / "book.structured.md").write_text(
        "![Figure 2](images/a.png)\n![Figure 2](images/b.png)\n", encoding="utf-8"
    )
    assert check_shared_captions(doc, caption_keys_by_image(doc)).findings == ()


def test_shared_captions_need_the_pre_vision_titles(tmp_path: Path) -> None:
    doc = _doc(tmp_path, "![x](images/a.png)\n", flags={"diagrams": True})
    assert check_shared_captions(doc, caption_keys_by_image(doc)).skipped is not None


def test_a_caption_that_doubts_its_label_is_a_note(tmp_path: Path) -> None:
    """Read from wording alone, a doubt is a guess: it never fails a document."""
    master = (
        "![Gear. The image shows a pulley, which does not match the label.](images/a.png)\n\n"
        "![Valve. Side view of the valve rather than the pump housing.](images/b.png)\n\n"
        "![Motor. Front view.](images/c.png)\n\n"
        "![Dialog. The existing description (the Save button) is wrong: this is the Export dialog.](images/d.png)\n\n"
        "![Knob. The source label reads Low, consistent with the source description.](images/e.png)\n\n"
        '![Crate. The label reads "FRAGILE", but the address is hidden.](images/f.png)\n\n'
        "![Chart. Peaks are not consistently followed by troughs.](images/g.png)\n"
    )
    doc = _doc(tmp_path, master, flags={"diagrams": True})

    result = check_doubting_captions(doc)

    assert [f.key for f in result.findings] == [
        "doubting_captions:a.png",
        "doubting_captions:d.png",
    ]
    assert not any(f.blocking for f in result.findings)


@pytest.mark.parametrize(
    ("caption", "doubts"),
    [
        ("The source description identifies this as a pump (incorrectly).", True),
        ("The original caption calls this a pump (but it is clearly a valve).", True),
        ("The provided label says pump (it is not).", True),
        ("The source description says this is a pump. It is actually a valve.", True),
        (
            "Consistent with the source description, the knob is set to Low but the dial is unlit.",
            False,
        ),
        ("As the original caption notes, the valve does not close fully.", False),
        ("The 2019 bar looks more like a spike than a trend.", False),
        ("The curve actually shows a decline after 2010.", False),
        ("Output travels through the stalks (the original caption adds: not shown).", False),
    ],
)
def test_a_doubt_is_one_about_the_given_description(
    tmp_path: Path, caption: str, doubts: bool
) -> None:
    doc = _doc(tmp_path, f"![Part. {caption}](images/a.png)\n", flags={"diagrams": True})
    assert bool(check_doubting_captions(doc).findings) is doubts


def test_a_camera_file_name_does_not_describe_a_picture(tmp_path: Path) -> None:
    master = "".join(
        f"![{alt}](images/{i}.png)\n\n"
        for i, alt in enumerate(["IMG_2034", "image001", "DSC00123", "Untitled-1", "Lighthouse"])
    )
    doc = _doc(tmp_path, master, flags={"diagrams": True})
    for i in range(5):
        picture(tmp_path / "images" / f"{i}.png", i % 3)
    keys = [f.key for f in check_captions(doc, caption_keys_by_image(doc)).findings]
    assert keys == [f"captions:{i}.png" for i in range(4)]


def test_a_camera_or_screenshot_name_with_spaces_does_not_describe_a_picture(
    tmp_path: Path,
) -> None:
    alts = [
        "IMG 2034",
        "DSC 0042",
        "Screen Shot 2019-03-04 at 3.15.42 PM.png",
        "Untitled 3",
        "A lighthouse at dusk",
    ]
    master = "".join(f"![{alt}](images/{i}.png)\n\n" for i, alt in enumerate(alts))
    doc = _doc(tmp_path, master, flags={"diagrams": True})
    for i in range(len(alts)):
        picture(tmp_path / "images" / f"{i}.png", i % 3)
    keys = [f.key for f in check_captions(doc, caption_keys_by_image(doc)).findings]
    assert keys == [f"captions:{i}.png" for i in range(4)]


def test_a_name_or_a_year_beside_one_word_still_describes_a_picture(tmp_path: Path) -> None:
    alts = [
        "Apollo 11",
        "Route 66",
        "Lighthouse, 1902",
        "Photo 3 of the lighthouse",
        "Boeing 747",
        "Screenshot 2024-01-02 at 10.11.12",
    ]
    master = "".join(f"![{alt}](images/{i}.png)\n\n" for i, alt in enumerate(alts))
    doc = _doc(tmp_path, master, flags={"diagrams": True})
    for i in range(len(alts)):
        picture(tmp_path / "images" / f"{i}.png", i % 3)
    keys = [f.key for f in check_captions(doc, caption_keys_by_image(doc)).findings]
    assert keys == ["captions:5.png"]


def test_a_caption_quoting_its_printed_caption_does_not_doubt_it(tmp_path: Path) -> None:
    """A "not" inside a parenthetical aside quotes the printed caption; it disputes nothing."""
    master = (
        "![Pathways. The original caption notes that light travels through the outer lens rings (not shown).](images/a.png)\n\n"
        "![Valve. The original caption says pump, but this is not a pump.](images/b.png)\n\n"
        "![Chart. A tower 40 m tall (not 30 as the source description stated).](images/c.png)\n"
    )
    doc = _doc(tmp_path, master, flags={"diagrams": True})
    keys = [f.key for f in check_doubting_captions(doc).findings]
    assert keys == ["doubting_captions:b.png", "doubting_captions:c.png"]
