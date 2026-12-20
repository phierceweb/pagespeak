"""`convert`'s PDF reader: the default, the flag, and what a folder's run record keeps."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from pagespeak import IngestResult, to_markdown
from pagespeak.cli import app
from pagespeak.services._hierarchy_trust import MARKER_NAME, hierarchy_is_trusted

runner = CliRunner()


def _capture(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    from pagespeak.cli import _convert

    captured: dict[str, object] = {}

    def fake_to_markdown(path: object, **kwargs: object) -> IngestResult:
        captured.update(kwargs)
        return IngestResult(markdown="", images=[], diagrams=[], source_format="pdf")

    monkeypatch.setattr(_convert, "to_markdown", fake_to_markdown)
    return captured


def _pdf(tmp_path: Path) -> Path:
    src = tmp_path / "doc.pdf"
    src.write_bytes(b"%PDF-1.4\n")
    return src


def _read_before(tmp_path: Path, record: dict[str, object]) -> tuple[Path, Path]:
    """A PDF and its output folder: a fresh raw.md and `record` as the run record."""
    src = _pdf(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    raw = out / "doc.raw.md"
    raw.write_text("# from the earlier run\n\nbody\n", encoding="utf-8")
    os.utime(raw, (raw.stat().st_atime, src.stat().st_mtime + 10))
    (out / ".pagespeak-run.json").write_text(json.dumps(record), encoding="utf-8")
    return src, out


def test_bare_convert_reads_a_pdf_with_docling_and_heading_levels(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured = _capture(monkeypatch)
    result = runner.invoke(
        app, ["convert", str(_pdf(tmp_path)), "-o", str(tmp_path / "o"), "--no-diagrams"]
    )
    assert result.exit_code == 0, result.output
    assert (captured["pdf_backend"], captured["heading_hierarchy"]) == ("docling", True)


@pytest.mark.parametrize("backend", ["marker", "tophat", "layout"])
def test_another_reader_is_not_refused_for_the_heading_levels_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, backend: str
) -> None:
    captured = _capture(monkeypatch)
    result = runner.invoke(
        app,
        ["convert", str(_pdf(tmp_path)), "-o", str(tmp_path / "o"), "--pdf-backend", backend],
    )
    assert result.exit_code == 0, result.output
    assert captured["pdf_backend"] == backend


def test_heading_levels_can_be_turned_off(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    captured = _capture(monkeypatch)
    result = runner.invoke(
        app, ["convert", str(_pdf(tmp_path)), "-o", str(tmp_path / "o"), "--no-heading-hierarchy"]
    )
    assert result.exit_code == 0, result.output
    assert (captured["pdf_backend"], captured["heading_hierarchy"]) == ("docling", False)


@pytest.mark.parametrize(
    "recorded",
    [
        {"pdf_backend": "marker", "heading_hierarchy": False},
        {"pdf_backend": "marker"},
        {"pdf_backend": "tophat"},
    ],
)
def test_a_folder_keeps_the_reader_its_record_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_run_record, recorded: dict[str, object]
) -> None:
    captured = _capture(monkeypatch)
    out = tmp_path / "out"
    out.mkdir()
    (out / "doc.raw.md").write_text("# Doc\n", encoding="utf-8")
    make_run_record(out, recorded)
    result = runner.invoke(app, ["convert", str(out), "--from", "cleanup"])
    assert result.exit_code == 0, result.output
    assert captured["pdf_backend"] == recorded["pdf_backend"]
    assert f"pdf_backend={recorded['pdf_backend']!r}" in result.output
    if "heading_hierarchy" in recorded:
        assert captured["heading_hierarchy"] is recorded["heading_hierarchy"]


def test_no_inherit_reads_a_marker_folder_with_the_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_run_record
) -> None:
    captured = _capture(monkeypatch)
    out = tmp_path / "out"
    out.mkdir()
    (out / "doc.raw.md").write_text("# Doc\n", encoding="utf-8")
    make_run_record(out, {"pdf_backend": "marker", "heading_hierarchy": False})
    result = runner.invoke(app, ["convert", str(out), "--no-inherit"])
    assert result.exit_code == 0, result.output
    assert (captured["pdf_backend"], captured["heading_hierarchy"]) == ("docling", True)


@pytest.mark.parametrize(
    "ingest_flags",
    [
        {"pdf_backend": "marker", "heading_hierarchy": False},
        {"pdf_backend": "marker", "heading_hierarchy": True},
        {"pdf_backend": "marker"},
    ],
)
def test_a_marker_folder_rerun_from_its_source_reuses_the_read(
    tmp_path: Path, ingest_flags: dict[str, object]
) -> None:
    """Nothing typed: the record's reader is inherited, so raw.md is neither re-read nor refused."""
    src, out = _read_before(
        tmp_path, {"input": "doc.pdf", "resolved_flags": ingest_flags, "ingest_flags": ingest_flags}
    )
    with patch(
        "pagespeak.backends._pdf_dispatch.convert",
        side_effect=AssertionError("the reader must not run"),
    ):
        result = runner.invoke(
            app, ["convert", str(src), "-o", str(out), "--no-diagrams", "--stop-after", "cleanup"]
        )
    assert result.exit_code == 0, result.output
    assert "pdf_backend='marker'" in result.output
    assert (out / "doc.raw.md").read_text(encoding="utf-8").startswith("# from the earlier run")
    record = json.loads((out / ".pagespeak-run.json").read_text(encoding="utf-8"))
    assert record["resolved_flags"]["pdf_backend"] == "marker"


def test_a_marker_folder_is_refused_when_the_record_is_not_inherited(tmp_path: Path) -> None:
    flags = {"pdf_backend": "marker", "heading_hierarchy": False}
    src, out = _read_before(
        tmp_path, {"input": "doc.pdf", "resolved_flags": flags, "ingest_flags": flags}
    )
    with patch(
        "pagespeak.backends._pdf_dispatch.convert",
        side_effect=AssertionError("the reader must not run"),
    ):
        result = runner.invoke(
            app, ["convert", str(src), "-o", str(out), "--no-diagrams", "--no-inherit"]
        )
    assert result.exit_code == 1, result.output
    assert "pdf_backend: 'marker' → 'docling'" in result.output
    assert (out / "doc.raw.md").read_text(encoding="utf-8").startswith("# from the earlier run")


@pytest.mark.parametrize("backend", ["marker", "tophat", "layout"])
def test_heading_levels_reach_docling_only(tmp_path: Path, backend: str) -> None:
    """With the levels default on, a bookmarked PDF read another way is still a guessed tree."""
    src, out = _pdf(tmp_path), tmp_path / "out"
    read = IngestResult(markdown="# A\n\nbody\n", images=[], source_format="pdf")
    with (
        patch("pagespeak.backends._pdf_dispatch.convert", return_value=read) as reader,
        patch("pagespeak.services._hierarchy_trust.pdf_outline_depth", return_value=4),
    ):
        to_markdown(src, output_dir=out, diagrams=False, pdf_backend=backend)  # type: ignore[arg-type]
        assert reader.call_args.kwargs["heading_hierarchy"] is True
        assert not hierarchy_is_trusted(src, out, pdf_backend=backend, heading_hierarchy=True)
    marker = out / MARKER_NAME
    assert not marker.exists() or json.loads(marker.read_text()).get("source") != "outline"


def test_default_read_of_a_bookmarked_pdf_trusts_its_outline(tmp_path: Path) -> None:
    src, out = _pdf(tmp_path), tmp_path / "out"
    read = IngestResult(markdown="# A\n\nbody\n", images=[], source_format="pdf")
    with (
        patch("pagespeak.backends._pdf_dispatch.convert", return_value=read) as reader,
        patch("pagespeak.services._hierarchy_trust.pdf_outline_depth", return_value=4),
    ):
        to_markdown(src, output_dir=out, diagrams=False)
    assert reader.call_args.args[0] == "docling"
    assert reader.call_args.kwargs["heading_hierarchy"] is True
    assert json.loads((out / MARKER_NAME).read_text())["source"] == "outline"
