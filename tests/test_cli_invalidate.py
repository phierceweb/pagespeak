from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from pagespeak.cli import app
from pagespeak.services._rerun import RERUN_STAGES, RerunStage, files_to_invalidate

runner = CliRunner()

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_BORDER_RE = re.compile(r"[│╭╮╰╯─┃┏┓┗┛━]")


def _plain(output: str) -> str:
    """The error text without rich's colour codes, borders and line wraps (CI forces colour).
    A code is dropped, not spaced: rich colours `--source-stem` in three pieces."""
    return re.sub(r"\s+", " ", _BORDER_RE.sub(" ", _ANSI_RE.sub("", output)))


def _populate_with_run_record(out: Path, stem: str = "doc") -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}.raw.md").write_text("raw")
    (out / "sections").mkdir()
    (out / "sections" / "Intro.md").write_text("# Intro")
    (out / "INDEX.md").write_text("# INDEX")
    (out / ".pagespeak-run.json").write_text(
        json.dumps({"input": f"{stem}.html", "version": "0.1.0"})
    )


def test_invalidate_split_deletes_sections_and_index(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _populate_with_run_record(out)

    result = runner.invoke(app, ["invalidate", str(out), "split"])

    assert result.exit_code == 0, result.output
    assert not (out / "sections").exists()
    assert not (out / "INDEX.md").exists()
    assert (out / "doc.raw.md").exists(), "backend cache preserved"


def test_invalidate_unknown_stage_errors(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _populate_with_run_record(out)

    result = runner.invoke(app, ["invalidate", str(out), "bogus"])

    assert result.exit_code != 0
    assert "must be one of" in result.output or "must be one of" in str(result.exception)


def _rerun_folder(out: Path, stem: str = "doc", recorded: str | None = None) -> None:
    """An output folder whose run record names its checkpoint, as a re-run writes it."""
    out.mkdir(parents=True)
    for step in ("raw", "cleaned", "normalized", "repaired", "structured", "visioned"):
        (out / f"{stem}.{step}.md").write_text(step, encoding="utf-8")
    for folder in ("images", "sections", ".vision-cache"):
        (out / folder).mkdir()
        (out / folder / "keep.txt").write_text("x", encoding="utf-8")
    (out / ".pagespeak-hierarchy.json").write_text("{}", encoding="utf-8")
    record = {"input": recorded or f"{stem}.raw.md"}
    (out / ".pagespeak-run.json").write_text(json.dumps(record), encoding="utf-8")


@pytest.mark.parametrize("stage", RERUN_STAGES)
def test_invalidate_on_a_rerun_record_deletes_what_the_stage_owns(
    tmp_path: Path, stage: RerunStage
) -> None:
    out = tmp_path / "out"
    _rerun_folder(out)
    owned = [p for p in files_to_invalidate(out, stage, "doc") if p.exists()]

    result = runner.invoke(app, ["invalidate", str(out), stage])

    assert result.exit_code == 0, result.output
    assert owned and not any(p.exists() for p in owned)
    assert stage == "vision" or (out / ".vision-cache" / "keep.txt").exists()


def test_invalidate_prefers_the_checkpoint_to_a_recorded_source_elsewhere(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _rerun_folder(out, recorded="/library/Harbour Light (2nd ed).pdf")

    result = runner.invoke(app, ["invalidate", str(out), "cleanup"])

    assert result.exit_code == 0, result.output
    assert not (out / "doc.cleaned.md").exists() and (out / "doc.raw.md").exists()


def test_invalidate_without_a_run_record_takes_the_name_from_the_checkpoint(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _rerun_folder(out)
    (out / ".pagespeak-run.json").unlink()

    result = runner.invoke(app, ["invalidate", str(out), "cleanup"])

    assert result.exit_code == 0, result.output
    assert not (out / "doc.cleaned.md").exists() and (out / "doc.raw.md").exists()
    assert not (out / "sections").exists() and (out / "images" / "keep.txt").exists()


def test_invalidate_refuses_a_folder_with_two_raw_checkpoints(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _rerun_folder(out)
    (out / "other.raw.md").write_text("raw", encoding="utf-8")

    result = runner.invoke(app, ["invalidate", str(out), "cleanup"])

    assert result.exit_code != 0
    assert "other.raw.md" in _plain(result.output) and "--source-stem" in _plain(result.output)
    assert (out / "doc.cleaned.md").exists() and (out / "sections").exists()


def test_invalidate_with_no_raw_checkpoint_reads_a_checkpoint_name_in_the_record(
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    _rerun_folder(out)
    (out / "doc.raw.md").unlink()

    result = runner.invoke(app, ["invalidate", str(out), "cleanup"])

    assert result.exit_code == 0, result.output
    assert not (out / "doc.cleaned.md").exists()


def test_invalidate_with_no_raw_checkpoint_and_no_record_errors(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "doc.cleaned.md").write_text("cleaned", encoding="utf-8")

    result = runner.invoke(app, ["invalidate", str(out), "cleanup"])

    assert result.exit_code != 0 and "--source-stem" in _plain(result.output)
    assert (out / "doc.cleaned.md").exists()


@pytest.mark.parametrize(
    "record",
    [
        pytest.param(b'{"input": "caf\xe9.pdf"}', id="not-utf8"),
        pytest.param(b'{"input": "doc.pdf", "n": ' + b"1" * 5000 + b"}", id="huge-integer"),
    ],
)
def test_invalidate_with_a_record_that_cannot_be_read_names_source_stem(
    tmp_path: Path, record: bytes
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "doc.cleaned.md").write_text("cleaned", encoding="utf-8")
    (out / ".pagespeak-run.json").write_bytes(record)

    result = runner.invoke(app, ["invalidate", str(out), "cleanup"])

    assert result.exit_code == 2 and "--source-stem" in _plain(result.output)
    assert (out / "doc.cleaned.md").exists()


def test_invalidate_refuses_a_record_whose_input_is_empty(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "doc.cleaned.md").write_text("cleaned", encoding="utf-8")
    (out / ".pagespeak-run.json").write_text('{"input": ""}', encoding="utf-8")

    result = runner.invoke(app, ["invalidate", str(out), "cleanup"])

    assert result.exit_code == 2 and "--source-stem" in _plain(result.output)
    assert (out / "doc.cleaned.md").exists()


def test_invalidate_explicit_source_stem(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "mydoc.raw.md").write_text("raw")
    (out / "sections").mkdir()

    result = runner.invoke(app, ["invalidate", str(out), "split", "--source-stem", "mydoc"])

    assert result.exit_code == 0
    assert not (out / "sections").exists()
    assert (out / "mydoc.raw.md").exists()


def test_invalidate_empty_dir_silent_noop(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _populate_with_run_record(out)
    # Wipe everything but the run record.
    (out / "sections" / "Intro.md").unlink()
    (out / "sections").rmdir()
    (out / "INDEX.md").unlink()

    result = runner.invoke(app, ["invalidate", str(out), "split"])

    assert result.exit_code == 0
    assert "no caches to invalidate" in result.output


def test_invalidate_refuses_a_typed_stem_that_names_no_checkpoint(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _rerun_folder(out)
    for other in "cebad":
        (out / f"{other}.raw.md").write_text("raw", encoding="utf-8")
    before = sorted(out.rglob("*"))

    result = runner.invoke(app, ["invalidate", str(out), "ingest", "--source-stem", "dcc"])

    assert result.exit_code == 2, result.output
    message = _plain(result.output)
    assert "'a', 'b', 'c', 'd', 'doc', 'e'" in message and "'dcc'" in message
    assert sorted(out.rglob("*")) == before


def test_invalidate_refuses_an_empty_typed_stem(tmp_path: Path) -> None:
    out = tmp_path / "out"
    _rerun_folder(out)
    before = sorted(out.rglob("*"))

    result = runner.invoke(app, ["invalidate", str(out), "ingest", "--source-stem", ""])

    assert result.exit_code == 2 and "cannot name a document" in _plain(result.output)
    assert sorted(out.rglob("*")) == before


@pytest.mark.parametrize("recorded", ["other.pdf", "."])
def test_invalidate_refuses_a_recorded_name_that_matches_no_checkpoint(
    tmp_path: Path, recorded: str
) -> None:
    out = tmp_path / "out"
    _rerun_folder(out, recorded=recorded)
    (out / "doc.raw.md").unlink()
    before = sorted(out.rglob("*"))

    result = runner.invoke(app, ["invalidate", str(out), "ingest"])

    assert result.exit_code == 2, result.output
    assert sorted(out.rglob("*")) == before
