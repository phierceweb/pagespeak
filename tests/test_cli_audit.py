"""Tests for cli/_audit.py — the `pagespeak audit` subcommand."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from pagespeak.cli import app

runner = CliRunner()


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_audit_clean_dir_exits_zero(tmp_path: Path) -> None:
    _write(tmp_path / "doc.md", "perfectly fine prose\n")
    result = runner.invoke(app, ["audit", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "0 errors" in result.output


def test_audit_defective_dir_exits_one_with_report(tmp_path: Path) -> None:
    _write(tmp_path / "doc.md", "T3 &lt; 34F and �\n")
    result = runner.invoke(app, ["audit", str(tmp_path)])
    assert result.exit_code == 1
    assert "html_entity" in result.output
    assert "replacement_char" in result.output
    assert "doc.md" in result.output


def test_audit_warnings_only_exits_zero(tmp_path: Path) -> None:
    body = "\n".join(f"## Important note:\n\nbody {i}\n" for i in range(5))
    _write(tmp_path / "doc.md", body)
    result = runner.invoke(app, ["audit", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "duplicate_heading" in result.output


def test_audit_multiple_paths_aggregate(tmp_path: Path) -> None:
    a = tmp_path / "a"
    b = tmp_path / "b"
    _write(a / "doc.md", "x &lt; y\n")
    _write(b / "doc.md", "p � q\n")
    result = runner.invoke(app, ["audit", str(a), str(b)])
    assert result.exit_code == 1
    assert "2 errors" in result.output


def test_audit_summary_only_flag(tmp_path: Path) -> None:
    _write(tmp_path / "doc.md", "T3 &lt; 34F\n")
    result = runner.invoke(app, ["audit", str(tmp_path), "--summary-only"])
    assert result.exit_code == 1
    assert "html_entity" in result.output
    assert ":1 " not in result.output


def test_audit_missing_path_fails(tmp_path: Path) -> None:
    result = runner.invoke(app, ["audit", str(tmp_path / "nope")])
    assert result.exit_code != 0


def test_audit_text_coverage_with_an_explicit_source(tmp_path: Path, monkeypatch) -> None:
    import pagespeak.services._audit as audit_mod
    from pagespeak.services._audit_checks import AuditFinding

    doc = tmp_path / "doc"
    _write(doc / "doc.raw.md", "# Doc\n\nbody\n")
    _write(doc / "doc.md", "# Doc\n\nbody\n")
    pdf = _write(tmp_path / "Doc Source.pdf", "%PDF-1.4\n")
    finding = AuditFinding(check="text_coverage", severity="warning", line=1, message="0.500 of x")
    monkeypatch.setattr(audit_mod, "check_text_coverage", lambda md, src: [finding])

    result = runner.invoke(app, ["audit", str(doc), "--text-coverage", "--source", str(pdf)])
    assert result.exit_code == 0, result.output  # a coverage finding is a warning
    assert "text_coverage" in result.output
    assert "text coverage: 1 doc(s) checked" in result.output


def test_text_coverage_skips_a_document_that_did_not_come_from_a_pdf(
    tmp_path: Path, monkeypatch
) -> None:
    import json

    import pagespeak.services._audit as audit_mod

    doc = tmp_path / "widget-user-guide"
    _write(doc / "widget-user-guide.raw.md", "# Doc\n\nbody\n")
    _write(doc / "widget-user-guide.md", "# Doc\n\nbody\n")
    record = {"source_identity": {"file": "widget-user-guide.html", "sha256": "0" * 64}}
    _write(doc / ".pagespeak-run.json", json.dumps(record))
    _write(tmp_path / "in" / "Acme Device User Guide.pdf", "%PDF-1.4\n")
    called: list[Path] = []
    monkeypatch.setattr(audit_mod, "check_text_coverage", lambda md, src: called.append(src) or [])

    result = runner.invoke(
        app, ["audit", str(doc), "--text-coverage", "--in-dir", str(tmp_path / "in")]
    )

    assert result.exit_code == 0, result.output
    assert called == []
    assert "0 doc(s) checked against their source PDF; no source PDF: widget-user-guide" in (
        result.output
    )


def test_text_coverage_checks_the_pdf_the_record_names(tmp_path: Path, monkeypatch) -> None:
    import hashlib
    import json

    import pagespeak.services._audit as audit_mod

    doc = tmp_path / "widget-user-guide"
    _write(doc / "widget-user-guide.raw.md", "# Doc\n\nbody\n")
    _write(doc / "widget-user-guide.md", "# Doc\n\nbody\n")
    pdf = _write(tmp_path / "in" / "Acme Manual 3.pdf", "%PDF-1.4\n")
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    record = {"source_identity": {"file": "Acme Manual 3.pdf", "sha256": sha}}
    _write(doc / ".pagespeak-run.json", json.dumps(record))
    called: list[Path] = []
    monkeypatch.setattr(audit_mod, "check_text_coverage", lambda md, src: called.append(src) or [])

    result = runner.invoke(
        app, ["audit", str(doc), "--text-coverage", "--in-dir", str(tmp_path / "in")]
    )

    assert result.exit_code == 0, result.output
    assert called == [pdf]
    assert "text coverage: 1 doc(s) checked" in result.output


def test_audit_source_without_text_coverage_is_refused(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    _write(doc / "doc.md", "body\n")
    pdf = _write(tmp_path / "doc.pdf", "%PDF-1.4\n")
    result = runner.invoke(app, ["audit", str(doc), "--source", str(pdf)])
    assert result.exit_code != 0


def test_audit_source_needs_exactly_one_document(tmp_path: Path) -> None:
    """One source PDF cannot stand for several documents."""
    a, b = tmp_path / "a", tmp_path / "b"
    _write(a / "a.md", "body\n")
    _write(b / "b.md", "body\n")
    pdf = _write(tmp_path / "a.pdf", "%PDF-1.4\n")
    result = runner.invoke(app, ["audit", str(a), str(b), "--text-coverage", "--source", str(pdf)])
    assert result.exit_code != 0


_RICH_DECORATION_RE = re.compile(r"\x1b\[[0-9;]*m|[│╭╮╰╯─┃┏┓┗┛━]")


def _plain(output: str) -> str:
    """The error text without rich's colour codes, borders and line wraps (CI forces colour)."""
    return re.sub(r"\s+", " ", _RICH_DECORATION_RE.sub(" ", output))


def test_audit_text_coverage_refuses_a_file_path(tmp_path: Path) -> None:
    """Coverage is measured per converted document folder; a file argument was
    skipped without a word, which reads as a pass."""
    doc = tmp_path / "doc"
    md = _write(doc / "doc.md", "body\n")
    _write(doc / "doc.raw.md", "body\n")
    pdf = _write(tmp_path / "doc.pdf", "%PDF-1.4\n")

    result = runner.invoke(app, ["audit", str(md), "--text-coverage"])
    assert result.exit_code == 2
    assert "rather than" in _plain(result.output)

    result = runner.invoke(app, ["audit", str(md), "--text-coverage", "--source", str(pdf)])
    assert result.exit_code == 2
    assert "document folder" in _plain(result.output)


def test_audit_source_refuses_a_folder_of_documents(tmp_path: Path) -> None:
    """One source PDF compared with every document under a parent folder."""
    _write(tmp_path / "out" / "a" / "a.md", "body\n")
    _write(tmp_path / "out" / "b" / "b.md", "body\n")
    pdf = _write(tmp_path / "a.pdf", "%PDF-1.4\n")
    result = runner.invoke(
        app, ["audit", str(tmp_path / "out"), "--text-coverage", "--source", str(pdf)]
    )
    assert result.exit_code == 2
    assert "document folder" in _plain(result.output)


@pytest.mark.parametrize(
    "record",
    [
        pytest.param(b'{"input": "caf\xe9.pdf"}', id="not-utf8"),
        pytest.param(b'{"input": "doc.pdf", "n": ' + b"1" * 5000 + b"}", id="huge-integer"),
        pytest.param(b"[" * 100_000 + b"]" * 100_000, id="deep-nesting"),
    ],
)
def test_audit_text_coverage_reads_an_unreadable_record_as_no_record(
    tmp_path: Path, record: bytes
) -> None:
    """One unreadable run record must not stop the audit of every other document."""
    out = tmp_path / "out"
    for name in ("bad", "good"):
        _write(out / name / f"{name}.md", "perfectly fine prose\n")
        _write(out / name / f"{name}.raw.md", "perfectly fine prose\n")
    (out / "bad" / ".pagespeak-run.json").write_bytes(record)
    (tmp_path / "in").mkdir()

    result = runner.invoke(
        app, ["audit", str(out), "--text-coverage", "--in-dir", str(tmp_path / "in")]
    )

    assert result.exit_code == 0, result.output
    assert "no source PDF: bad, good" in result.output
