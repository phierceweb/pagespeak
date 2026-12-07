"""What `strip_for_delivery` does to its destination: the overlap refusal, links, a failed copy."""

from __future__ import annotations

import random
import unicodedata
from pathlib import Path

import pytest

from pagespeak.services import _deliver
from pagespeak.services._deliver import (
    _links_read,
    _require_disjoint,
    _require_no_link_into,
    strip_for_delivery,
)

_MASTER = "# Exam\n\nbody\n"


def _make_doc(doc_dir: Path, stem: str) -> None:
    (doc_dir / "images").mkdir(parents=True)
    (doc_dir / "sections").mkdir()
    (doc_dir / ".vision-cache").mkdir()
    (doc_dir / f"{stem}.md").write_text(_MASTER, encoding="utf-8")
    (doc_dir / f"{stem}.raw.md").write_text("raw\n", encoding="utf-8")
    (doc_dir / "images" / "fig.png").write_bytes(b"\x89PNG\r\n")
    (doc_dir / "sections" / "One.md").write_text("## One\n", encoding="utf-8")
    (doc_dir / ".vision-cache" / "abc.json").write_text("{}\n", encoding="utf-8")


def _source_is_whole(src: Path, stem: str) -> bool:
    return all(
        (src / name).exists()
        for name in (f"{stem}.md", f"{stem}.raw.md", "images/fig.png", ".vision-cache/abc.json")
    )


def _one_folder_has_many_spellings(tmp_path: Path) -> bool:
    (tmp_path / "probe").mkdir(exist_ok=True)
    return (tmp_path / "PROBE").exists()


@pytest.mark.parametrize(
    "dest_parts",
    [("OUT", "exam 1"), ("OUT", "exam 1", "delivery"), ("OUT",)],
    ids=["is the source", "inside the source", "holds the source"],
)
def test_strip_refuses_an_overlap_spelled_in_another_letter_case(
    tmp_path: Path, dest_parts: tuple[str, ...]
) -> None:
    if not _one_folder_has_many_spellings(tmp_path):
        pytest.skip("this disk tells letter case apart, so a folder has one spelling")
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")

    with pytest.raises(ValueError, match="outside the source tree"):
        strip_for_delivery(src, tmp_path.joinpath(*dest_parts))

    assert _source_is_whole(src, "Exam 1")


def test_strip_refuses_the_source_under_another_unicode_form_of_its_name(tmp_path: Path) -> None:
    src = tmp_path / "out" / unicodedata.normalize("NFC", "café")
    _make_doc(src, "Exam 1")
    dest = tmp_path / "out" / unicodedata.normalize("NFD", "café")
    if not dest.exists():
        pytest.skip("this disk tells the two Unicode forms of a name apart")

    with pytest.raises(ValueError, match="outside the source tree"):
        strip_for_delivery(src, dest)

    assert _source_is_whole(src, "Exam 1")


# One tree for the generated cases: real folders, and links (where they sit -> what they point at).
_FOLDERS = ("out", "out/doc", "out/doc/images", "out/other", "delivery", "delivery/doc", "shelf")
_LINKS = {"delivery/linked": "out/doc", "shelf/up": "out", "out/other/away": "shelf"}
_Node = tuple[str, ...]


def _build_tree(root: Path) -> dict[_Node, dict[str, _Node]]:
    """Make the tree under `root`; map each real folder to {entry name: the folder it leads to}."""
    children: dict[_Node, dict[str, _Node]] = {(): {}}
    for folder in _FOLDERS:
        (root / folder).mkdir()
        node = tuple(folder.split("/"))
        children[node] = {}
        children[node[:-1]][node[-1]] = node
    for link, target in _LINKS.items():
        (root / link).symlink_to(root / target, target_is_directory=True)
        where = tuple(link.split("/"))
        children[where[:-1]][where[-1]] = tuple(target.split("/"))
    return children


def _spell(
    rng: random.Random,
    children: dict[_Node, dict[str, _Node]],
    *,
    recase: bool,
    may_be_missing: bool,
) -> tuple[list[str], _Node, _Node]:
    """A random spelling of a path in the tree: its parts, the real folder its existing
    part names, and the names after that which do not exist."""
    node: _Node = ()
    parts: list[str] = []
    for _ in range(rng.randint(1, 6)):
        if node and rng.random() < 0.2:
            parts.append("..")
            node = node[:-1]
        elif children[node]:
            name = rng.choice(sorted(children[node]))
            node = children[node][name]
            parts.append(rng.choice((name, name.upper(), name.title())) if recase else name)
    if not node:
        parts.append("out")
        node = ("out",)
    missing: _Node = ()
    if may_be_missing and rng.random() < 0.3:
        missing = ("zz-new", "zz-more")[: rng.randint(1, 2)]
    return [*parts, *missing], node, missing


def test_overlap_refusal_matches_the_folders_over_generated_spellings(tmp_path: Path) -> None:
    """Truth is read from the tree's own map, never from a resolved path. Letter case
    is varied only on a disk that folds it; elsewhere this covers links and `..` alone."""
    recase = _one_folder_has_many_spellings(tmp_path)
    root = tmp_path / "tree"
    root.mkdir()
    children = _build_tree(root)
    rng = random.Random(20261201)
    refused = 0
    for case in range(10_000):
        src_parts, src_node, _ = _spell(rng, children, recase=recase, may_be_missing=False)
        dst_parts, dst_node, missing = _spell(rng, children, recase=recase, may_be_missing=True)
        inside_or_same = dst_node[: len(src_node)] == src_node
        holds = not missing and src_node[: len(dst_node)] == dst_node
        src, dst = root.joinpath(*src_parts), root.joinpath(*dst_parts)
        try:
            _require_disjoint(src, dst)
            got = False
        except ValueError:
            got = True
        assert got is (inside_or_same or holds), (case, src_parts, dst_parts)
        refused += got
    assert 1_000 < refused < 9_000


@pytest.mark.parametrize("target", ["dest", "dest/sections", "holder"])
def test_strip_refuses_a_source_holding_a_link_that_leads_to_the_destination(
    tmp_path: Path, target: str
) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    (dest / "sections").mkdir(parents=True)
    (dest / "old.md").write_text("previous delivery\n", encoding="utf-8")
    places = {"dest": dest, "dest/sections": dest / "sections", "holder": dest.parent}
    (src / "sections" / "away").symlink_to(places[target], target_is_directory=True)

    with pytest.raises(ValueError, match="leads to"):
        strip_for_delivery(src, dest)

    assert sorted(p.name for p in dest.iterdir()) == ["old.md", "sections"]
    assert _source_is_whole(src, "Exam 1")


def test_strip_refuses_a_destination_given_as_a_link_inside_the_source(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    elsewhere = tmp_path / "collection" / "Exam 1"
    elsewhere.mkdir(parents=True)
    (elsewhere / "keep.md").write_text("keep\n", encoding="utf-8")
    (src / "linked").symlink_to(elsewhere, target_is_directory=True)

    with pytest.raises(ValueError, match="leads to"):
        strip_for_delivery(src, src / "linked")

    assert sorted(p.name for p in elsewhere.iterdir()) == ["keep.md"]
    assert _source_is_whole(src, "Exam 1")


def test_strip_refuses_a_link_to_where_the_destination_will_be_made(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    (src / "sections" / "away").symlink_to(dest, target_is_directory=True)

    with pytest.raises(ValueError, match="leads to"):
        strip_for_delivery(src, dest)

    assert not dest.exists()


@pytest.mark.parametrize(
    ("link_to", "dest", "folds_case"),
    [
        ("DELIVERY/Exam 1/sections", "delivery/Exam 1", True),
        ("DELIVERY", "delivery/Exam 1", True),
        ("delivery/Exam 1/sections", "delivery/Exam 1", False),
        ("delivery/new", "delivery/new/Exam 1", False),
    ],
    ids=["into it, other case", "above it, other case", "into it, not made", "above it, not made"],
)
def test_a_link_is_matched_by_place_where_it_exists_and_by_name_where_not(
    tmp_path: Path, link_to: str, dest: str, folds_case: bool
) -> None:
    if folds_case and not _one_folder_has_many_spellings(tmp_path):
        pytest.skip("this disk tells letter case apart, so a folder has one spelling")
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    if folds_case:
        (tmp_path / "delivery" / "Exam 1" / "sections").mkdir(parents=True)
    (src / "sections" / "away").symlink_to(tmp_path / link_to, target_is_directory=True)

    with pytest.raises(ValueError, match="leads to"):
        _require_no_link_into(src, tmp_path / dest)


_SPELLING_LIMIT = (
    "A link to a destination that does not exist yet can be missed when it spells the path "
    "differently, in another letter case or Unicode form."
)


def test_a_link_spelling_a_destination_not_made_yet_differently_is_refused(tmp_path: Path) -> None:
    if not _one_folder_has_many_spellings(tmp_path):
        pytest.skip("this disk tells letter case apart, so the two spellings are two places")
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    (src / "sections" / "away").symlink_to(
        tmp_path / "DELIVERY" / "Exam 1", target_is_directory=True
    )

    with pytest.raises(ValueError, match="leads to"):
        strip_for_delivery(src, tmp_path / "delivery" / "Exam 1")

    assert not (tmp_path / "delivery").exists()
    assert _source_is_whole(src, "Exam 1")
    usage = (Path(__file__).resolve().parents[1] / "docs" / "usage.md").read_text(encoding="utf-8")
    assert _SPELLING_LIMIT not in usage


def test_a_link_spelling_a_destination_not_made_yet_in_another_unicode_form_is_refused(
    tmp_path: Path,
) -> None:
    (tmp_path / unicodedata.normalize("NFC", "é")).mkdir()
    if not (tmp_path / unicodedata.normalize("NFD", "é")).exists():
        pytest.skip("this disk tells the two Unicode forms of a name apart")
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    (src / "sections" / "away").symlink_to(
        tmp_path / "delivery" / unicodedata.normalize("NFD", "Exam é"), target_is_directory=True
    )

    with pytest.raises(ValueError, match="leads to"):
        strip_for_delivery(src, tmp_path / "delivery" / unicodedata.normalize("NFC", "Exam é"))

    assert not (tmp_path / "delivery").exists()
    assert _source_is_whole(src, "Exam 1")


def test_a_link_inside_a_linked_folder_is_checked_too(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.mkdir(parents=True)
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    (shelf / "deeper").symlink_to(dest, target_is_directory=True)
    (src / "images" / "more").symlink_to(shelf, target_is_directory=True)

    with pytest.raises(ValueError, match="leads to"):
        strip_for_delivery(src, dest)

    assert list(dest.iterdir()) == []


def test_a_link_loop_in_the_source_does_not_stop_the_link_check(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    (src / "sections" / "again").symlink_to(src / "sections", target_is_directory=True)
    (src / "images" / "a").symlink_to(src / "images" / "b")
    (src / "images" / "b").symlink_to(src / "images" / "a")

    _require_no_link_into(src, tmp_path / "delivery" / "Exam 1")
    assert sorted(p.name for p in _links_read(src)) == ["a", "again", "b"]


def test_a_folder_link_that_leads_elsewhere_is_still_delivered(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "extra.png").write_bytes(b"\x89PNG\r\n")
    (src / "images" / "more").symlink_to(shared, target_is_directory=True)
    dest = tmp_path / "delivery" / "Exam 1"

    strip_for_delivery(src, dest)

    assert (dest / "images" / "more" / "extra.png").read_bytes() == b"\x89PNG\r\n"


def test_a_dot_named_link_to_the_destination_is_never_read_so_not_refused(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.mkdir(parents=True)
    (src / "sections" / ".away").symlink_to(dest, target_is_directory=True)

    strip_for_delivery(src, dest)

    assert sorted(p.name for p in (dest / "sections").iterdir()) == ["One.md"]


def test_strip_refuses_a_symlink_to_a_file(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    kept = tmp_path / "notes.txt"
    kept.write_text("keep\n", encoding="utf-8")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.symlink_to(kept)

    with pytest.raises(NotADirectoryError, match="not a directory"):
        strip_for_delivery(src, dest)

    assert dest.is_symlink() and kept.read_text(encoding="utf-8") == "keep\n"


def test_strip_delivers_through_a_symlink_to_a_symlink(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    home = tmp_path / "collection" / "Exam 1"
    home.mkdir(parents=True)
    (home / "old.md").write_text("stale\n", encoding="utf-8")
    middle = tmp_path / "middle"
    middle.symlink_to(home)
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.symlink_to(middle)

    strip_for_delivery(src, dest)

    assert dest.is_symlink() and middle.is_symlink()
    assert sorted(p.name for p in home.iterdir()) == ["Exam 1.md", "images", "sections"]


def test_a_link_inside_the_destination_is_removed_and_its_folder_left_alone(
    tmp_path: Path,
) -> None:
    """Only the destination itself may stay a link: a document's own folder, when it
    was a link inside a multi-document destination, becomes a real folder."""
    src = tmp_path / "out" / "export"
    _make_doc(src / "Exam 1", "Exam 1")
    _make_doc(src / "Exam 2", "Exam 2")
    elsewhere = tmp_path / "collection" / "Exam 1"
    elsewhere.mkdir(parents=True)
    (elsewhere / "keep.txt").write_text("keep\n", encoding="utf-8")
    dest = tmp_path / "delivery" / "export"
    (dest / "Exam 9").mkdir(parents=True)
    (dest / "Exam 9" / "Exam 9.md").write_text("stale\n", encoding="utf-8")
    (dest / "Exam 1").symlink_to(elsewhere)

    result = strip_for_delivery(src, dest)

    assert result.documents == 2
    assert not (dest / "Exam 9").exists()
    assert (dest / "Exam 1").is_dir() and not (dest / "Exam 1").is_symlink()
    assert (dest / "Exam 1" / "Exam 1.md").read_text(encoding="utf-8") == _MASTER
    assert (dest / "Exam 2" / "sections" / "One.md").exists()
    assert sorted(p.name for p in elsewhere.iterdir()) == ["keep.txt"]


def test_a_copy_that_stops_partway_leaves_the_source_whole_and_a_rerun_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src, "Exam 1")
    dest = tmp_path / "delivery" / "Exam 1"
    dest.mkdir(parents=True)
    (dest / "old.md").write_text("previous delivery\n", encoding="utf-8")

    def full_disk(*_args: object, **_kwargs: object) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(_deliver.shutil, "copytree", full_disk)
        with pytest.raises(OSError, match="No space left"):
            strip_for_delivery(src, dest)

    assert _source_is_whole(src, "Exam 1")
    assert not (dest / "images").exists()

    assert strip_for_delivery(src, dest).files == 3
    assert sorted(p.name for p in dest.iterdir()) == ["Exam 1.md", "images", "sections"]
