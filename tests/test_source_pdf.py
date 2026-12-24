"""Finding the source PDF a converted document was made from."""

from __future__ import annotations

import itertools
import os
import random
import unicodedata
from pathlib import Path
from typing import Literal

import pytest
from pw_core.pipeline.run_record import file_sha256

from pagespeak.services._source_pdf import (
    SourcePdf,
    find_source_pdf,
    locate_source_pdf,
    readable_sha256,
    recorded_source,
    recorded_source_of,
)

from .fixtures.pipes import soon, with_pipes
from .fixtures.source_pdf_layouts import (
    _CHANGELOG_LOOKUP,
    _LOOKUP_RULE,
    NAME_KINDS,
    RECORD_SHAPES,
    SHA_KINDS,
    build_case,
    documented,
)

_Form = Literal["NFC", "NFD"]

_UNREADABLE_RECORDS = [
    pytest.param(b'{"input": "caf\xe9.pdf"}', id="not-utf8"),
    pytest.param(b'{"input": "doc.pdf", "n": ' + b"1" * 5000 + b"}", id="huge-integer"),
    pytest.param(b"[" * 100_000 + b"]" * 100_000, id="deep-nesting"),
]


def test_find_source_pdf_token_overlap(tmp_path: Path) -> None:
    """Auto-locate tolerates naming drift (spaces, version suffixes, casing)."""
    for name in [
        "Acme Device User Guide v12.2.pdf",
        "ACME MAIN Manual 14.0.pdf",
        "Generic zx100 Manual.pdf",
        "unrelated handbook.pdf",
    ]:
        (tmp_path / name).write_bytes(b"%PDF-1.4\n")
    assert (
        find_source_pdf("acme-device-user-guide", tmp_path).name
        == "Acme Device User Guide v12.2.pdf"
    )
    assert find_source_pdf("acme-main-manual-14", tmp_path).name == "ACME MAIN Manual 14.0.pdf"
    assert find_source_pdf("generic-zx100-gadget", tmp_path).name == "Generic zx100 Manual.pdf"
    assert find_source_pdf("obscure-database-tool-guide", tmp_path) is None  # no good match


def test_find_source_pdf_reaches_into_a_symlinked_bundle(tmp_path: Path) -> None:
    upstream = tmp_path / "upstream" / "acme-main-manual-14"
    upstream.mkdir(parents=True)
    (upstream / "acme-main-manual-14.pdf").write_bytes(b"%PDF-1.4\n")
    (upstream / "manifest.json").write_text("{}", encoding="utf-8")
    staging = tmp_path / "in"
    staging.mkdir()
    (staging / "acme-main-manual-14").symlink_to(upstream)

    assert list(staging.rglob("*.pdf")) == [], "precondition: rglob cannot see it"
    found = find_source_pdf("acme-main-manual-14-guide", staging)
    assert found is not None and found.name == "acme-main-manual-14.pdf"


def _fake_pdf(path: Path, tag: bytes = b"") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4\n" + tag)
    return path


@pytest.mark.parametrize("record", _UNREADABLE_RECORDS)
def test_a_record_that_cannot_be_read_names_no_source(tmp_path: Path, record: bytes) -> None:
    (tmp_path / ".pagespeak-run.json").write_bytes(record)
    assert recorded_source_of(tmp_path) == (None, None)


def test_recorded_name_and_fingerprint_find_the_pdf(tmp_path: Path) -> None:
    pdf = _fake_pdf(tmp_path / "in" / "Some Folder" / "Harbour Light.pdf")
    got = locate_source_pdf(
        "harbour-light", tmp_path / "in", name="Harbour Light.pdf", sha256=file_sha256(pdf)
    )
    assert got == SourcePdf(pdf, "")


def test_the_copy_with_the_recorded_fingerprint_wins(tmp_path: Path) -> None:
    _fake_pdf(tmp_path / "in" / "a" / "Harbour Light.pdf", b"old edition")
    right = _fake_pdf(tmp_path / "in" / "b" / "Harbour Light.pdf", b"this one")
    got = locate_source_pdf(
        "harbour-light", tmp_path / "in", name="Harbour Light.pdf", sha256=file_sha256(right)
    )
    assert got.path == right


def test_a_recorded_pdf_inside_a_linked_bundle_is_found(tmp_path: Path) -> None:
    upstream = tmp_path / "upstream" / "harbour-light"
    pdf = _fake_pdf(upstream / "harbour-light.pdf")
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "harbour-light").symlink_to(upstream)
    got = locate_source_pdf(
        "harbour-light", tmp_path / "in", name="harbour-light.pdf", sha256=file_sha256(pdf)
    )
    assert got.path is not None and got.path.name == "harbour-light.pdf"


def test_a_recorded_pdf_in_a_linked_bundle_is_found_whatever_the_document_is_called(
    tmp_path: Path,
) -> None:
    upstream = tmp_path / "upstream" / "harbour-light"
    pdf = _fake_pdf(upstream / "harbour-light.pdf")
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "harbour-light").symlink_to(upstream)
    got = locate_source_pdf("exam-7", tmp_path / "in", name="harbour-light.pdf", sha256=None)
    assert got.path == tmp_path / "in" / "harbour-light" / "harbour-light.pdf"
    assert got.path.read_bytes() == pdf.read_bytes()


def test_without_a_fingerprint_a_file_of_the_recorded_name_is_used_else_the_stem_pdf(
    tmp_path: Path,
) -> None:
    in_dir = tmp_path / "in"
    exact = _fake_pdf(in_dir / "exam-7.pdf", b"another")
    _fake_pdf(in_dir / "b" / "exam-7.pdf", b"deeper")
    _fake_pdf(in_dir / "a" / "guide.pdf", b"other case")
    assert locate_source_pdf("exam-7", in_dir, name="Guide.pdf", sha256=None).path == exact
    named = _fake_pdf(in_dir / "a" / "b" / "Guide.pdf", b"unchecked")
    assert locate_source_pdf("exam-7", in_dir, name="Guide.pdf", sha256=None).path == named
    exact.unlink()
    got = locate_source_pdf("exam-7", in_dir, name="Other.pdf", sha256=None)
    assert got.path is None and got.reason


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads a file whatever its mode"
)
def test_a_candidate_that_cannot_be_read_is_reported_not_raised(tmp_path: Path) -> None:
    pdf = _fake_pdf(tmp_path / "in" / "Harbour Light.pdf")
    pdf.chmod(0)
    try:
        got = locate_source_pdf(
            "harbour-light", tmp_path / "in", name="Harbour Light.pdf", sha256="0" * 64
        )
    finally:
        pdf.chmod(0o644)
    assert got.path is None and got.reason.startswith("could not read Harbour Light.pdf")


@pytest.mark.parametrize(
    "kind",
    [
        "a folder",
        "a dangling link",
        pytest.param("a named pipe", marks=with_pipes),
        pytest.param("a link to a named pipe", marks=with_pipes),
    ],
)
def test_what_is_no_plain_file_has_no_digest_and_is_not_opened(tmp_path: Path, kind: str) -> None:
    path = tmp_path / "thing"
    if kind == "a folder":
        path.mkdir()
    elif kind == "a dangling link":
        path.symlink_to("gone")
    elif kind == "a named pipe":
        os.mkfifo(path)
    else:
        os.mkfifo(tmp_path / "pipe")
        path.symlink_to("pipe")
    assert soon(lambda: readable_sha256(path)) is None


def test_a_plain_file_has_its_digest_through_a_link_too(tmp_path: Path) -> None:
    pdf = _fake_pdf(tmp_path / "a.pdf")
    (tmp_path / "link").symlink_to("a.pdf")
    assert readable_sha256(pdf) == readable_sha256(tmp_path / "link") == file_sha256(pdf)


def test_a_document_converted_from_html_has_no_pdf(tmp_path: Path) -> None:
    _fake_pdf(tmp_path / "in" / "Acme Device User Guide.pdf")
    got = locate_source_pdf(
        "widget-user-guide", tmp_path / "in", name="widget-user-guide.html", sha256="0" * 64
    )
    assert got.path is None and ".html" in got.reason and "Acme" not in got.reason


def test_a_word_overlap_pick_needs_the_recorded_fingerprint(tmp_path: Path) -> None:
    _fake_pdf(tmp_path / "in" / "Acme Device User Guide v12.2.pdf")
    got = locate_source_pdf(
        "acme-device-user-guide", tmp_path / "in", name="acme.raw.md", sha256="0" * 64
    )
    assert got.path is None and "SHA-256 differs" in got.reason


def test_a_confirmed_word_overlap_pick_is_used(tmp_path: Path) -> None:
    pdf = _fake_pdf(tmp_path / "in" / "Acme Device User Guide v12.2.pdf")
    got = locate_source_pdf(
        "acme-device-user-guide", tmp_path / "in", name=None, sha256=file_sha256(pdf)
    )
    assert got == SourcePdf(pdf, "")


def test_without_a_fingerprint_only_the_exact_name_is_used(tmp_path: Path) -> None:
    exact = _fake_pdf(tmp_path / "in" / "harbour-light.pdf")
    assert locate_source_pdf("harbour-light", tmp_path / "in", name=None, sha256=None).path == exact
    _fake_pdf(tmp_path / "in" / "Acme Device User Guide v12.2.pdf")
    guess = locate_source_pdf("acme-device-user-guide", tmp_path / "in", name=None, sha256=None)
    assert guess.path is None and "no SHA-256 on record" in guess.reason


@pytest.mark.parametrize("shape", ["folder", "dangling link", "link loop", "other letter case"])
def test_without_a_fingerprint_a_stem_pdf_that_is_not_that_file_is_not_used(
    tmp_path: Path, shape: str
) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    direct = in_dir / "harbour-light.pdf"
    if shape == "folder":
        _fake_pdf(direct / "inner.pdf")
    elif shape == "dangling link":
        direct.symlink_to(tmp_path / "nowhere.pdf")
    elif shape == "link loop":
        direct.symlink_to(direct)
    else:
        _fake_pdf(in_dir / "HARBOUR-LIGHT.pdf")
    got = locate_source_pdf("harbour-light", in_dir, name=None, sha256=None)
    assert got.path is None and got.reason


@pytest.mark.parametrize(("stem_form", "file_form"), [("NFC", "NFD"), ("NFD", "NFC")])
def test_a_stem_pdf_in_another_unicode_form_is_used_as_spelled_on_disk(
    tmp_path: Path, stem_form: _Form, file_form: _Form
) -> None:
    stem = unicodedata.normalize(stem_form, "café-notes")
    pdf = _fake_pdf(tmp_path / "in" / unicodedata.normalize(file_form, "café-notes.pdf"))
    in_dir = tmp_path / "in"
    assert find_source_pdf(stem, in_dir) == pdf
    assert locate_source_pdf(stem, in_dir, name=None, sha256=None) == SourcePdf(pdf, "")
    assert locate_source_pdf(stem, in_dir, name=None, sha256=file_sha256(pdf)).path == pdf
    assert find_source_pdf(unicodedata.normalize(stem_form, "Café-notes"), in_dir) is None


def test_without_a_fingerprint_a_link_to_the_stem_pdf_is_used(tmp_path: Path) -> None:
    pdf = _fake_pdf(tmp_path / "shelf" / "harbour-light.pdf")
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "harbour-light.pdf").symlink_to(pdf)
    got = locate_source_pdf("harbour-light", tmp_path / "in", name=None, sha256=None)
    assert got == SourcePdf(tmp_path / "in" / "harbour-light.pdf", "")


@pytest.mark.parametrize("shape", ["folder", "dangling link", "link loop"])
def test_an_entry_named_like_a_pdf_that_is_not_a_file_does_not_hide_the_recorded_bytes(
    tmp_path: Path, shape: str
) -> None:
    hider = tmp_path / "in" / "a" / "harbour light v2.pdf"
    hider.parent.mkdir(parents=True)
    if shape == "folder":
        hider.mkdir()
    elif shape == "dangling link":
        hider.symlink_to(tmp_path / "nowhere.pdf")
    else:
        hider.symlink_to(hider)
    pdf = _fake_pdf(tmp_path / "in" / "b" / "harbour light guide.pdf")
    got = locate_source_pdf("harbour-light", tmp_path / "in", name=None, sha256=file_sha256(pdf))
    assert got == SourcePdf(pdf, "")


def test_a_folder_named_stem_pdf_does_not_hide_the_file_with_the_recorded_bytes(
    tmp_path: Path,
) -> None:
    _fake_pdf(tmp_path / "in" / "harbour-light.pdf" / "inner.pdf")
    pdf = _fake_pdf(tmp_path / "in" / "b" / "harbour light guide.pdf")
    got = locate_source_pdf("harbour-light", tmp_path / "in", name=None, sha256=file_sha256(pdf))
    assert got == SourcePdf(pdf, "")


def test_a_folder_of_the_recorded_name_is_not_read_as_a_candidate(tmp_path: Path) -> None:
    (tmp_path / "in" / "a" / "Guide.pdf").mkdir(parents=True)
    _fake_pdf(tmp_path / "in" / "b" / "Guide.pdf", b"other edition")
    got = locate_source_pdf("exam-7", tmp_path / "in", name="Guide.pdf", sha256="0" * 64)
    assert got.path is None and "SHA-256 differs" in got.reason


def test_a_recorded_name_with_brackets_is_matched_as_written(tmp_path: Path) -> None:
    pdf = _fake_pdf(tmp_path / "in" / "a" / "Guide [1].pdf")
    _fake_pdf(tmp_path / "in" / "a" / "Guide 1.pdf", b"another")
    got = locate_source_pdf(
        "exam-7", tmp_path / "in", name="Guide [1].pdf", sha256=file_sha256(pdf)
    )
    assert got == SourcePdf(pdf, "")


def test_a_recorded_name_in_another_letter_case_is_not_that_file(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    _fake_pdf(in_dir / "sub" / "Harbour Light.pdf", b"x")

    found = locate_source_pdf("harbour-light", in_dir, name="harbour light.pdf", sha256=None)

    assert found.path is None


def test_a_record_naming_its_pdf_as_input_is_held_to_the_recorded_bytes(tmp_path: Path) -> None:
    _fake_pdf(tmp_path / "in" / "a" / "Guide.pdf", b"old edition")
    right = _fake_pdf(tmp_path / "in" / "b" / "Guide.pdf", b"this one")
    record = {"input": "Guide.pdf", "input_sha256": file_sha256(right)}
    assert recorded_source(record) == ("Guide.pdf", file_sha256(right))
    name, sha = recorded_source(record)
    assert locate_source_pdf("exam-7", tmp_path / "in", name=name, sha256=sha).path == right


def test_a_checkpoint_name_in_capitals_counts_as_another_format(tmp_path: Path) -> None:
    _fake_pdf(tmp_path / "in" / "exam-7.pdf")
    got = locate_source_pdf("exam-7", tmp_path / "in", name="exam-7.RAW.MD", sha256=None)
    assert got.path is None and got.reason


def test_a_checkpoint_input_holds_no_source_fingerprint() -> None:
    assert recorded_source({"input": "doc.raw.md", "input_sha256": "0" * 64}) == (
        "doc.raw.md",
        None,
    )


@pytest.mark.parametrize("name", ["doc.cleaned.md", "doc.RAW.MD", ""])
def test_another_format_input_with_a_fingerprint_still_gets_no_pdf(
    tmp_path: Path, name: str
) -> None:
    pdf = _fake_pdf(tmp_path / "in" / "doc.pdf")
    recorded, sha = recorded_source({"input": name, "input_sha256": file_sha256(pdf)})
    got = locate_source_pdf("doc", tmp_path / "in", name=recorded, sha256=sha)
    assert got.path is None and got.reason


def test_a_pdf_beside_the_input_folder_is_not_used(tmp_path: Path) -> None:
    in_dir = tmp_path / "up" / "in"
    in_dir.mkdir(parents=True)
    guide = _fake_pdf(tmp_path / "up" / "Guide.pdf")
    words = _fake_pdf(tmp_path / "up" / "harbour light guide.pdf", b"w")
    assert locate_source_pdf("exam-7", in_dir, name="Guide.pdf", sha256=None).path is None
    got = locate_source_pdf("exam-7", in_dir, name="Guide.pdf", sha256=file_sha256(guide))
    assert got.path is None
    got = locate_source_pdf("harbour-light", in_dir, name=None, sha256=file_sha256(words))
    assert got.path is None
    assert find_source_pdf("harbour-light", in_dir) is None


def test_nothing_under_the_input_folder_says_so(tmp_path: Path) -> None:
    got = locate_source_pdf("harbour-light", tmp_path / "missing", name=None, sha256=None)
    assert got.path is None and got.reason.startswith("no source PDF found")


def test_a_returned_pdf_never_contradicts_a_recorded_fingerprint(tmp_path: Path) -> None:
    rng = random.Random(0)
    words = ["acme", "device", "user", "guide", "manual", "widget", "pro", "11", "12"]
    in_dir = tmp_path / "in"
    pdfs = [
        _fake_pdf(in_dir / f"{' '.join(rng.sample(words, 3))}.pdf", bytes([i])) for i in range(12)
    ]
    for _ in range(500):
        stem = "-".join(rng.sample(words, rng.randint(1, 3)))
        name = rng.choice([None, f"{stem}.html", f"{stem}.raw.md", rng.choice(pdfs).name])
        sha = rng.choice([None, "0" * 64, file_sha256(rng.choice(pdfs))])
        got = locate_source_pdf(stem, in_dir, name=name, sha256=sha)
        if got.path is None:
            assert got.reason
            continue
        assert got.reason == ""
        assert sha is None or file_sha256(got.path) == sha
        assert name is None or not name.endswith(".html")


def test_the_lookup_finds_the_pdf_the_docs_name(tmp_path: Path) -> None:
    rng = random.Random(20261206)
    every: list[tuple[str | None, str | None, bool, str | None]] = list(
        itertools.product(NAME_KINDS, SHA_KINDS, (False, True), RECORD_SHAPES)
    )
    for i, (name_kind, sha_kind, stem_pdf, shape) in enumerate(
        every + [(None, None, False, None)] * 300
    ):
        case = build_case(
            rng,
            tmp_path / str(i),
            name_kind=name_kind,
            sha_kind=sha_kind,
            stem_pdf=stem_pdf,
            shape=shape,
        )
        name, sha = recorded_source(case.record)
        assert sha == case.sha256, (i, case.record)
        got = locate_source_pdf(case.stem, case.in_dir, name=name, sha256=sha).path
        assert documented(case, got), (i, case, got)


def test_the_docs_state_the_lookup_rule() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "docs/repair-tables.md").read_text(encoding="utf-8")
    section = text.split("\n## Finding the source PDF\n", 1)[1].split("\n## ", 1)[0]
    assert [line for line in section.splitlines() if line.strip()] == list(_LOOKUP_RULE)
    assert _CHANGELOG_LOOKUP in (root / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
