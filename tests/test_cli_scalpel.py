from __future__ import annotations

import json
from pathlib import Path

import pytest

import pagespeak.services._convictions as cv
from pagespeak.cli import app
from pagespeak.services._scalpel_log import LOG_FILENAME

from .fixtures.cli_runner import StrictRunner

runner = StrictRunner()

_MD = "# Doc\n\n## Setup\n\nbody\n\n## Note\n\none\n\n### Detail\n\ntwo\n\n## Note\n\nthree\n"
_REBUILD = "--from vision --vision-cache-only"


@pytest.fixture
def out(tmp_path: Path) -> Path:
    folder = tmp_path / "my out"
    folder.mkdir()
    (folder / "doc.raw.md").write_text("raw\n", encoding="utf-8")
    (folder / "doc.structured.md").write_text(_MD, encoding="utf-8")
    (folder / "doc.md").write_text("master\n", encoding="utf-8")
    return folder


def _snapshot(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def _entries(folder: Path) -> list[dict]:
    return [json.loads(line) for line in (folder / LOG_FILENAME).read_text().splitlines()]


def _scalpel(*args: object) -> object:
    return runner.invoke(app, ["scalpel", *(str(a) for a in args)])


def test_demote_rewrites_the_one_heading_logs_it_and_prints_the_rebuild(out: Path) -> None:
    before = _snapshot(out)

    result = _scalpel("demote", out, "Setup")

    assert result.exit_code == 0, result.output
    after = _snapshot(out)
    assert after["doc.structured.md"] == _MD.replace("## Setup", "### Setup").encode()
    assert {name for name in after if after[name] != before.get(name)} == {
        "doc.structured.md",
        LOG_FILENAME,
    }
    (entry,) = _entries(out)
    assert (entry["op"], entry["text"], entry["line"]) == ("demote", "Setup", 3)
    assert (entry["old_level"], entry["new_level"]) == (2, 3)
    assert "line 3: ## Setup → ### Setup" in result.output
    assert f"pagespeak convert '{out}' {_REBUILD}" in result.output


def test_promote_takes_levels_and_subtree(out: Path) -> None:
    result = _scalpel("promote", out, "Note", "--occurrence", 1, "--subtree")

    assert result.exit_code == 0, result.output
    text = (out / "doc.structured.md").read_text()
    assert text == _MD.replace("## Note\n\none", "# Note\n\none").replace("### Detail", "## Detail")
    assert "line 11: ### Detail → ## Detail" in result.output
    assert _entries(out)[0]["subtree"] is True

    result = _scalpel("demote", out, "Setup", "--levels", 3)
    assert result.exit_code == 0, result.output
    assert "##### Setup\n" in (out / "doc.structured.md").read_text()


@pytest.mark.parametrize("op", ["promote", "demote", "dehead"])
def test_dry_run_prints_the_change_and_writes_nothing(out: Path, op: str) -> None:
    before = _snapshot(out)

    result = _scalpel(op, out, "Note", "--all", "--dry-run")

    assert result.exit_code == 0, result.output
    assert _snapshot(out) == before
    assert result.output.count("line 7: ## Note →") == 1
    assert result.output.count("line 15: ## Note →") == 1
    assert "dry run: nothing written" in result.output
    assert "rebuild with" not in result.output


def test_repeated_text_is_refused_with_each_candidate_and_its_line(out: Path) -> None:
    before = _snapshot(out)

    result = _scalpel("demote", out, "Note")

    assert result.exit_code == 1
    assert "2 heading lines have this text" in result.output
    assert "1. line 7: ## Note" in result.output
    assert "2. line 15: ## Note" in result.output
    assert _snapshot(out) == before


def test_all_changes_every_one_and_logs_an_entry_for_each(out: Path) -> None:
    result = _scalpel("dehead", out, "Note", "--all")

    assert result.exit_code == 0, result.output
    assert (out / "doc.structured.md").read_text() == _MD.replace("## Note", "Note")
    assert [(e["op"], e["new_level"]) for e in _entries(out)] == [("dehead", 0)] * 2
    assert "changed 2 heading(s)" in result.output


@pytest.mark.parametrize("option", [("--levels", "2"), ("--subtree",)])
def test_dehead_refuses_levels_and_subtree(out: Path, option: tuple[str, ...]) -> None:
    before = _snapshot(out)

    result = _scalpel("dehead", out, "Setup", *option)

    assert result.exit_code == 1
    assert f"dehead takes no {option[0]}" in result.output
    assert _snapshot(out) == before
    assert option[0] not in _scalpel("dehead", "--help").output


@pytest.mark.parametrize("text", ["- note", "--all"])
def test_a_text_that_starts_with_a_dash_goes_after_the_option_end(out: Path, text: str) -> None:
    (out / "doc.structured.md").write_text(f"# Guide\n\n## {text}\n\nbody\n")
    before = _snapshot(out)

    assert _scalpel("dehead", out, text).exit_code != 0
    assert _snapshot(out) == before

    assert _scalpel("dehead", out, "--", text).exit_code == 0
    assert (out / "doc.structured.md").read_text() == f"# Guide\n\n{text}\n\nbody\n"


def test_a_move_past_level_six_is_refused_and_names_dehead(out: Path) -> None:
    result = _scalpel("demote", out, "Detail", "--levels", 4)

    assert result.exit_code == 1
    assert "would pass level 6" in result.output
    assert "pagespeak scalpel dehead" in result.output
    assert not (out / LOG_FILENAME).exists()


def test_crlf_line_endings_survive_the_edit(out: Path) -> None:
    (out / "doc.structured.md").write_bytes(_MD.replace("\n", "\r\n").encode())

    result = _scalpel("dehead", out, "Setup")

    assert result.exit_code == 0, result.output
    assert (out / "doc.structured.md").read_bytes() == (
        _MD.replace("## Setup", "Setup").replace("\n", "\r\n").encode()
    )


def test_the_document_is_named_by_the_run_record_when_no_raw_md_is_there(out: Path) -> None:
    (out / "doc.raw.md").unlink()
    (out / ".pagespeak-run.json").write_text(json.dumps({"input": "/src/doc.pdf"}))

    result = _scalpel("demote", out, "Setup")

    assert result.exit_code == 0, result.output
    assert "### Setup\n" in (out / "doc.structured.md").read_text()


def test_a_folder_with_no_structure_checkpoint_is_refused(out: Path) -> None:
    (out / "doc.structured.md").unlink()

    result = _scalpel("demote", out, "Setup")

    assert result.exit_code == 1
    assert "has no doc.structured.md, the file scalpel edits" in result.output


def test_a_folder_holding_two_documents_is_refused(out: Path) -> None:
    (out / "other.raw.md").write_text("raw\n")

    result = _scalpel("demote", out, "Setup")

    assert result.exit_code == 1
    assert "more than one <stem>.raw.md (doc.raw.md, other.raw.md)" in result.output


def test_a_folder_that_names_no_document_is_refused(tmp_path: Path) -> None:
    result = _scalpel("replay", tmp_path)

    assert result.exit_code == 1
    assert "is not a converted document's folder" in result.output


# --- --conviction ---


@pytest.fixture
def conviction(tmp_path: Path, monkeypatch) -> str:
    conversions = tmp_path / "conversions"
    section = conversions / "delivery" / "doc" / "sections" / "note.md"
    section.parent.mkdir(parents=True)
    section.write_text("# Note\n")
    monkeypatch.setenv("PAGESPEAK_CONVERSIONS_DIR", str(conversions))
    record = cv.new_record(
        query="where is the note?",
        expected=section,
        k=10,
        collection=None,
        hits=None,
        cause=None,
        note=None,
        version="9.9.9",
        taken_ids=set(),
    )
    cv.append(cv.log_path(), record)
    return str(record["id"])


@pytest.mark.parametrize("op", ["promote", "demote", "dehead"])
def test_conviction_is_closed_by_the_edit_and_named_in_the_log(
    out: Path, conviction: str, op: str
) -> None:
    result = _scalpel(op, out, "Detail", "--conviction", conviction)

    assert result.exit_code == 0, result.output
    assert f"resolved conviction {conviction}" in result.output
    assert _entries(out)[0]["conviction"] == conviction
    (record,) = cv.fold(cv.read_lines(cv.log_path()))
    assert (record["status"], record["resolved_by"]) == (cv.RESOLVED, f"scalpel {op}")


def test_a_dry_run_leaves_the_conviction_open(out: Path, conviction: str) -> None:
    result = _scalpel("demote", out, "Setup", "--conviction", conviction, "--dry-run")

    assert result.exit_code == 0, result.output
    assert cv.fold(cv.read_lines(cv.log_path()))[0]["status"] == cv.OPEN


@pytest.mark.parametrize("already_resolved", [False, True])
def test_a_conviction_that_cannot_be_closed_stops_the_edit(
    out: Path, conviction: str, already_resolved: bool
) -> None:
    named = conviction if already_resolved else "00000000"
    if already_resolved:
        cv.resolve(cv.log_path(), conviction, by="hand", version="9.9.9")
    before = _snapshot(out)

    result = _scalpel("demote", out, "Setup", "--conviction", named)

    assert result.exit_code == 1
    assert named in result.output
    assert _snapshot(out) == before


def test_an_edit_that_is_refused_leaves_the_conviction_open(out: Path, conviction: str) -> None:
    result = _scalpel("demote", out, "No such heading", "--conviction", conviction)

    assert result.exit_code == 1
    assert cv.fold(cv.read_lines(cv.log_path()))[0]["status"] == cv.OPEN


# --- replay ---


def test_replay_makes_the_edits_again_on_a_regenerated_file(out: Path) -> None:
    assert _scalpel("demote", out, "Setup").exit_code == 0
    assert _scalpel("dehead", out, "Note", "--all").exit_code == 0
    edited = (out / "doc.structured.md").read_bytes()
    log = (out / LOG_FILENAME).read_bytes()
    (out / "doc.structured.md").write_text(_MD, encoding="utf-8")

    result = _scalpel("replay", out)

    assert result.exit_code == 0, result.output
    assert (out / "doc.structured.md").read_bytes() == edited
    assert (out / LOG_FILENAME).read_bytes() == log
    assert "1. applied: demote 'Setup' (occurrence 1): level 2 → level 3" in result.output
    assert "2. applied: dehead 'Note' (occurrence 1): level 2 → plain line" in result.output
    assert "3 applied, 0 already in place, 0 no longer matching" in result.output
    assert f"wrote {out / 'doc.structured.md'}" in result.output
    assert f"pagespeak convert '{out}' {_REBUILD}" in result.output


def test_replay_over_the_edited_file_reports_already_in_place_and_writes_nothing(
    out: Path,
) -> None:
    assert _scalpel("demote", out, "Setup").exit_code == 0
    assert _scalpel("dehead", out, "Note", "--occurrence", 2).exit_code == 0
    before = _snapshot(out)
    stamp = (out / "doc.structured.md").stat().st_mtime_ns

    result = _scalpel("replay", out)

    assert result.exit_code == 0, result.output
    assert "0 applied, 2 already in place, 0 no longer matching" in result.output
    assert "nothing written" in result.output
    assert "wrote" not in result.output and "rebuild with" not in result.output
    assert _snapshot(out) == before
    assert (out / "doc.structured.md").stat().st_mtime_ns == stamp


def test_replay_applies_what_it_can_and_exits_1_on_an_entry_that_no_longer_matches(
    out: Path,
) -> None:
    assert _scalpel("demote", out, "Setup").exit_code == 0
    assert _scalpel("promote", out, "Detail").exit_code == 0
    (out / "doc.structured.md").write_text(_MD.replace("### Detail", "### Details"))

    result = _scalpel("replay", out)

    assert result.exit_code == 1
    assert "1. applied: demote 'Setup'" in result.output
    assert "2. no longer matching: promote 'Detail'" in result.output
    assert "1 applied, 0 already in place, 1 no longer matching" in result.output
    assert "### Setup\n" in (out / "doc.structured.md").read_text()


def test_replay_with_no_log_says_so(out: Path) -> None:
    before = _snapshot(out)

    result = _scalpel("replay", out)

    assert result.exit_code == 0, result.output
    assert "nothing to replay" in result.output
    assert _snapshot(out) == before


def test_replay_refuses_a_log_line_it_cannot_read(out: Path) -> None:
    (out / LOG_FILENAME).write_text('{"op": "demote"}\n')
    before = _snapshot(out)

    result = _scalpel("replay", out)

    assert result.exit_code == 1
    assert f"{LOG_FILENAME}:1 is not a scalpel entry" in result.output
    assert _snapshot(out) == before


# --- the loop, through the real pipeline ---


def _sections(folder: Path) -> str:
    return "\n".join(p.read_text() for p in sorted((folder / "sections").rglob("*.md")))


def test_edit_rebuild_rerun_replay_through_the_real_pipeline(tmp_path: Path) -> None:
    src = tmp_path / "doc.html"
    src.write_text(
        "<h1>One</h1><p>alpha content long enough to survive the section body filter</p>"
        "<h2>Two</h2><p>beta content long enough to survive the section body filter</p>",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    first = runner.invoke(
        app, ["convert", str(src), "-o", str(out), "--split-sections", "--no-diagrams"]
    )
    assert first.exit_code == 0, first.output
    assert "## Two" in (out / "doc.md").read_text()
    assert "## Two" in _sections(out)
    rebuild = ["convert", str(out), "--from", "vision", "--vision-cache-only"]

    assert _scalpel("promote", out, "Two").exit_code == 0
    log = (out / LOG_FILENAME).read_bytes()
    rebuilt = runner.invoke(app, rebuild)
    assert rebuilt.exit_code == 0, rebuilt.output
    master = (out / "doc.md").read_text()
    assert "\n# Two" in master and "## Two" not in master
    assert "\n# Two" in _sections(out) and "## Two" not in _sections(out)
    assert (out / LOG_FILENAME).read_bytes() == log, "folder mode touched the scalpel log"

    # Anything upstream re-running writes the structure checkpoint afresh: the edit is gone.
    rerun = runner.invoke(app, ["convert", str(out), "--rerun-from", "normalize"])
    assert rerun.exit_code == 0, rerun.output
    assert "## Two" in (out / "doc.structured.md").read_text()
    assert (out / LOG_FILENAME).read_bytes() == log, "--rerun-from touched the scalpel log"

    replayed = _scalpel("replay", out)
    assert replayed.exit_code == 0, replayed.output
    assert "1 applied" in replayed.output
    assert runner.invoke(app, rebuild).exit_code == 0
    assert "## Two" not in (out / "doc.md").read_text()

    # So does a plain re-run of the folder: it starts before the structure stage.
    plain = runner.invoke(app, ["convert", str(out), "--no-diagrams"])
    assert plain.exit_code == 0, plain.output
    assert "## Two" in (out / "doc.structured.md").read_text()
    assert (out / LOG_FILENAME).read_bytes() == log
