"""Tests for cli/_repair.py — the `pagespeak repair-tables` subcommand.

The Docling page-ingest + PDF page-locate I/O is patched so the test runs with
no real Docling / PDF.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from pagespeak.cli import app

runner = CliRunner()

_MEGA = "<br>".join(["Alpha Profile", "Brass", ".aaa", "Beta File", "Steel", ".bbb"] * 8)
_GRID = "| Profile | Material | Ext |\n| --- | --- | --- |\n" + (
    "| Alpha Profile | Brass | .aaa |\n| Beta File | Steel | .bbb |\n" * 8
)


def _make_outdir(tmp_path: Path) -> Path:
    out = tmp_path / "mydoc"
    out.mkdir()
    (out / "mydoc.raw.md").write_text(
        f"# Doc\n\n| {_MEGA} |  |  |\n| --- | --- | --- |\n|  |  |  |\n\ntail\n",
        encoding="utf-8",
    )
    return out


def test_repair_tables_splices_and_patches(tmp_path: Path) -> None:
    out = _make_outdir(tmp_path)
    src = tmp_path / "mydoc.pdf"
    src.write_bytes(b"%PDF-1.4\n")
    with (
        patch("pagespeak.services._table_repair.locate_pages_in_pdf", return_value=[4]),
        patch("pagespeak.services._table_repair.docling_page_md", return_value=_GRID),
    ):
        result = runner.invoke(app, ["repair-tables", str(out), "--source", str(src)])
    assert result.exit_code == 0, result.output
    assert "repaired 1/1" in result.output
    patched = (out / "mydoc.raw.md").read_text()
    assert "Profile<br>Brass" not in patched  # blob gone
    assert "| Alpha Profile | Brass | .aaa |" in patched  # grid in


def test_repair_tables_splices_a_split_table(tmp_path: Path) -> None:
    """The standalone command repairs SPLIT multi-line-cell tables too, not just
    `<br>` collapses — regression for the gap where `cli/_repair.py` only wired
    the collapsed path while the inline `convert --repair-tables` did both."""
    out = tmp_path / "splitdoc"
    out.mkdir()
    (out / "splitdoc.raw.md").write_text(
        "# Doc\n\n| Key | Value |\n| --- | --- |\n"
        "| Alpha | first part of |\n|  | a wrapped value |\n| Beta | short |\n\ntail\n",
        encoding="utf-8",
    )
    src = tmp_path / "splitdoc.pdf"
    src.write_bytes(b"%PDF-1.4\n")
    merged = (
        "| Key | Value |\n| --- | --- |\n"
        "| Alpha | first part of a wrapped value |\n| Beta | short |\n"
    )
    # repair_tables_in_markdown wires the module-level I/O — patch it there.
    with (
        patch("pagespeak.services._table_repair.locate_pages_in_pdf", return_value=[2]),
        patch(
            "pagespeak.services._table_repair.docling_page_md", return_value=f"page\n\n{merged}\n"
        ),
    ):
        result = runner.invoke(app, ["repair-tables", str(out), "--source", str(src)])
    assert result.exit_code == 0, result.output
    patched = (out / "splitdoc.raw.md").read_text()
    assert "| Alpha | first part of a wrapped value |" in patched  # split cell merged
    assert "|  | a wrapped value |" not in patched  # continuation row gone


def test_repair_tables_dry_run_does_not_write(tmp_path: Path) -> None:
    out = _make_outdir(tmp_path)
    src = tmp_path / "mydoc.pdf"
    src.write_bytes(b"%PDF-1.4\n")
    original = (out / "mydoc.raw.md").read_text()
    with (
        patch("pagespeak.services._table_repair.locate_pages_in_pdf", return_value=[4]),
        patch("pagespeak.services._table_repair.docling_page_md", return_value=_GRID),
    ):
        result = runner.invoke(app, ["repair-tables", str(out), "--source", str(src), "--dry-run"])
    assert result.exit_code == 0
    assert "dry-run" in result.output
    assert (out / "mydoc.raw.md").read_text() == original  # untouched


def test_repair_tables_no_collapse_is_noop(tmp_path: Path) -> None:
    out = tmp_path / "clean"
    out.mkdir()
    (out / "clean.raw.md").write_text("# Doc\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n")
    result = runner.invoke(app, ["repair-tables", str(out)])
    assert result.exit_code == 0
    assert "no repairable tables" in result.output


def test_repair_tables_missing_source_errors(tmp_path: Path) -> None:
    out = _make_outdir(tmp_path)  # has a collapse but no findable source PDF
    result = runner.invoke(app, ["repair-tables", str(out)])
    assert result.exit_code == 1
    assert "no source PDF" in result.output


def test_repair_tables_refuses_a_pdf_the_record_does_not_confirm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = _make_outdir(tmp_path)
    record = {"source_identity": {"file": "mydoc.html", "sha256": "0" * 64}}
    (out / ".pagespeak-run.json").write_text(json.dumps(record), encoding="utf-8")
    staged = tmp_path / "conversions" / "in"
    staged.mkdir(parents=True)
    (staged / "mydoc.pdf").write_bytes(b"%PDF-1.4\n")
    monkeypatch.chdir(tmp_path)
    before = (out / "mydoc.raw.md").read_bytes()

    with patch("pagespeak.services._table_repair.locate_pages_in_pdf", return_value=[]):
        result = runner.invoke(app, ["repair-tables", str(out)])

    assert result.exit_code == 1
    assert "not a PDF" in result.output and "Traceback" not in result.output
    assert (out / "mydoc.raw.md").read_bytes() == before


def test_repair_tables_no_raw_checkpoint_errors(tmp_path: Path) -> None:
    out = tmp_path / "empty"
    out.mkdir()
    result = runner.invoke(app, ["repair-tables", str(out)])
    assert result.exit_code == 1
    assert "no <stem>.raw.md" in result.output


@pytest.mark.parametrize(
    "record",
    [
        pytest.param(b'{"input": "caf\xe9.pdf"}', id="not-utf8"),
        pytest.param(b'{"input": "doc.pdf", "n": ' + b"1" * 5000 + b"}", id="huge-integer"),
        pytest.param(b"[" * 100_000 + b"]" * 100_000, id="deep-nesting"),
    ],
)
def test_repair_tables_reads_an_unreadable_record_as_no_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, record: bytes
) -> None:
    out = _make_outdir(tmp_path)
    (out / ".pagespeak-run.json").write_bytes(record)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["repair-tables", str(out)])

    assert isinstance(result.exception, SystemExit), result.exception
    assert result.exit_code == 1
    assert "no source PDF for 'mydoc'" in result.output
