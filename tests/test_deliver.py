"""Tests for the delivery-strip service + `pagespeak deliver` CLI command."""

from __future__ import annotations

from pathlib import Path

import pytest
from pw_foundation.exceptions import InvalidInputError, PreconditionError
from typer.testing import CliRunner

from pagespeak.cli import app
from pagespeak.services._deliver import deliver, is_delivered, strip_for_delivery

from .fixtures.delivered_docs import (
    _MASTER,
    _make_doc,
    _outside_the_corpus,  # noqa: F401  autouse, applies once imported
)


def test_strip_keeps_deliverables_drops_working_files(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"

    result = strip_for_delivery(src, dest)

    # kept
    assert (dest / "Exam 1.md").read_text(encoding="utf-8") == _MASTER
    assert (dest / "images" / "fig.png").exists()
    assert (dest / "sections" / "Question 001.md").exists()
    assert (dest / "sections" / "INDEX.md").exists()
    # dropped: every stage checkpoint
    for stage in ("raw", "cleaned", "normalized", "repaired", "visioned"):
        assert not (dest / f"Exam 1.{stage}.md").exists()
    # dropped: run record, manifest, cache
    assert not (dest / ".pagespeak-run.json").exists()
    assert not (dest / "manifest.json").exists()
    assert not (dest / ".vision-cache").exists()
    assert result.documents == 1


def test_strip_leaves_out_dot_file_markdown(tmp_path: Path) -> None:
    """A verify verdict sits beside the master as a dot-file; it is not a document."""
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    (src / ".pagespeak-verdict.md").write_text("# Verify\n", encoding="utf-8")
    dest = tmp_path / "delivery" / "Exam 1"

    result = strip_for_delivery(src, dest)

    assert not (dest / ".pagespeak-verdict.md").exists()
    assert result.documents == 1


def test_strip_file_count_is_deliverables_only(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    result = strip_for_delivery(src, tmp_path / "delivery" / "Exam 1")
    # master(1) + images/fig.png(1) + sections/{Question 001.md, INDEX.md}(2)
    assert result.files == 4


def test_strip_mirrors_export_fanout(tmp_path: Path) -> None:
    src = tmp_path / "out" / "export"
    _make_doc(src / "Exam 1", "Exam 1")
    _make_doc(src / "Exam 2", "Exam 2")
    dest = tmp_path / "delivery" / "export"

    result = strip_for_delivery(src, dest)

    assert (dest / "Exam 1" / "Exam 1.md").exists()
    assert (dest / "Exam 2" / "Exam 2.md").exists()
    assert (dest / "Exam 1" / "sections" / "INDEX.md").exists()
    assert not (dest / "Exam 1" / "Exam 1.raw.md").exists()
    assert result.documents == 2


def test_strip_refuses_a_broken_symlink_destination(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    gone = tmp_path / "collection" / "manuals" / "Exam 1"
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.symlink_to(gone)

    with pytest.raises(NotADirectoryError, match="broken symlink"):
        strip_for_delivery(src, dest)

    assert not gone.exists()


def test_strip_refuses_a_file_destination(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.write_text("not a folder\n", encoding="utf-8")

    with pytest.raises(NotADirectoryError, match="not a directory"):
        strip_for_delivery(src, dest)

    assert dest.read_text(encoding="utf-8") == "not a folder\n"


def test_strip_does_not_modify_source(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    strip_for_delivery(src, tmp_path / "delivery" / "Exam 1")
    assert (src / "Exam 1.raw.md").exists()
    assert (src / ".vision-cache" / "abc.json").exists()


def test_deliver_cmd_infers_delivery_dir(tmp_path: Path) -> None:
    src = tmp_path / "conversions" / "out" / "export"
    _make_doc(src / "Exam 1", "Exam 1")

    result = CliRunner().invoke(app, ["deliver", str(src)])

    assert result.exit_code == 0, result.output
    dest = tmp_path / "conversions" / "delivery" / "export"
    assert (dest / "Exam 1" / "Exam 1.md").exists()
    assert not (dest / "Exam 1" / "Exam 1.raw.md").exists()


def test_deliver_cmd_explicit_output_dir(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "somewhere" / "Exam 1"

    result = CliRunner().invoke(app, ["deliver", str(src), "-o", str(dest)])

    assert result.exit_code == 0, result.output
    assert (dest / "Exam 1.md").exists()


def test_deliver_cmd_errors_when_nothing_to_deliver(tmp_path: Path) -> None:
    src = tmp_path / "conversions" / "out" / "empty"
    src.mkdir(parents=True)
    result = CliRunner().invoke(app, ["deliver", str(src)])
    assert result.exit_code == 1


def test_deliver_refuses_a_document_that_fails_verify(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    (src / "Exam 1.md").write_text(_MASTER + "\n![fig](images/gone.png)\n", encoding="utf-8")
    dest = tmp_path / "delivery" / "Exam 1"

    with pytest.raises(PreconditionError, match="delivery refused"):
        deliver(src, dest)

    assert not dest.exists()
    assert (src / ".pagespeak-verdict.md").is_file()


def test_a_folder_with_sections_but_no_master_is_not_delivered(tmp_path: Path) -> None:
    export = tmp_path / "out" / "exams"
    _make_doc(export / "exam-1", "exam-1")
    (export / "exam-2" / "sections").mkdir(parents=True)
    (export / "exam-2" / "sections" / "Question 1.md").write_text(
        "![fig](../images/gone.png)\n", encoding="utf-8"
    )
    dest = tmp_path / "delivery" / "exams"
    assert deliver(export, dest).documents == 1
    assert not (dest / "exam-2").exists()


def test_a_source_with_no_document_leaves_the_last_delivery_in_place(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    src.mkdir(parents=True)
    dest = tmp_path / "delivery" / "Exam 1"
    dest.mkdir(parents=True)
    (dest / "Exam 1.md").write_text(_MASTER, encoding="utf-8")
    assert deliver(src, dest).documents == 0
    assert (dest / "Exam 1.md").read_text(encoding="utf-8") == _MASTER


def test_dot_files_under_sections_are_not_delivered(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    (src / "sections" / ".pagespeak-verdict.md").write_text("# Verify\n", encoding="utf-8")
    dest = tmp_path / "delivery" / "Exam 1"
    deliver(src, dest)
    assert (dest / "sections" / "Question 001.md").exists()
    assert not (dest / "sections" / ".pagespeak-verdict.md").exists()


@pytest.mark.parametrize(
    ("path", "delivered"),
    [
        ("images/a.png", True),
        ("sections/1/One.md", True),
        ("figures/a.png", False),
        ("b.png", False),
        ("images/.hidden.png", False),
        ("sections/.cache/One.md", False),
        ("../in/a.png", False),
    ],
)
def test_deliver_hands_off_only_images_and_sections_without_dot_files(
    path: str, delivered: bool
) -> None:
    assert is_delivered(Path(path)) is delivered


def test_deliver_refuses_a_sections_folder(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    with pytest.raises(PreconditionError, match="is part of a document"):
        deliver(src / "sections", tmp_path / "delivery" / "sections")


def test_deliver_hands_off_a_document_that_passes(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    result = deliver(src, tmp_path / "delivery" / "Exam 1")
    assert result.documents == 1


def test_deliver_cmd_refuses_a_failing_document(tmp_path: Path) -> None:
    src = tmp_path / "conversions" / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    (src / "Exam 1.md").write_text(_MASTER + "\n![fig](images/gone.png)\n", encoding="utf-8")

    result = CliRunner().invoke(app, ["deliver", str(src)])

    assert result.exit_code == 1
    assert "delivery refused" in result.output
    assert ".pagespeak-verdict.md" in result.output
    assert not (tmp_path / "conversions" / "delivery" / "Exam 1").exists()


def _source(tmp_path: Path) -> Path:
    src = tmp_path / "out" / "doc"
    (src / "sections").mkdir(parents=True)
    (src / "images").mkdir()
    (src / "doc.md").write_text("# Doc\n", encoding="utf-8")
    return src


@pytest.mark.parametrize(
    ("link", "target"),
    [
        ("sections/loop", "document"),
        ("sections/loop", "sections"),
        ("up", "parent"),
        ("sections/loop", "disk root"),
    ],
)
def test_strip_refuses_a_folder_link_that_leads_back_into_the_source(
    tmp_path: Path, link: str, target: str
) -> None:
    src = _source(tmp_path)
    places = {
        "document": src,
        "sections": src / "sections",
        "parent": src.parent,
        "disk root": Path("/"),
    }
    (src / link).symlink_to(places[target], target_is_directory=True)
    message = (
        "leads back to a folder holding it" if target in ("parent", "disk root") else "leads back"
    )

    with pytest.raises(InvalidInputError, match=message):
        strip_for_delivery(src, tmp_path / "delivery" / "doc")

    assert not (tmp_path / "delivery").exists()


def test_two_links_back_into_the_source_are_refused_at_once(tmp_path: Path) -> None:
    src = _source(tmp_path)
    for name in ("a", "b"):
        (src / name).symlink_to(src, target_is_directory=True)

    with pytest.raises(InvalidInputError, match="leads back"):
        strip_for_delivery(src, tmp_path / "delivery" / "doc")


def test_strip_refuses_a_loop_that_runs_through_a_folder_outside_the_source(tmp_path: Path) -> None:
    src = _source(tmp_path)
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    (shelf / "back").symlink_to(src / "images", target_is_directory=True)
    (src / "images" / "shelf").symlink_to(shelf, target_is_directory=True)

    with pytest.raises(InvalidInputError, match="leads back"):
        strip_for_delivery(src, tmp_path / "delivery" / "doc")


def test_a_link_to_another_folder_of_the_source_is_still_delivered(tmp_path: Path) -> None:
    src = _source(tmp_path)
    (src / "images" / "a.png").write_bytes(b"png")
    (src / "sections" / "pictures").symlink_to(src / "images", target_is_directory=True)
    dest = tmp_path / "delivery" / "doc"

    strip_for_delivery(src, dest)

    assert (dest / "sections" / "pictures" / "a.png").read_bytes() == b"png"
    assert (dest / "images" / "a.png").read_bytes() == b"png"


def test_a_loop_delivery_never_reads_is_not_refused(tmp_path: Path) -> None:
    src = _source(tmp_path)
    (src / "chunks").mkdir()
    (src / "chunks" / "loop").symlink_to(src, target_is_directory=True)

    assert strip_for_delivery(src, tmp_path / "delivery" / "doc").documents == 1


def test_a_loop_reached_only_through_a_folder_walked_earlier_is_refused(tmp_path: Path) -> None:
    fan = tmp_path / "out" / "fan"
    (fan / "a" / "chunks").mkdir(parents=True)
    (fan / "a" / "chunks" / "loop").symlink_to(fan / "a", target_is_directory=True)
    (fan / "z" / "images").mkdir(parents=True)
    (fan / "z" / "z.md").write_text("# Z\n", encoding="utf-8")
    (fan / "z" / "images" / "x").symlink_to(fan / "a", target_is_directory=True)

    with pytest.raises(InvalidInputError, match="leads back into itself"):
        strip_for_delivery(fan, tmp_path / "delivery" / "fan")


def test_a_loop_inside_a_dot_folder_delivery_never_copies_is_not_refused(tmp_path: Path) -> None:
    src = _source(tmp_path)
    (src / "images" / ".hid").mkdir()
    (src / "images" / ".hid" / "loop").symlink_to(src, target_is_directory=True)

    assert strip_for_delivery(src, tmp_path / "delivery" / "doc").documents == 1
