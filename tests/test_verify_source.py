"""Tests for services._verify_source — finding the source PDF and running the checks that read it."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from pw_core.pipeline.run_record import file_sha256

from pagespeak.services._source_map import (
    SOURCE_MAP_FILENAME,
    read_source_map,
    write_source_map,
)
from pagespeak.services._verify_doc import VerifyDoc
from pagespeak.services._verify_source import locate_pdf, source_checks
from tests.fixtures.pdf_pages import Page, body_lines, make_pdf

pytest.importorskip("pypdfium2")
pytest.importorskip("fpdf")

_SENTENCE = "The tower guides the passing ships at night."


def _doc(root: Path, master: str, identity: dict[str, str] | None = None) -> VerifyDoc:
    root.mkdir(parents=True, exist_ok=True)
    (root / "book.md").write_text(master, encoding="utf-8")
    if identity is not None:
        record = {"resolved_flags": {}, "source_identity": identity}
        (root / ".pagespeak-run.json").write_text(json.dumps(record), encoding="utf-8")
    return VerifyDoc(root, root / "book.md")


def _pdf(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pages = [
        Page(
            lines=body_lines([_SENTENCE, "Figure 1.1 The tower"]),
            bookmark=(0, "Chapter 1 Tower"),
        ),
        Page(lines=body_lines(["Table 1.2 Lamps"]), bookmark=(1, "1.1 Lamps")),
    ]
    return make_pdf(path, pages)


def test_the_pdf_is_found_by_its_recorded_name_and_checksum(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "in" / "Some Folder" / "Harbour Light.pdf")
    doc = _doc(
        tmp_path / "out" / "harbour-light",
        "# A\n",
        {"file": "Harbour Light.pdf", "sha256": file_sha256(pdf)},
    )
    assert locate_pdf(doc, None, tmp_path / "in") == (pdf, "")


def test_a_recorded_name_with_brackets_is_matched_as_written(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "in" / "Harbour Light [2nd ed].pdf")
    doc = _doc(
        tmp_path / "out" / "book",
        "# A\n",
        {"file": "Harbour Light [2nd ed].pdf", "sha256": file_sha256(pdf)},
    )
    assert locate_pdf(doc, None, tmp_path / "in") == (pdf, "")


def test_a_recorded_absolute_input_is_looked_up_by_its_file_name(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "in" / "Harbour Light.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n")
    record = {"resolved_flags": {}, "input": str(tmp_path / "elsewhere" / "Harbour Light.pdf")}
    (doc.root / ".pagespeak-run.json").write_text(json.dumps(record), encoding="utf-8")
    assert locate_pdf(doc, None, tmp_path / "in") == (pdf, "")


def test_a_pdf_with_another_checksum_is_not_the_source(tmp_path: Path) -> None:
    _pdf(tmp_path / "in" / "Harbour Light.pdf")
    doc = _doc(
        tmp_path / "out" / "harbour-light",
        "# A\n",
        {"file": "Harbour Light.pdf", "sha256": "0" * 64},
    )
    found, reason = locate_pdf(doc, None, tmp_path / "in")
    assert found is None and "SHA-256 differs" in reason


def test_a_docx_source_has_no_pdf(tmp_path: Path) -> None:
    doc = _doc(tmp_path / "out" / "deck", "# A\n", {"file": "deck.docx"})
    found, reason = locate_pdf(doc, None, tmp_path / "in")
    assert found is None and ".docx" in reason


def test_a_guessed_pdf_is_not_used_without_a_fingerprint(tmp_path: Path) -> None:
    _pdf(tmp_path / "in" / "Book of Lamps.pdf")
    doc = _doc(tmp_path / "out" / "lamps-exam", "# A\n")
    record = {"resolved_flags": {}, "input": "book.raw.md"}
    (doc.root / ".pagespeak-run.json").write_text(json.dumps(record), encoding="utf-8")
    found, reason = locate_pdf(doc, None, tmp_path / "in")
    assert found is None and "no SHA-256 on record" in reason


def test_a_markdown_source_is_not_blamed_on_an_unrelated_pdf(tmp_path: Path) -> None:
    _pdf(tmp_path / "in" / "Book of Lamps.pdf")
    doc = _doc(tmp_path / "out" / "notes", "# A\n", {"file": "book.md", "sha256": "0" * 64})
    found, reason = locate_pdf(doc, None, tmp_path / "in")
    assert found is None and ".md" in reason and "Lamps" not in reason


def test_the_source_map_names_the_pdf(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "elsewhere" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n")
    write_source_map(doc.root, pdf=pdf, pages=[(1, 2)], body=None, pictures=[])
    assert locate_pdf(doc, read_source_map(doc.root), tmp_path / "in") == (pdf.resolve(), "")


def test_a_map_pdf_replaced_since_the_build_is_not_the_source(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "elsewhere" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n")
    write_source_map(doc.root, pdf=pdf, pages=[(1, 2)], body=None, pictures=[])
    make_pdf(pdf, [Page(lines=body_lines(["A later edition."]))])
    found, reason = locate_pdf(doc, read_source_map(doc.root), tmp_path / "in")
    assert found is None and "changed since the build" in reason


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads a file whatever its mode"
)
def test_a_map_pdf_that_cannot_be_read_is_reported_not_raised(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "elsewhere" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n")
    write_source_map(doc.root, pdf=pdf, pages=[(1, 2)], body=None, pictures=[])
    pdf.chmod(0)
    try:
        found, reason = locate_pdf(doc, read_source_map(doc.root), tmp_path / "in")
    finally:
        pdf.chmod(0o644)
    assert found is None and "cannot be read" in reason


def test_a_map_pdf_that_moved_is_found_under_the_input_folder(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "elsewhere" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n")
    write_source_map(doc.root, pdf=pdf, pages=[(1, 2)], body=None, pictures=[])
    moved = tmp_path / "in" / "Books" / "book.pdf"
    moved.parent.mkdir(parents=True)
    pdf.rename(moved)
    assert locate_pdf(doc, read_source_map(doc.root), tmp_path / "in") == (moved, "")


def _map_without_sha256(doc: VerifyDoc, pdf: Path) -> None:
    write_source_map(doc.root, pdf=pdf, pages=[(1, 2)], body=None, pictures=[])
    smap = json.loads((doc.root / SOURCE_MAP_FILENAME).read_text(encoding="utf-8"))
    del smap["source"]["sha256"]
    (doc.root / SOURCE_MAP_FILENAME).write_text(json.dumps(smap), encoding="utf-8")


def test_a_map_without_a_sha256_has_its_pdf_used_with_no_bytes_check(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "elsewhere" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n")
    _map_without_sha256(doc, pdf)
    make_pdf(pdf, [Page(lines=body_lines(["A later edition."]))])
    assert locate_pdf(doc, read_source_map(doc.root), tmp_path / "in") == (pdf.resolve(), "")


@pytest.mark.parametrize("map_sha256", [True, False])
def test_a_same_named_pdf_with_other_bytes_counts_only_without_a_sha256(
    tmp_path: Path, map_sha256: bool
) -> None:
    pdf = _pdf(tmp_path / "elsewhere" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n")
    if map_sha256:
        write_source_map(doc.root, pdf=pdf, pages=[(1, 2)], body=None, pictures=[])
    else:
        _map_without_sha256(doc, pdf)
    pdf.unlink()
    (tmp_path / "in").mkdir()
    other = make_pdf(tmp_path / "in" / "book.pdf", [Page(lines=body_lines(["Another book."]))])
    found, _ = locate_pdf(doc, read_source_map(doc.root), tmp_path / "in")
    assert found == (None if map_sha256 else other)


def test_in_dir_on_the_folder_holding_the_pdf_looks_there_by_the_same_rules(tmp_path: Path) -> None:
    doc = _doc(tmp_path / "out" / "book", "# A\n")
    shelf = tmp_path / "shelf" / "sub"
    pdf = _pdf(shelf / "book.pdf")
    assert locate_pdf(doc, None, shelf)[0] == pdf
    assert locate_pdf(doc, None, shelf.parent)[0] is None
    pdf.rename(shelf / "book guide.pdf")
    assert locate_pdf(doc, None, shelf)[0] is None


_SOURCE_PARAGRAPH = (
    "The documents are found the way `deliver` finds them — a folder holding a master `.md`, or a"
    " folder of such folders — so verify checks exactly what deliver would hand off. A folder "
    "holding two master `.md` files (a backup copy beside the master counts) is refused: one "
    "folder gets one verdict. Every path is checked before any verdict is written. The source PDF"
    " is the one the source map names while that file is there and its bytes match the map's "
    "`sha256`; a map that holds no `sha256` has its file used while it is there, with no bytes "
    "check. Otherwise the PDF is looked up under `--in-dir` by the rules in "
    "[repair-tables.md](repair-tables.md#finding-the-source-pdf), with the file name and `sha256`"
    " of the source map when there is one (a run record's SHA-256 is then not read) and of the "
    "run record when there is none. `--in-dir` defaults to the `in` folder beside the document's "
    "`out` folder (`conversions/in` for `conversions/out/<doc>`, wherever verify is run from), "
    "else `conversions/in`."
)


def test_with_a_map_a_run_record_s_sha256_is_not_read(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "elsewhere" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n", {"file": "book.pdf", "sha256": file_sha256(pdf)})
    _map_without_sha256(doc, pdf)
    pdf.unlink()
    (tmp_path / "in").mkdir()
    other = make_pdf(tmp_path / "in" / "book.pdf", [Page(lines=body_lines(["Another book."]))])
    assert locate_pdf(doc, read_source_map(doc.root), tmp_path / "in") == (other, "")
    assert locate_pdf(doc, None, tmp_path / "in")[0] is None


def test_the_docs_state_which_pdf_verify_reads() -> None:
    doc = Path(__file__).resolve().parents[1] / "docs" / "verify.md"
    assert _SOURCE_PARAGRAPH in doc.read_text(encoding="utf-8").splitlines()


def test_source_checks_compare_titles_and_outline(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "in" / "book.pdf")
    master = f"# Chapter 1 Tower\n\n{_SENTENCE}\n\n![tower](images/h.png)\n\nFigure 1.1 The tower\n"
    doc = _doc(tmp_path / "out" / "book", master, {"file": "book.pdf", "sha256": file_sha256(pdf)})

    located = locate_pdf(doc, None, tmp_path / "in")
    results = {r.check: r for r in source_checks(doc, None, located)}

    assert [f.key for f in results["printed_titles"].findings] == [
        "printed_titles:missing:Table 1.2"
    ]
    assert [f.key for f in results["outline"].findings] == ["outline:missing:1.1 Lamps"]
    assert not results["outline"].findings[0].blocking


def test_without_a_pdf_the_checks_say_why(tmp_path: Path) -> None:
    doc = _doc(tmp_path / "out" / "book", "# A\n", {"file": "book.pdf"})
    results = source_checks(doc, None, locate_pdf(doc, None, tmp_path / "in"))
    assert [r.check for r in results] == [
        "printed_titles",
        "outline",
        "line_coverage",
        "line_joins",
        "picture_coverage",
    ]
    assert all(r.skipped and "no source PDF" in r.skipped for r in results)


def test_without_pypdfium2_the_checks_name_the_extras_that_carry_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = _pdf(tmp_path / "in" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n", {"file": "book.pdf", "sha256": file_sha256(pdf)})
    located = locate_pdf(doc, None, tmp_path / "in")

    def _missing(*_args: object, **_kwargs: object) -> object:
        raise ImportError("No module named 'pypdfium2'")

    monkeypatch.setattr("pagespeak.services._verify_source.page_count", _missing)
    monkeypatch.setattr("pagespeak.services._verify_source.read_pages", _missing)
    reasons = {r.skipped for r in source_checks(doc, None, located)}
    assert reasons == {"needs pypdfium2 (the pdf, pdf-marker, tophat or layout extra)"}


def test_line_and_picture_checks_need_a_source_map(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "in" / "book.pdf")
    doc = _doc(tmp_path / "out" / "book", "# A\n", {"file": "book.pdf", "sha256": file_sha256(pdf)})
    located = locate_pdf(doc, None, tmp_path / "in")
    results = {r.check: r for r in source_checks(doc, None, located)}
    assert "no source map" in (results["line_coverage"].skipped or "")
    assert results["printed_titles"].ran


def test_with_a_source_map_every_check_runs(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "elsewhere" / "book.pdf")
    master = (
        f"# Chapter 1 Tower\n\n{_SENTENCE}\n\n![tower](images/h.png)\n\n"
        "Figure 1.1 The tower\n\n## 1.1 Lamps\n\nTable 1.2 Lamps\n"
    )
    doc = _doc(tmp_path / "out" / "book", master)
    write_source_map(doc.root, pdf=pdf, pages=[(1, 2)], body=(50.0, 760.0), pictures=[])
    smap = read_source_map(doc.root)
    results = source_checks(doc, smap, locate_pdf(doc, smap, tmp_path / "in"))
    assert all(r.ran for r in results)
    assert [f.key for r in results for f in r.findings] == []

    lost = _doc(doc.root, master.replace(_SENTENCE, ""))
    results = source_checks(lost, smap, locate_pdf(lost, smap, tmp_path / "in"))
    assert [f.key for r in results if r.check == "line_coverage" for f in r.findings] == [
        f"line_coverage:p1:{_SENTENCE}"
    ]
