from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest

import pagespeak
from pagespeak.cli import app
from pagespeak.services import _convictions as cv
from pagespeak.services._scalpel_log import LOG_FILENAME

from .fixtures.cli_runner import StrictRunner

runner = StrictRunner()

# "Note" is on lines 7 and 15; the first has "Detail" under it.
_LINES = [
    "# Doc", "", "## Setup", "", "body", "", "### Note", "", "one", "", "#### Detail", "", "two",
    "", "### Note", "", "three",
]  # fmt: skip
_MD = "\n".join(_LINES) + "\n"
_MOVED = {"promote": "## Note", "demote": "#### Note", "dehead": "Note"}
_OPS = ["promote", "demote", "dehead"]
_REBUILD = "--from vision --vision-cache-only"


@pytest.fixture
def out(tmp_path: Path) -> Path:
    folder = tmp_path / "out"
    folder.mkdir()
    (folder / "doc.raw.md").write_text("raw\n", encoding="utf-8")
    (folder / "doc.structured.md").write_text(_MD, encoding="utf-8")
    return folder


def _scalpel(*args: object) -> object:
    return runner.invoke(app, ["scalpel", *(str(a) for a in args)])


def _changed(folder: Path) -> dict[int, str]:
    """Line number → new text, for each line of the checkpoint that differs from `_MD`."""
    now = (folder / "doc.structured.md").read_text(encoding="utf-8").split("\n")[:-1]
    assert len(now) == len(_LINES)
    return {n: new for n, (old, new) in enumerate(zip(_LINES, now, strict=True), 1) if old != new}


def _entries(folder: Path) -> list[dict]:
    return [json.loads(line) for line in (folder / LOG_FILENAME).read_text().splitlines()]


@pytest.mark.parametrize("op", _OPS)
@pytest.mark.parametrize("line", [7, 15])
def test_line_picks_the_heading_on_that_line(out: Path, op: str, line: int) -> None:
    result = _scalpel(op, out, "Note", "--line", line)

    assert result.exit_code == 0, result.output
    assert _changed(out) == {line: _MOVED[op]}
    (entry,) = _entries(out)
    assert (entry["op"], entry["line"]) == (op, line)
    assert entry["pagespeak_version"] == pagespeak.__version__


@pytest.mark.parametrize("op", _OPS)
@pytest.mark.parametrize(("occurrence", "line"), [(1, 7), (2, 15)])
def test_occurrence_picks_among_the_headings_with_the_text(
    out: Path, op: str, occurrence: int, line: int
) -> None:
    result = _scalpel(op, out, "Note", "--occurrence", occurrence)

    assert result.exit_code == 0, result.output
    assert _changed(out) == {line: _MOVED[op]}


@pytest.mark.parametrize("op", _OPS)
def test_all_changes_each_heading_with_the_text(out: Path, op: str) -> None:
    result = _scalpel(op, out, "Note", "--all")

    assert result.exit_code == 0, result.output
    assert _changed(out) == {7: _MOVED[op], 15: _MOVED[op]}
    assert [entry["line"] for entry in _entries(out)] == [7, 15]


@pytest.mark.parametrize(("op", "moved"), [("promote", "## Detail"), ("demote", "###### Detail")])
def test_levels_moves_the_heading_that_many_levels(out: Path, op: str, moved: str) -> None:
    result = _scalpel(op, out, "Detail", "--levels", 2)

    assert result.exit_code == 0, result.output
    assert _changed(out) == {11: moved}


@pytest.mark.parametrize(("op", "under"), [("promote", "### Detail"), ("demote", "##### Detail")])
def test_subtree_moves_the_headings_under_it_too(out: Path, op: str, under: str) -> None:
    result = _scalpel(op, out, "Note", "--occurrence", 1, "--subtree")

    assert result.exit_code == 0, result.output
    assert _changed(out) == {7: _MOVED[op], 11: under}
    assert _entries(out)[0]["subtree"] is True
    assert "changed 2 heading(s)" in result.output


def test_all_with_subtree_lists_and_counts_each_heading_once(out: Path) -> None:
    """Line 7 is under line 3 and has its text: it moves with line 3 and is not picked again."""
    nested = "# Doc\n\n## Note\n\none\n\n### Note\n\ntwo\n\n## Note\n\n### Detail\n"
    (out / "doc.structured.md").write_text(nested, encoding="utf-8")

    result = _scalpel("demote", out, "Note", "--all", "--subtree")

    assert result.exit_code == 0, result.output
    assert [line for line in result.output.splitlines() if line.startswith("line ")] == [
        "line 3: ## Note → ### Note",
        "line 7: ### Note → #### Note",
        "line 11: ## Note → ### Note",
        "line 13: ### Detail → #### Detail",
    ]
    assert "changed 4 heading(s)" in result.output
    assert [entry["line"] for entry in _entries(out)] == [3, 11]
    assert (out / "doc.structured.md").read_text(encoding="utf-8") == (
        "# Doc\n\n### Note\n\none\n\n#### Note\n\ntwo\n\n### Note\n\n#### Detail\n"
    )


_PRINTS_THE_REBUILD = [("demote", "Setup"), ("replay",)]


def _ready(folder: Path, command: tuple[str, ...]) -> None:
    """For `replay`: a logged edit the checkpoint no longer holds, so the replay writes it."""
    if command == ("replay",):
        assert _scalpel("demote", folder, "Setup").exit_code == 0
        (folder / "doc.structured.md").write_text(_MD, encoding="utf-8")


@pytest.mark.parametrize("command", _PRINTS_THE_REBUILD)
def test_the_rebuild_command_names_the_folder_by_its_full_path(
    out: Path, monkeypatch: pytest.MonkeyPatch, command: tuple[str, ...]
) -> None:
    _ready(out, command)
    monkeypatch.chdir(out)

    result = _scalpel(command[0], ".", *command[1:])

    assert result.exit_code == 0, result.output
    hint = result.output.splitlines()[-1]
    assert hint == f"rebuild with: pagespeak convert {shlex.quote(str(Path.cwd()))} {_REBUILD}"
    assert Path.cwd().name == "out"


@pytest.mark.parametrize("command", _PRINTS_THE_REBUILD)
def test_the_rebuild_command_keeps_the_name_of_a_linked_folder(
    out: Path, tmp_path: Path, command: tuple[str, ...]
) -> None:
    _ready(out, command)
    link = tmp_path / "linked name"
    link.symlink_to(out, target_is_directory=True)

    result = _scalpel(command[0], link, *command[1:])

    assert result.exit_code == 0, result.output
    hint = result.output.splitlines()[-1]
    assert hint == f"rebuild with: pagespeak convert {shlex.quote(str(link))} {_REBUILD}"


def test_the_printed_rebuild_runs_where_the_claude_command_is_not_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The suite hides `claude` from PATH and fails a test that looks for it."""
    from PIL import Image

    monkeypatch.setenv("PAGESPEAK_VISION_BACKEND", "claude_code")
    (tmp_path / "images").mkdir()
    Image.new("RGB", (16, 16), color="white").save(tmp_path / "images" / "fig.png")
    src = tmp_path / "doc.html"
    src.write_text(
        '<h1>One</h1><p>alpha</p><img src="images/fig.png" alt="a figure"><h2>Two</h2><p>beta</p>',
        encoding="utf-8",
    )
    folder = tmp_path / "converted"
    first = runner.invoke(app, ["convert", str(src), "-o", str(folder), "--no-diagrams"])
    assert first.exit_code == 0, first.output
    assert "![a figure](images/fig.png)" in (folder / "doc.structured.md").read_text()

    edit = _scalpel("demote", folder, "Two")
    assert edit.exit_code == 0, edit.output
    printed = edit.output.splitlines()[-1].removeprefix("rebuild with: pagespeak ")
    rebuilt = runner.invoke(app, shlex.split(printed))

    assert rebuilt.exit_code == 0, rebuilt.output
    master = (folder / "doc.md").read_text()
    assert "### Two" in master and "![a figure](images/fig.png)" in master


@pytest.mark.parametrize(
    ("doc", "typed", "noted"), [("out", "out", False), ("out", ".", False), ("other", "out", True)]
)
def test_closing_a_record_names_it_and_says_when_it_is_for_another_document(
    out: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, doc: str, typed: str, noted: bool
) -> None:
    conversions = tmp_path / "conversions"
    section = conversions / "delivery" / doc / "sections" / "note.md"
    section.parent.mkdir(parents=True)
    section.write_text("# Note\n")
    monkeypatch.setenv("PAGESPEAK_CONVERSIONS_DIR", str(conversions))
    record = cv.new_record(
        query="where is the note?", expected=section, k=10, collection=None, hits=None,
        cause=None, note=None, version="9.9.9", taken_ids=set(),
    )  # fmt: skip
    cv.append(cv.log_path(), record)

    monkeypatch.chdir(out if typed == "." else tmp_path)

    result = _scalpel("demote", typed, "Setup", "--conviction", record["id"])

    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert f"resolved conviction {record['id']}: 'where is the note?' ({doc})" in lines
    note = "note: that record names the document 'other'; this folder is 'out'"
    assert [line for line in lines if line.startswith("note:")] == [note] * noted


@pytest.mark.parametrize("command", [("demote", "Setup"), ("replay",)])
def test_a_checkpoint_that_is_not_utf8_is_refused(out: Path, command: tuple[str, ...]) -> None:
    (out / LOG_FILENAME).write_text("", encoding="utf-8")
    (out / "doc.structured.md").write_bytes(b"# Doc\n\n## Setup \xff\n")

    result = _scalpel(command[0], out, *command[1:])

    assert result.exit_code == 1
    assert "doc.structured.md is not UTF-8 text" in result.output
    assert (out / LOG_FILENAME).read_text() == ""


@pytest.mark.parametrize(
    ("record", "said"),
    [
        (b"\xff\xfe", "has no <stem>.raw.md, and its .pagespeak-run.json could not be read"),
        (b"not json", "is not a converted document's folder"),
    ],
)
def test_a_run_record_that_names_no_document_is_refused(
    out: Path, record: bytes, said: str
) -> None:
    (out / "doc.raw.md").unlink()
    (out / ".pagespeak-run.json").write_bytes(record)

    result = _scalpel("demote", out, "Setup")

    assert result.exit_code == 1 and said in result.output
    assert _changed(out) == {}


@pytest.mark.parametrize("in_place", [0, 1])
def test_replay_that_writes_nothing_with_an_entry_unmatched_says_only_that(
    out: Path, in_place: int
) -> None:
    if in_place:
        assert _scalpel("demote", out, "Detail").exit_code == 0
    assert _scalpel("demote", out, "Setup").exit_code == 0
    checkpoint = out / "doc.structured.md"
    renamed = checkpoint.read_text(encoding="utf-8").replace("### Setup", "### Set up")
    checkpoint.write_text(renamed, encoding="utf-8")

    result = _scalpel("replay", out)

    assert result.exit_code == 1
    assert result.output.splitlines()[-2:] == [
        f"0 applied, {in_place} already in place, 1 no longer matching",
        "nothing written",
    ]
    assert checkpoint.read_text(encoding="utf-8") == renamed
