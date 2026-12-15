"""Tests for services/_deliver_paths.py: the destination folders delivery makes and removes."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from pw_foundation.exceptions import InvalidInputError

from pagespeak.services._deliver import DeliveryResult, deliver, strip_for_delivery
from pagespeak.services._deliver_paths import make_destination, named_folder

from .fixtures.delivered_docs import (
    _MASTER,
    _make_doc,
    _outside_the_corpus,  # noqa: F401  autouse, applies once imported
)


def test_make_destination_returns_only_the_folders_it_made(tmp_path: Path) -> None:
    (tmp_path / "new").mkdir()
    made = make_destination(tmp_path / "new" / "a" / "b")
    assert made == [tmp_path / "new" / "a", tmp_path / "new" / "a" / "b"]
    assert make_destination(tmp_path / "new" / "a" / "b") == []


def test_a_refused_delivery_removes_only_the_folders_it_made(tmp_path: Path) -> None:
    src = tmp_path / "out" / "doc"
    (src / "sections").mkdir(parents=True)
    (src / "doc.md").write_text("# Doc\n", encoding="utf-8")
    (tmp_path / "new").mkdir()
    (tmp_path / "new" / "keep.txt").write_text("k", encoding="utf-8")
    dest = tmp_path / "new" / "a" / "b" / "doc"
    (src / "sections" / "away").symlink_to(dest, target_is_directory=True)

    with pytest.raises(InvalidInputError, match="leads to"):
        strip_for_delivery(src, dest)

    assert sorted(p.name for p in (tmp_path / "new").iterdir()) == ["keep.txt"]


def test_a_source_with_no_document_leaves_no_destination_behind(tmp_path: Path) -> None:
    src = tmp_path / "out" / "empty"
    src.mkdir(parents=True)
    dest = tmp_path / "delivery" / "empty"

    assert deliver(src, dest).documents == 0
    assert not (tmp_path / "delivery").exists()


def test_a_destination_spelled_through_a_folder_not_made_yet_is_that_folder(tmp_path: Path) -> None:
    src = tmp_path / "out" / "doc"
    src.mkdir(parents=True)
    (src / "doc.md").write_text("# Doc\n", encoding="utf-8")
    keep = tmp_path / "keep"
    keep.mkdir()
    (keep / "mine.txt").write_text("m", encoding="utf-8")

    strip_for_delivery(src, keep / "a" / "..")

    assert [p.name for p in keep.iterdir()] == ["doc.md"]


def _delivered_before(root: Path) -> tuple[Path, Path]:
    """A source, and an earlier delivery of it that holds one picture since replaced."""
    src, dest = root / "out" / "doc", root / "delivery" / "doc"
    for folder, picture in ((src, "new.png"), (dest, "old.png")):
        (folder / "images").mkdir(parents=True)
        (folder / "doc.md").write_text("# Doc\n", encoding="utf-8")
        (folder / "images" / picture).write_bytes(picture.encode())
    return src, dest


def _tree(root: Path) -> dict[str, bytes | str | None]:
    return {
        str(p.relative_to(root)): f"-> {p.readlink()}"
        if p.is_symlink()
        else (None if p.is_dir() else p.read_bytes())
        for p in root.rglob("*")
    }


@pytest.mark.parametrize("run", [strip_for_delivery, deliver])
def test_an_existing_delivery_reached_through_a_missing_folder_is_refilled(
    tmp_path: Path, run: Callable[[Path, Path], DeliveryResult]
) -> None:
    src, dest = _delivered_before(tmp_path)

    run(src, dest / "zz" / "..")

    assert [p.name for p in (dest / "images").iterdir()] == ["new.png"]
    assert not (dest / "zz").exists()


@pytest.mark.parametrize(
    "spell",
    [
        pytest.param(lambda d: d / "zz" / "..", id="dest/zz/.."),
        pytest.param(lambda d: d.parent / "missing" / ".." / d.name, id="missing/../dest"),
        pytest.param(lambda d: d / ".." / d.name, id="dest/../dest"),
    ],
)
def test_every_spelling_of_a_destination_delivers_the_same_tree(
    tmp_path: Path, spell: Callable[[Path], Path]
) -> None:
    plain_src, plain = _delivered_before(tmp_path / "plain")
    src, dest = _delivered_before(tmp_path / "spelled")

    strip_for_delivery(plain_src, plain)
    strip_for_delivery(src, spell(dest))

    assert _tree(tmp_path / "spelled") == _tree(tmp_path / "plain")


def test_a_relative_destination_starting_with_dotdot_is_delivered_where_it_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _delivered_before(tmp_path / "work")
    monkeypatch.chdir(tmp_path / "work" / "out")

    result = strip_for_delivery(Path("doc"), Path("../delivery/doc"))

    dest = tmp_path / "work" / "delivery" / "doc"
    assert result.dest.samefile(dest) and (dest / "images" / "new.png").exists()


def test_dotdot_after_a_link_is_the_parent_of_the_folder_the_link_leads_to(
    tmp_path: Path,
) -> None:
    src = tmp_path / "out" / "doc"
    _make_doc(src, "doc")
    manuals = tmp_path / "coll" / "manuals"
    (manuals / "doc").mkdir(parents=True)
    (manuals / "new").mkdir()
    (manuals / "new" / "doc.md").write_text("stale\n", encoding="utf-8")
    beside_the_link = tmp_path / "delivery" / "new"
    beside_the_link.mkdir(parents=True)
    (beside_the_link / "mine.txt").write_text("mine", encoding="utf-8")
    link = tmp_path / "delivery" / "doc2"
    link.symlink_to(manuals / "doc", target_is_directory=True)

    strip_for_delivery(src, link / ".." / "new")

    assert (manuals / "new" / "doc.md").read_text(encoding="utf-8") == _MASTER
    assert [p.name for p in beside_the_link.iterdir()] == ["mine.txt"]


@pytest.mark.parametrize("through", ["out", "missing"])
def test_a_broken_link_is_refused_at_a_destination_written_with_dotdot(
    tmp_path: Path, through: str
) -> None:
    src, dest = _delivered_before(tmp_path)
    link = tmp_path / "delivery" / "link"
    link.symlink_to(tmp_path / "moved" / "doc")

    with pytest.raises(NotADirectoryError, match="broken symlink"):
        strip_for_delivery(src, tmp_path / through / ".." / "delivery" / "link")

    assert link.is_symlink() and not (tmp_path / "moved").exists()
    assert not (tmp_path / "missing").exists()


def _shelves(root: Path) -> Path:
    """Beside a source and its delivery: a file, broken and looping links, and a link to
    a collection folder that holds a file of its own."""
    src, _ = _delivered_before(root)
    manuals = root / "coll" / "manuals"
    manuals.mkdir(parents=True)
    (root / "coll" / "scan").write_text("scan", encoding="utf-8")
    delivery = root / "delivery"
    (delivery / "book.zip").write_text("zip", encoding="utf-8")
    for name, target in (
        ("shelf", manuals),
        ("zip", delivery / "book.zip"),
        ("gone", root / "moved" / "x"),
        ("loop", delivery / "loop"),
    ):
        (delivery / name).symlink_to(target)
    return src


@pytest.mark.parametrize("run", [strip_for_delivery, deliver])
@pytest.mark.parametrize(
    ("spelled", "named"),
    [
        ("delivery/book.zip/..", "book.zip"),
        ("delivery/book.zip/../doc", "book.zip"),
        ("delivery/zip/../doc", "zip"),
        ("delivery/loop/..", "loop"),
        ("delivery/loop/../doc", "loop"),
        ("delivery/gone/..", "gone"),
        ("delivery/gone/../doc", "gone"),
        ("delivery/gone/zz/../../doc", "gone"),
        ("delivery/shelf/../scan/../doc", "scan"),
        ("out/../delivery/gone/new", "gone"),
        ("out/../delivery/loop/new", "loop"),
        ("out/../delivery/book.zip/new", "book.zip"),
    ],
)
def test_a_dotdot_destination_through_something_that_is_no_folder_is_refused(
    tmp_path: Path, spelled: str, named: str, run: Callable[[Path, Path], DeliveryResult]
) -> None:
    src = _shelves(tmp_path)
    before = _tree(tmp_path)

    with pytest.raises(NotADirectoryError, match=f"goes through .*{named}, which is not a"):
        run(src, tmp_path / spelled)

    assert _tree(tmp_path) == before


def test_a_destination_without_dotdot_is_used_as_typed(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to(tmp_path)
    (tmp_path / "gone").symlink_to(tmp_path / "moved")

    assert named_folder(Path("delivery/doc")) == Path("delivery/doc")
    assert named_folder(link) == link
    assert named_folder(tmp_path / "gone" / "doc") == tmp_path / "gone" / "doc"


def test_a_destination_that_cannot_be_made_leaves_nothing_behind(tmp_path: Path) -> None:
    src = tmp_path / "out" / "doc"
    src.mkdir(parents=True)
    (src / "doc.md").write_text("# Doc\n", encoding="utf-8")

    with pytest.raises(OSError):
        strip_for_delivery(src, tmp_path / "new" / ("x" * 300))

    assert not (tmp_path / "new").exists()


def test_strip_replaces_stale_delivery(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    # pre-existing stale delivery (a question that no longer exists upstream)
    (dest / "sections").mkdir(parents=True)
    (dest / "sections" / "Question 099.md").write_text("stale\n", encoding="utf-8")
    (dest / "old.md").write_text("stale\n", encoding="utf-8")

    strip_for_delivery(src, dest)

    assert not (dest / "sections" / "Question 099.md").exists()
    assert not (dest / "old.md").exists()
    assert (dest / "sections" / "Question 001.md").exists()


def test_strip_refills_an_existing_destination_in_place(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.mkdir(parents=True)
    (dest / ".DS_Store").write_bytes(b"x")
    inode = dest.stat().st_ino

    strip_for_delivery(src, dest)

    assert dest.stat().st_ino == inode
    assert not (dest / ".DS_Store").exists()
    assert (dest / "Exam 1.md").read_text(encoding="utf-8") == _MASTER


def test_strip_delivers_through_a_symlinked_destination(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    home = tmp_path / "collection" / "manuals" / "Exam 1"
    (home / "sections").mkdir(parents=True)
    (home / "sections" / "Question 099.md").write_text("stale\n", encoding="utf-8")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.symlink_to(home)

    result = strip_for_delivery(src, dest)

    assert dest.is_symlink() and dest.resolve() == home.resolve()
    assert (home / "Exam 1.md").read_text(encoding="utf-8") == _MASTER
    assert (home / "images" / "fig.png").exists()
    assert (home / "sections" / "Question 001.md").exists()
    assert not (home / "sections" / "Question 099.md").exists()
    assert result.files == 4


def test_strip_refuses_a_symlink_destination_that_resolves_to_the_source(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.symlink_to(src)

    with pytest.raises(ValueError, match="outside the source tree"):
        strip_for_delivery(src, dest)

    assert (src / "Exam 1.raw.md").exists()
    assert (src / ".vision-cache" / "abc.json").exists()


def test_strip_refuses_destination_containing_source(tmp_path: Path) -> None:
    """An ancestor dest would rmtree the source tree — and everything beside it."""
    src = tmp_path / "conversions" / "out"
    _make_doc(src / "Exam 1", "Exam 1")
    staged = tmp_path / "conversions" / "in" / "source.pdf"
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"%PDF-1.4")

    with pytest.raises(ValueError, match="outside the source tree"):
        strip_for_delivery(src, tmp_path / "conversions")

    assert staged.exists()
    assert (src / "Exam 1" / "Exam 1.md").exists()
    assert (src / "Exam 1" / ".vision-cache" / "abc.json").exists()


def test_strip_refuses_destination_inside_source(tmp_path: Path) -> None:
    """A dest nested in the source would delete part of it and re-copy itself."""
    src = tmp_path / "out"
    _make_doc(src / "Exam 1", "Exam 1")

    with pytest.raises(ValueError, match="outside the source tree"):
        strip_for_delivery(src, src / "delivery")

    assert (src / "Exam 1" / "Exam 1.md").exists()


def test_strip_removes_the_folders_it_made_when_the_source_holds_no_document(
    tmp_path: Path,
) -> None:
    src = tmp_path / "out" / "empty"
    src.mkdir(parents=True)

    assert strip_for_delivery(src, tmp_path / "new" / "a" / "b").documents == 0
    assert not (tmp_path / "new").exists()


def test_deliver_empties_an_existing_destination_before_refilling_it(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.mkdir(parents=True)
    (dest / "stale.md").write_text("old\n", encoding="utf-8")

    assert deliver(src, dest).documents == 1
    assert not (dest / "stale.md").exists()
    assert (dest / "Exam 1.md").is_file()


def test_deliver_refills_the_folder_a_destination_link_points_at(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    shelf = tmp_path / "collection" / "Exam 1"
    shelf.mkdir(parents=True)
    (shelf / "stale.md").write_text("old\n", encoding="utf-8")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.symlink_to(shelf, target_is_directory=True)

    assert deliver(src, dest).documents == 1
    assert dest.is_symlink() and dest.resolve() == shelf.resolve()
    assert not (shelf / "stale.md").exists()
    assert (shelf / "Exam 1.md").is_file()
