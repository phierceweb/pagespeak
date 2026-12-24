"""Tests for services._verify — running every check, and the deliver gate."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from pw_foundation.exceptions import InvalidInputError, PreconditionError

from pagespeak.services import _verify
from pagespeak.services._verify import fingerprint, require_deliverable, verify_paths
from pagespeak.services._verify_doc import VerifyDoc
from tests.fixtures.pictures import drawing, picture, save_caption
from tests.fixtures.pipes import soon, with_pipes

_VISION_ON = json.dumps({"resolved_flags": {"diagrams": True}})


@pytest.fixture(autouse=True)
def _outside_the_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The source-PDF fallback is `conversions/in` under the working folder."""
    monkeypatch.chdir(tmp_path)


def _doc(root: Path, master: str = "# Book\n\nBody text.\n") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "book.md").write_text(master, encoding="utf-8")
    (root / "book.raw.md").write_text(master, encoding="utf-8")
    return root


_not_as_root = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads a file whatever its mode"
)


def _accept(root: Path, key: str) -> None:
    accepted = {"accepted": [{"key": key, "why": "checked by hand"}]}
    (root / ".pagespeak-accepted.json").write_text(json.dumps(accepted), encoding="utf-8")


def test_a_clean_document_passes_and_gets_a_verdict_file(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    (verdict,) = verify_paths([root])
    assert verdict.passed
    assert (
        (root / ".pagespeak-verdict.md")
        .read_text(encoding="utf-8")
        .startswith("# Verify: book — PASS")
    )


def test_a_missing_picture_fails_until_accepted(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book", "# Book\n\n![a](images/gone.png)\n")
    (verdict,) = verify_paths([root])
    assert [f.key for f in verdict.failing] == ["image_links:book.md:images/gone.png"]

    _accept(root, "image_links:book.md:images/gone.png")
    (verdict,) = verify_paths([root])
    assert verdict.passed


def test_an_svg_with_no_caption_fails_the_document(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book", "# Book\n\n![Figure 6.9 image](images/a.svg)\n")
    (root / ".pagespeak-run.json").write_text(_VISION_ON, encoding="utf-8")
    drawing(root / "images" / "a.svg")
    (verdict,) = verify_paths([root])
    assert [(f.key, f.where) for f in verdict.failing] == [("captions:a.svg", "images/a.svg")]


def test_two_tables_svgs_under_one_caption_fail_the_document(tmp_path: Path) -> None:
    titled = "# Book\n\n![Table 7.2](images/a.svg)\n\n![Table 7.3](images/b.svg)\n"
    caption = "Table 7.2: a dial with ten marks."
    root = _doc(tmp_path / "book", titled)
    captioned = titled.replace("Table 7.2", caption).replace("Table 7.3", caption)
    (root / "book.md").write_text(captioned, encoding="utf-8")
    (root / ".pagespeak-run.json").write_text(_VISION_ON, encoding="utf-8")
    for name in ("a.svg", "b.svg"):
        save_caption(root, drawing(root / "images" / name), caption)
    (verdict,) = verify_paths([root])
    (failing,) = verdict.failing
    assert (failing.key, failing.where) == ("shared_captions:a.svg:b.svg", "a.svg, b.svg")


def test_a_broken_accept_list_fails_the_document(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    (root / ".pagespeak-accepted.json").write_text("{", encoding="utf-8")
    (verdict,) = verify_paths([root])
    assert [f.check for f in verdict.failing] == ["accepted_list"]


def test_a_folder_with_no_document_is_an_input_error(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    with pytest.raises(InvalidInputError):
        verify_paths([tmp_path / "empty"])


def test_every_path_is_checked_before_any_verdict_is_written(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    (tmp_path / "empty").mkdir()
    with pytest.raises(InvalidInputError):
        verify_paths([root, tmp_path / "empty"])
    assert not (root / ".pagespeak-verdict.md").exists()


def test_an_accepted_unreadable_map_fails_again_once_it_changes(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    (root / ".pagespeak-source-map.json").write_text("{", encoding="utf-8")
    (verdict,) = verify_paths([root])
    (key,) = [f.key for f in verdict.failing]
    _accept(root, key)
    (root / ".pagespeak-source-map.json").write_text('{"pdf": 5}', encoding="utf-8")
    (verdict,) = verify_paths([root])
    assert [f.check for f in verdict.failing] == ["source_map"]


def test_the_fingerprint_follows_the_output_and_the_accept_list(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    doc = VerifyDoc(root, root / "book.md")
    first = fingerprint(doc, None)
    assert fingerprint(doc, None) == first
    _accept(root, "x:y")
    assert fingerprint(doc, None) != first
    second = fingerprint(doc, None)
    (root / "book.md").write_text("# Book\n\nOther text.\n", encoding="utf-8")
    assert fingerprint(doc, None) != second


@pytest.mark.parametrize(
    "path",
    ["sections/One.md", "images/a.png", ".pagespeak-run.json", ".pagespeak-source-map.json"],
)
def test_the_fingerprint_follows_each_file_a_verdict_reads(tmp_path: Path, path: str) -> None:
    root = _doc(tmp_path / "book")
    doc = VerifyDoc(root, root / "book.md")
    first = fingerprint(doc, None)
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text("{}", encoding="utf-8")
    assert fingerprint(doc, None) != first


def test_the_fingerprint_ignores_dot_files_deliver_leaves_out(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    (root / "images").mkdir()
    doc = VerifyDoc(root, root / "book.md")
    first = fingerprint(doc, None)
    (root / "images" / ".DS_Store").write_bytes(b"\0\0\0\1Bud1")
    assert fingerprint(doc, None) == first


def test_the_gate_rechecks_a_document_changed_since_its_pass(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    (verdict,) = verify_paths([root])
    assert verdict.passed
    (root / "book.md").write_text("# Book\n\n![a](images/gone.png)\n", encoding="utf-8")
    with pytest.raises(PreconditionError, match="image_links"):
        require_deliverable(root)


def test_the_fingerprint_follows_the_titles_the_caption_check_reads(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    doc = VerifyDoc(root, root / "book.md")
    first = fingerprint(doc, None)
    (root / "book.raw.md").write_text("# Book\n\n![Table 7.3](images/a.png)\n", encoding="utf-8")
    assert fingerprint(doc, None) != first


def test_the_fingerprint_follows_the_source_pdfs_bytes_not_its_spelling(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    doc = VerifyDoc(root, root / "book.md")
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"%PDF-1.4 the first printing")
    first = fingerprint(doc, pdf)
    assert fingerprint(doc, Path("book.pdf")) == first
    pdf.write_bytes(b"%PDF-1.4 a second printing")
    assert fingerprint(doc, pdf) != first


@_not_as_root
def test_a_source_pdf_that_cannot_be_read_counts_as_none_found(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    doc = VerifyDoc(root, root / "book.md")
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    pdf.chmod(0)
    try:
        assert fingerprint(doc, pdf) == fingerprint(doc, None)
    finally:
        pdf.chmod(0o644)


def test_the_fingerprint_follows_the_dropped_ink_floor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _doc(tmp_path / "book")
    doc = VerifyDoc(root, root / "book.md")
    monkeypatch.setenv("PAGESPEAK_VERIFY_MIN_DROPPED_INK", "150")
    first = fingerprint(doc, None)
    monkeypatch.setenv("PAGESPEAK_VERIFY_MIN_DROPPED_INK", "100000000")
    assert fingerprint(doc, None) != first


def _saved_captions(root: Path, **texts: str) -> VerifyDoc:
    """A document with each text saved as `.vision-cache/<name>.json`."""
    (_doc(root) / ".vision-cache").mkdir()
    for name, text in texts.items():
        (root / ".vision-cache" / f"{name}.json").write_text(text, encoding="utf-8")
    return VerifyDoc(root, root / "book.md")


@pytest.mark.parametrize("name", ["a", "b", "c"])
def test_the_fingerprint_follows_each_saved_captions_bytes(tmp_path: Path, name: str) -> None:
    """Neither the file's length nor its time says that it changed."""
    doc = _saved_captions(tmp_path / "book", a="one", b="two", c="six")
    first = fingerprint(doc, None)
    saved = doc.root / ".vision-cache" / f"{name}.json"
    was = saved.stat()
    saved.write_text("ten", encoding="utf-8")
    os.utime(saved, ns=(was.st_atime_ns, was.st_mtime_ns))
    assert fingerprint(doc, None) != first


def test_the_fingerprint_ignores_when_a_saved_caption_was_written(tmp_path: Path) -> None:
    doc = _saved_captions(tmp_path / "book", a="one", b="two")
    first = fingerprint(doc, None)
    saved = doc.root / ".vision-cache" / "b.json"
    saved.write_text("two", encoding="utf-8")
    os.utime(saved, (1, 1))
    assert fingerprint(doc, None) == first


def test_the_fingerprint_follows_the_name_each_saved_caption_is_under(tmp_path: Path) -> None:
    doc = _saved_captions(tmp_path / "book", a="one", c="two")
    cache = doc.root / ".vision-cache"
    first = fingerprint(doc, None)
    (cache / "a.json").write_text("two", encoding="utf-8")
    (cache / "c.json").write_text("one", encoding="utf-8")
    swapped = fingerprint(doc, None)
    assert swapped != first
    (cache / "a.json").rename(cache / "b.json")
    assert fingerprint(doc, None) not in {first, swapped}


def test_the_fingerprint_ignores_the_order_saved_captions_are_listed_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = _saved_captions(tmp_path / "book", a="one", b="two", c="six")
    first = fingerprint(doc, None)
    listed = Path.glob
    monkeypatch.setattr(Path, "glob", lambda *a, **k: reversed(sorted(listed(*a, **k))))
    backwards = fingerprint(doc, None)
    monkeypatch.setattr(Path, "glob", lambda *a, **k: iter(sorted(listed(*a, **k))))
    assert backwards == fingerprint(doc, None) == first


@pytest.mark.parametrize("path", ["b.json.tmp", "below/b.json"])
def test_the_fingerprint_ignores_what_is_no_saved_caption(tmp_path: Path, path: str) -> None:
    doc = _saved_captions(tmp_path / "book", a="one")
    first = fingerprint(doc, None)
    beside = doc.root / ".vision-cache" / path
    beside.parent.mkdir(exist_ok=True)
    beside.write_text("two", encoding="utf-8")
    assert fingerprint(doc, None) == first


@pytest.mark.parametrize(
    "held",
    [
        "a folder",
        "a dangling link",
        pytest.param("a locked file", marks=_not_as_root),
        pytest.param("a named pipe", marks=with_pipes),
        pytest.param("a link to a named pipe", marks=with_pipes),
    ],
)
def test_a_saved_caption_that_cannot_be_read_counts_by_its_name(tmp_path: Path, held: str) -> None:
    doc = _saved_captions(tmp_path / "book", a="one", b="")
    readable = fingerprint(doc, None)
    saved = doc.root / ".vision-cache" / "b.json"
    if held == "a locked file":
        saved.chmod(0)
    elif held == "a folder":
        saved.unlink()
        saved.mkdir()
    elif held == "a named pipe":
        saved.unlink()
        os.mkfifo(saved)
    elif held == "a link to a named pipe":
        saved.unlink()
        os.mkfifo(saved.with_name("pipe"))
        saved.symlink_to("pipe")
    else:
        saved.unlink()
        saved.symlink_to("gone")
    unreadable = soon(lambda: fingerprint(doc, None))
    assert unreadable != readable
    saved.rename(saved.with_name("c.json"))
    assert soon(lambda: fingerprint(doc, None)) not in {readable, unreadable}


def test_the_fingerprint_follows_the_bytes_behind_a_linked_saved_caption(tmp_path: Path) -> None:
    doc = _saved_captions(tmp_path / "book", a="one")
    cache = doc.root / ".vision-cache"
    (cache / "kept.txt").write_text("two", encoding="utf-8")
    (cache / "b.json").symlink_to("kept.txt")
    first = fingerprint(doc, None)
    (cache / "kept.txt").write_text("six", encoding="utf-8")
    assert fingerprint(doc, None) != first


@with_pipes
def test_a_named_pipe_under_a_saved_captions_name_counts_as_a_dangling_link_does(
    tmp_path: Path,
) -> None:
    doc = _saved_captions(tmp_path / "book", a="one", b="")
    saved = doc.root / ".vision-cache" / "b.json"
    saved.unlink()
    saved.symlink_to("gone")
    as_a_dangling_link = fingerprint(doc, None)
    saved.unlink()
    os.mkfifo(saved)
    assert soon(lambda: fingerprint(doc, None)) == as_a_dangling_link


def _failed_picture(root: Path) -> Path:
    """A document whose one picture shows a failed caption, a failed one saved
    under its key too; returns that file."""
    _doc(root, "# Book\n\n![Image at a.png (extraction failed).](images/a.png)\n")
    (root / ".pagespeak-run.json").write_text(_VISION_ON, encoding="utf-8")
    image = picture(root / "images" / "a.png", 0)
    save_caption(root, image, "Image at a.png (description unavailable).")
    (saved,) = (root / ".vision-cache").glob("*.json")
    return saved


def test_the_gate_renews_its_advice_once_a_saved_caption_is_rewritten(tmp_path: Path) -> None:
    root = tmp_path / "book"
    saved = _failed_picture(root)

    def advice() -> str:
        lines = (root / ".pagespeak-verdict.md").read_text(encoding="utf-8").splitlines()
        (line,) = [x for x in lines if x.endswith(" (key `captions:a.png`)")]
        return line.removesuffix(" (key `captions:a.png`)")

    verify_paths([root])
    assert advice().endswith("is a failed one too: delete that file, then run vision again")

    saved.write_text(json.dumps({"caption": "A valve, side view."}), encoding="utf-8")
    with pytest.raises(PreconditionError, match=r"1 failing \(captions 1\)"):
        require_deliverable(root)
    assert advice().endswith(
        f'"extraction failed" in its place; .vision-cache/{saved.name} holds a caption '
        "the text does not show: rebuild the text from the saved captions"
    )


@with_pipes
@pytest.mark.parametrize("where", ["under the picture's key", "under another name"])
def test_a_named_pipe_among_the_saved_captions_is_not_waited_on(tmp_path: Path, where: str) -> None:
    root = tmp_path / "book"
    saved = _failed_picture(root)

    def advice() -> str:
        lines = (root / ".pagespeak-verdict.md").read_text(encoding="utf-8").splitlines()
        (line,) = [x for x in lines if x.endswith(" (key `captions:a.png`)")]
        return line.removesuffix(" (key `captions:a.png`)")

    verify_paths([root])
    assert advice().endswith("is a failed one too: delete that file, then run vision again")

    if where == "under the picture's key":
        saved.unlink()
        os.mkfifo(saved)
        ending = '"extraction failed" in its place'
    else:
        os.mkfifo(saved.with_name("other.json"))
        ending = "is a failed one too: delete that file, then run vision again"
    with pytest.raises(PreconditionError, match=r"1 failing \(captions 1\)"):
        soon(lambda: require_deliverable(root))
    assert advice().endswith(ending)
    soon(lambda: verify_paths([root]))
    assert advice().endswith(ending)


def test_the_gate_reuses_a_verdict_while_its_saved_captions_hold_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "book"
    saved = _failed_picture(root)
    verify_paths([root])
    saved.write_bytes(saved.read_bytes())
    os.utime(saved, (1, 1))

    def _no_rerun(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("re-verified an unchanged document")

    monkeypatch.setattr(_verify, "verify_document", _no_rerun)
    with pytest.raises(PreconditionError, match=r"1 failing \(captions 1\)"):
        require_deliverable(root)


def test_the_gate_refuses_a_failing_document_and_names_its_verdict(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book", "# Book\n\n![a](images/gone.png)\n")
    with pytest.raises(PreconditionError) as refused:
        require_deliverable(root)
    assert "book" in str(refused.value)
    assert ".pagespeak-verdict.md" in str(refused.value)


def test_the_gate_refuses_a_folder_holding_two_masters(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book")
    (root / "book.orig.md").write_text("# Old\n", encoding="utf-8")
    with pytest.raises(PreconditionError, match="more than one master"):
        require_deliverable(root)


def test_the_gate_passes_a_clean_export(tmp_path: Path) -> None:
    export = tmp_path / "exams"
    _doc(export / "exam-1")
    _doc(export / "exam-2")
    require_deliverable(export)


def test_the_gate_reuses_a_verdict_while_the_document_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _doc(tmp_path / "book")
    verify_paths([root])

    def _no_rerun(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("re-verified an unchanged document")

    monkeypatch.setattr(_verify, "verify_document", _no_rerun)
    require_deliverable(root)


def _titled_source(root: Path, pdf_dir: Path) -> None:
    """A source PDF under `pdf_dir`, recorded for `root`, printing a title its master lacks."""
    pytest.importorskip("pypdfium2")
    pytest.importorskip("fpdf")
    from pw_core.pipeline.run_record import file_sha256

    from tests.fixtures.pdf_pages import Page, body_lines, make_pdf

    pdf_dir.mkdir(parents=True, exist_ok=True)
    pdf = make_pdf(pdf_dir / "book.pdf", [Page(lines=body_lines(["Figure 1.1 The tower"]))])
    identity = {"file": "book.pdf", "sha256": file_sha256(pdf)}
    record = {"resolved_flags": {}, "source_identity": identity}
    (root / ".pagespeak-run.json").write_text(json.dumps(record), encoding="utf-8")


def test_the_gate_rechecks_a_pass_made_before_the_source_pdf_was_found(tmp_path: Path) -> None:
    root = _doc(tmp_path / "out" / "book")
    _titled_source(root, tmp_path / "in")
    (verdict,) = verify_paths([root], in_dir=tmp_path / "elsewhere")
    assert verdict.passed

    with pytest.raises(PreconditionError, match="printed_titles"):
        require_deliverable(root, in_dir=tmp_path / "in")


def test_the_source_pdf_is_looked_for_beside_the_out_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _doc(tmp_path / "conversions" / "out" / "book")
    _titled_source(root, tmp_path / "conversions" / "in" / "Books")
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")
    (verdict,) = verify_paths([root])
    assert [f.check for f in verdict.failing] == ["printed_titles"]


@_not_as_root
def test_a_recorded_source_pdf_that_cannot_be_read_is_reported_not_raised(tmp_path: Path) -> None:
    root = _doc(tmp_path / "out" / "book")
    _titled_source(root, tmp_path / "in")
    pdf = tmp_path / "in" / "book.pdf"
    pdf.chmod(0)
    try:
        (verdict,) = verify_paths([root], in_dir=tmp_path / "in")
        require_deliverable(root, in_dir=tmp_path / "in")
    finally:
        pdf.chmod(0o644)
    skipped = {r.check: r.skipped for r in verdict.results if r.skipped}
    assert "could not read book.pdf" in skipped["printed_titles"]


def test_a_stored_verdict_with_no_failing_list_is_rechecked(tmp_path: Path) -> None:
    root = _doc(tmp_path / "book", "# Book\n\n![a](images/gone.png)\n")
    verify_paths([root], in_dir=tmp_path / "in")
    stored_file = root / ".pagespeak-verdict.json"
    stored = json.loads(stored_file.read_text(encoding="utf-8"))
    stored_file.write_text(json.dumps({**stored, "failing": None}), encoding="utf-8")
    with pytest.raises(PreconditionError, match="image_links"):
        require_deliverable(root, in_dir=tmp_path / "in")


def test_the_gate_ignores_a_stale_delivery(tmp_path: Path) -> None:
    """Delivering is how a stale delivery gets fixed, so it cannot block delivery."""
    root = _doc(tmp_path / "out" / "book")
    stale = tmp_path / "delivery" / "book"
    stale.mkdir(parents=True)
    (stale / "book.md").write_text("# Old\n", encoding="utf-8")
    (verdict,) = verify_paths([root])
    assert [f.check for f in verdict.failing] == ["delivery_match"]
    require_deliverable(root)
