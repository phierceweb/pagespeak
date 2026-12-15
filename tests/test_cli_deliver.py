"""Tests for cli/_deliver.py: what `pagespeak deliver` prints when it refuses."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import Result
from typer.testing import CliRunner

from pagespeak.cli import app

_MASTER = "# Exam\n\n## Question 001\n\nq1\n"
# Verify writes these beside the master.
_VERDICT_FILES = frozenset({".pagespeak-verdict.md", ".pagespeak-verdict.json"})


@pytest.fixture(autouse=True)
def _outside_the_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify's source-PDF fallback is `conversions/in` under the working folder."""
    monkeypatch.chdir(tmp_path)


def _make_doc(doc_dir: Path) -> None:
    (doc_dir / "images").mkdir(parents=True)
    (doc_dir / "sections").mkdir()
    (doc_dir / "Exam 1.md").write_text(_MASTER, encoding="utf-8")
    (doc_dir / "Exam 1.raw.md").write_text("raw\n", encoding="utf-8")
    (doc_dir / "images" / "fig.png").write_bytes(b"\x89PNG\r\n")
    (doc_dir / "sections" / "Question 001.md").write_text(
        "## Question 001\n\nq1\n", encoding="utf-8"
    )


def _tree(root: Path) -> dict[str, bytes | str]:
    """Every entry under `root`: a file's bytes, a link's target, `dir` for a folder."""
    listing: dict[str, bytes | str] = {}
    for path in sorted(root.rglob("*")):
        if path.name in _VERDICT_FILES:
            continue
        rel = str(path.relative_to(root))
        if path.is_symlink():
            listing[rel] = f"-> {path.readlink()}"
        elif path.is_dir():
            listing[rel] = "dir"
        else:
            listing[rel] = path.read_bytes()
    return listing


def _deliver(*args: str) -> Result:
    """Run the command; a refusal that escapes as an exception fails the test."""
    return CliRunner().invoke(app, ["deliver", *args], catch_exceptions=False)


def _lines(result: Result) -> list[str]:
    return [line for line in result.output.splitlines() if line.strip()]


def test_deliver_cmd_refuses_the_source_under_another_letter_case(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    other_spelling = tmp_path / "OUT" / "exam 1"
    if not other_spelling.exists():
        pytest.skip("this disk tells letter case apart, so a folder has one spelling")
    before = _tree(tmp_path)

    result = _deliver(str(src), "-o", str(other_spelling))

    assert result.exit_code == 1
    assert len(_lines(result)) == 1 and "outside the source tree" in result.output
    assert _tree(tmp_path) == before


def test_deliver_cmd_refuses_a_destination_inside_the_source(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    before = _tree(tmp_path)

    result = _deliver(str(src), "-o", str(src / "delivery"))

    assert result.exit_code == 1
    assert len(_lines(result)) == 1 and "outside the source tree" in result.output
    assert _tree(tmp_path) == before


def test_deliver_cmd_refuses_a_destination_that_holds_the_source(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    before = _tree(tmp_path)

    result = _deliver(str(src), "-o", str(tmp_path / "out"))

    assert result.exit_code == 1
    assert len(_lines(result)) == 1 and "outside the source tree" in result.output
    assert _tree(tmp_path) == before


def test_deliver_cmd_refuses_a_file_at_the_destination(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.write_text("not a folder\n", encoding="utf-8")
    before = _tree(tmp_path)

    result = _deliver(str(src), "-o", str(dest))

    assert result.exit_code == 1
    assert len(_lines(result)) == 1 and "not a directory" in result.output
    assert _tree(tmp_path) == before


@pytest.mark.parametrize("target", ["dest", "dest/sections", "holder"])
def test_deliver_cmd_refuses_a_source_holding_a_link_to_the_destination(
    tmp_path: Path, target: str
) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    dest = tmp_path / "delivery" / "Exam 1"
    _make_doc(dest)
    places = {"dest": dest, "dest/sections": dest / "sections", "holder": dest.parent}
    (src / "sections" / "away").symlink_to(places[target], target_is_directory=True)
    before = _tree(tmp_path)

    result = _deliver(str(src), "-o", str(dest))

    assert result.exit_code == 1
    assert len(_lines(result)) == 1 and "leads to" in result.output
    assert _tree(tmp_path) == before


def test_deliver_cmd_refuses_a_broken_link_at_the_destination(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.symlink_to(tmp_path / "collection" / "Exam 1")
    before = _tree(tmp_path)

    result = _deliver(str(src), "-o", str(dest))

    assert result.exit_code == 1
    assert len(_lines(result)) == 1 and "broken symlink" in result.output
    assert _tree(tmp_path) == before


def test_deliver_cmd_refuses_a_dotdot_destination_through_a_file(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    (tmp_path / "delivery" / "other").mkdir(parents=True)
    (tmp_path / "delivery" / "book.zip").write_text("zip", encoding="utf-8")
    before = _tree(tmp_path)

    result = _deliver(str(src), "-o", str(tmp_path / "delivery" / "book.zip" / ".."))

    assert result.exit_code == 1
    assert len(_lines(result)) == 1 and "goes through" in result.output
    assert _tree(tmp_path) == before


def test_deliver_cmd_refuses_a_destination_link_that_loops(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    dest = tmp_path / "delivery" / "Exam 1"
    dest.parent.mkdir()
    dest.symlink_to(dest.name)
    before = _tree(tmp_path)

    result = _deliver(str(src), "-o", str(dest))

    assert result.exit_code == 1
    assert len(_lines(result)) == 1 and "broken symlink" in result.output
    assert _tree(tmp_path) == before


def test_a_path_refusal_runs_before_verify_and_writes_no_verdict(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    dest = tmp_path / "delivery" / "Exam 1"
    _make_doc(dest)
    (src / "sections" / "away").symlink_to(dest, target_is_directory=True)
    before = _tree(dest)

    result = _deliver(str(src), "-o", str(dest))

    assert result.exit_code == 1 and "leads to" in result.output
    assert list(tmp_path.rglob(".pagespeak-verdict*")) == []
    assert _tree(dest) == before


def test_a_path_refusal_wins_over_a_failing_document(tmp_path: Path) -> None:
    src = tmp_path / "out" / "Exam 1"
    _make_doc(src)
    (src / "Exam 1.md").write_text(_MASTER + "\n![fig](images/missing.png)\n", encoding="utf-8")

    result = _deliver(str(src), "-o", str(src / "delivery"))

    assert result.exit_code == 1 and "overlaps" in result.output
    assert list(tmp_path.rglob(".pagespeak-verdict*")) == []


def test_usage_states_what_the_refusals_above_do() -> None:
    usage = Path(__file__).resolve().parents[1] / "docs" / "usage.md"
    sentence = "Each of these refusals prints one line and exits 1, with nothing emptied or copied."
    assert sentence in usage.read_text(encoding="utf-8")
