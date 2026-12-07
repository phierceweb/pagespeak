"""Tests for services/_deliver_paths.py: the destination folders delivery makes and removes."""

from __future__ import annotations

from pathlib import Path

import pytest
from pw_foundation.exceptions import InvalidInputError

from pagespeak.services._deliver import deliver, strip_for_delivery
from pagespeak.services._deliver_paths import make_destination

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


def test_a_destination_spelled_through_a_folder_not_made_yet_is_not_emptied(
    tmp_path: Path,
) -> None:
    src = tmp_path / "out" / "doc"
    src.mkdir(parents=True)
    (src / "doc.md").write_text("# Doc\n", encoding="utf-8")
    keep = tmp_path / "keep"
    keep.mkdir()
    (keep / "mine.txt").write_text("m", encoding="utf-8")

    strip_for_delivery(src, keep / "a" / "..")

    assert (keep / "mine.txt").read_text(encoding="utf-8") == "m"
    assert (keep / "doc.md").exists()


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
