from __future__ import annotations

import shlex
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import pagespeak.orchestrators._ingest_table_repair as step
import pagespeak.services._table_repair as tr
from pagespeak import IngestResult, to_markdown

SILENT, READER, REUSE, RUNS = "silent", "reader warning", "reuse warning", "runs the repair"

# flag on, a PDF, read with Marker, raw.md reused → what the step does
SITUATIONS = [
    (False, False, False, False, SILENT),
    (False, False, False, True, SILENT),
    (False, False, True, False, SILENT),
    (False, False, True, True, SILENT),
    (False, True, False, False, SILENT),
    (False, True, False, True, SILENT),
    (False, True, True, False, SILENT),
    (False, True, True, True, SILENT),
    (True, False, False, False, SILENT),
    (True, False, False, True, SILENT),
    (True, False, True, False, SILENT),
    (True, False, True, True, SILENT),
    (True, True, False, False, READER),
    (True, True, False, True, READER),
    (True, True, True, False, RUNS),
    (True, True, True, True, REUSE),
]


def test_the_table_holds_every_situation_once() -> None:
    assert len({row[:4] for row in SITUATIONS}) == 16


@pytest.mark.parametrize(("flag", "pdf", "marker", "reused", "outcome"), SITUATIONS)
def test_each_situation_gets_its_warning_and_its_advice(
    monkeypatch, flag: bool, pdf: bool, marker: bool, reused: bool, outcome: str
) -> None:
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    repair = MagicMock(return_value=("REPAIRED", []))
    monkeypatch.setattr(tr, "repair_tables_in_markdown", repair)
    # The raw.md is deliberately not named after the source.
    ctx = SimpleNamespace(
        repair_tables=flag,
        suffix=".pdf" if pdf else ".docx",
        pdf_backend="marker" if marker else "docling",
        src=Path("in/source.pdf"),
        out=Path("my out"),
        raw_md_path=Path("my out") / "kept-name.raw.md",
    )
    md = "| a<br>b |\n| --- |\n"

    returned = step.maybe_repair_tables(ctx, md, reused=reused)

    said = [call.args[0] % call.args[1:] for call in log.warning.call_args_list]
    if outcome == RUNS:
        repair.assert_called_once_with(md, str(Path("in/source.pdf")))
        assert returned == "REPAIRED"
        assert said == []
        return
    assert not repair.called
    assert returned == md
    if outcome == SILENT:
        assert said == []
    elif outcome == READER:
        assert len(said) == 1
        assert "this PDF was read with docling" in said[0]
        assert "--pdf-backend marker" in said[0]
        assert "pagespeak repair-tables" not in said[0]
    else:
        assert len(said) == 1
        assert "kept-name.raw.md was reused" in said[0]
        assert "(it runs when the PDF is read)" in said[0]
        assert "`pagespeak repair-tables 'my out'`" in said[0]
        assert "--pdf-backend marker" not in said[0]


# ── the step called directly, and through `to_markdown` ─────────────────────


def _repair_ctx(**over: object):
    base = dict(repair_tables=True, pdf_backend="marker", suffix=".pdf", src=Path("x.pdf"))
    base.update(over)
    return SimpleNamespace(**base)


def _reused_ctx(out: str = "out", **over: object):
    return _repair_ctx(raw_md_path=Path(out) / "x.raw.md", out=Path(out), **over)


def test_maybe_repair_tables_warns_when_the_raw_md_is_reused(monkeypatch) -> None:
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    monkeypatch.setattr(tr, "repair_tables_in_markdown", MagicMock(side_effect=AssertionError))
    md = "| a<br>b |\n| --- |\n"
    assert step.maybe_repair_tables(_reused_ctx("my out"), md, reused=True) == md
    log.warning.assert_called_once()
    message, *args = log.warning.call_args.args
    assert "was reused" in message and "did not run" in message
    assert "`pagespeak repair-tables %s`" in message
    assert args == ["x.raw.md", "'my out'"]


@pytest.mark.parametrize("reader", ["docling", "tophat", "layout"])
def test_a_reused_raw_md_under_another_reader_gets_the_reader_warning(
    monkeypatch, reader: str
) -> None:
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    md = "no table here\n"
    assert step.maybe_repair_tables(_reused_ctx(pdf_backend=reader), md, reused=True) == md
    log.warning.assert_called_once()
    message, *args = log.warning.call_args.args
    assert "--pdf-backend marker" in message
    assert args == [reader]


@pytest.mark.parametrize("over", [{"repair_tables": False}, {"suffix": ".md"}, {"suffix": ".docx"}])
def test_a_reused_raw_md_is_silent_when_off_or_not_a_pdf(monkeypatch, over: dict) -> None:
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    assert step.maybe_repair_tables(_reused_ctx(**over), "x\n", reused=True) == "x\n"
    assert not log.warning.called


@pytest.mark.parametrize("reader", [{"pdf_backend": "marker"}, {}], ids=["marker", "default"])
def test_a_second_run_over_the_same_folder_says_the_repair_did_not_run(
    tmp_path: Path, monkeypatch, reader: dict
) -> None:
    f, out = tmp_path / "doc.pdf", tmp_path / "out"
    f.write_bytes(b"%PDF-1.4\n")
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    repair = MagicMock(return_value=("REPAIRED", []))
    monkeypatch.setattr(tr, "repair_tables_in_markdown", repair)

    def run(**kwargs: object) -> IngestResult:
        return to_markdown(f, output_dir=out, diagrams=False, cleanup="off", **reader, **kwargs)

    read = IngestResult(markdown="as read", source_format="pdf")
    with patch("pagespeak.backends._pdf_dispatch.convert", return_value=read):
        assert "as read" in run().markdown
    with patch("pagespeak.backends._pdf_dispatch.convert", side_effect=AssertionError("re-read")):
        assert "as read" in run(repair_tables=True).markdown
        expected = ("doc.raw.md", shlex.quote(str(out))) if reader else ("docling",)
        assert [call.args[1:] for call in log.warning.call_args_list] == [expected]
        assert "as read" in run().markdown
        assert (
            "as read"
            in to_markdown(out, output_dir=out, diagrams=False, repair_tables=True).markdown
        )
    assert len(log.warning.call_args_list) == 1
    assert not repair.called


def test_maybe_repair_tables_off_by_default() -> None:
    md = "| x |\n| --- |\n"
    assert step.maybe_repair_tables(_repair_ctx(repair_tables=False), md) == md


@pytest.mark.parametrize("reader", ["docling", "tophat", "layout"])
def test_maybe_repair_tables_warns_and_skips_under_another_reader(monkeypatch, reader: str) -> None:
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    monkeypatch.setattr(tr, "repair_tables_in_markdown", MagicMock(side_effect=AssertionError))
    md = "no table here\n"
    assert step.maybe_repair_tables(_repair_ctx(pdf_backend=reader), md) == md
    log.warning.assert_called_once()
    message, *args = log.warning.call_args.args
    assert "--pdf-backend marker" in message
    assert args == [reader]


def test_a_fresh_pdf_read_runs_the_repair_step(tmp_path: Path, monkeypatch) -> None:
    """Under the default reader the step warns; under Marker it repairs."""
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"%PDF-1.4\n")
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    monkeypatch.setattr(tr, "repair_tables_in_markdown", lambda _md, _pdf: ("REPAIRED", []))
    read = IngestResult(markdown="as read", source_format="pdf")
    with patch("pagespeak.backends._pdf_dispatch.convert", return_value=read):
        default = to_markdown(f, diagrams=False, cleanup="off", repair_tables=True)
    assert "as read" in default.markdown
    assert [call.args[1] for call in log.warning.call_args_list] == ["docling"]

    read = IngestResult(markdown="as read", source_format="pdf")
    with patch("pagespeak.backends._pdf_dispatch.convert", return_value=read):
        marker = to_markdown(
            f, diagrams=False, cleanup="off", repair_tables=True, pdf_backend="marker"
        )
    assert "REPAIRED" in marker.markdown
    assert len(log.warning.call_args_list) == 1


@pytest.mark.parametrize(
    "over",
    [
        {"repair_tables": False, "pdf_backend": "docling"},
        {"suffix": ".docx", "pdf_backend": "docling"},
        {"suffix": ".md", "pdf_backend": "marker"},
    ],
)
def test_maybe_repair_tables_is_silent_when_off_or_not_a_pdf(monkeypatch, over: dict) -> None:
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    monkeypatch.setattr(tr, "repair_tables_in_markdown", MagicMock(side_effect=AssertionError))
    md = "| x |\n| --- |\n"
    assert step.maybe_repair_tables(_repair_ctx(**over), md) == md
    assert not log.warning.called


def test_maybe_repair_tables_delegates_when_marker_pdf(monkeypatch) -> None:
    monkeypatch.setattr(tr, "repair_tables_in_markdown", lambda _md, _pdf: ("REPAIRED", []))
    assert step.maybe_repair_tables(_repair_ctx(), "anything") == "REPAIRED"


@pytest.mark.parametrize(
    ("statuses", "reported"),
    [
        (["repaired", "no-match", "repaired", "loses-words"], [(2, 4)]),
        (["no-page"], [(0, 1)]),
        ([], []),
    ],
)
def test_a_run_reports_how_many_of_the_collapsed_tables_it_repaired(
    monkeypatch, statuses: list[str], reported: list[tuple[int, int]]
) -> None:
    log = MagicMock()
    monkeypatch.setattr(step, "logger", log)
    records = [SimpleNamespace(status=status) for status in statuses]
    monkeypatch.setattr(tr, "repair_tables_in_markdown", lambda _md, _pdf: ("REPAIRED", records))

    assert step.maybe_repair_tables(_repair_ctx(), "anything") == "REPAIRED"

    assert [call.args[1:] for call in log.info.call_args_list] == reported
    assert not log.warning.called


def test_maybe_repair_tables_warns_and_skips_when_docling_missing(monkeypatch) -> None:
    def _raise(_md: str, _pdf: str) -> object:
        raise ImportError("No module named 'docling'")

    log = MagicMock()
    monkeypatch.setattr(tr, "repair_tables_in_markdown", _raise)
    monkeypatch.setattr(step, "logger", log)
    md = "| x |\n| --- |\n"
    assert step.maybe_repair_tables(_repair_ctx(), md) == md  # graceful: unchanged
    assert "`pip install pagespeak[pdf]`" in log.warning.call_args.args[0]
