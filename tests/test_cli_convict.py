from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import pagespeak
import pagespeak.services._convictions as cv
import pagespeak.services._qmd_search as qs
from pagespeak.cli import app

from .fixtures.cli_runner import StrictRunner

runner = StrictRunner()


@pytest.fixture
def conversions(tmp_path: Path, monkeypatch) -> Path:
    folder = tmp_path / "conversions"
    folder.mkdir()
    monkeypatch.setenv("PAGESPEAK_CONVERSIONS_DIR", str(folder))
    return folder


@pytest.fixture
def section(conversions: Path) -> Path:
    doc = conversions / "delivery" / "mixer"
    (doc / "sections").mkdir(parents=True)
    (doc / "sections" / "INDEX.md").write_text("index\n")
    target = doc / "sections" / "routing.md"
    target.write_text("# Routing\n")
    return target


def _fake_qmd(monkeypatch, files: list[str]) -> list[list[str]]:
    calls: list[list[str]] = []
    rows = [{"score": 1 - i / 10, "file": f, "title": Path(f).stem} for i, f in enumerate(files)]

    def run(argv: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append(argv)
        return SimpleNamespace(returncode=0, stdout=json.dumps(rows))

    monkeypatch.setattr(qs.subprocess, "run", run)
    return calls


def _no_qmd(monkeypatch) -> None:
    def run(argv: list[str], **kwargs: object) -> None:
        raise AssertionError("qmd must not run")

    monkeypatch.setattr(qs.subprocess, "run", run)


def _log(conversions: Path) -> list[dict]:
    return cv.read_lines(conversions / "convictions.jsonl")


def test_add_shows_where_the_expected_file_came_and_records_it(
    conversions: Path, section: Path, monkeypatch
) -> None:
    calls = _fake_qmd(monkeypatch, ["/other/a.md", str(section.resolve())])
    result = runner.invoke(
        app,
        ["convict", "add", "how do I route a bus?", "--expected", str(section)]
        + ["--collection", "manuals", "--cause", "heading-level", "--note", "under Setup"],
    )
    assert result.exit_code == 0, result.output
    assert calls[0][:3] == ["qmd", "query", "how do I route a bus?"]
    assert calls[0][-2:] == ["-c", "manuals"]
    lines = result.output.splitlines()
    assert lines[0].split() == ["1", "1.00", "/other/a.md"]
    assert lines[1].endswith("← expected") and lines[1].split()[:2] == ["2", "0.90"]
    (record,) = _log(conversions)
    assert f"recorded conviction {record['id']} (rank 2 of 10)" in lines[2]
    assert (record["rank"], record["doc"], record["k"]) == (2, "mixer", 10)
    assert (record["cause"], record["note"]) == ("heading-level", "under Setup")
    assert record["query"] == "how do I route a bus?" and len(record["results"]) == 2
    assert record["collection"] == "manuals"
    assert record["pagespeak_version"] == pagespeak.__version__


def test_add_records_a_file_that_was_not_returned(
    conversions: Path, section: Path, monkeypatch
) -> None:
    calls = _fake_qmd(monkeypatch, ["/other/a.md"])
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(section), "-k", "3"])
    assert result.exit_code == 0, result.output
    assert calls[0][calls[0].index("-n") + 1] == "3" and "-c" not in calls[0]
    assert "(not in the top 3)" in result.output and "← expected" not in result.output
    (record,) = _log(conversions)
    assert (record["rank"], record["collection"]) == (None, None)


def test_add_finds_a_working_file_by_its_delivered_copy(
    conversions: Path, section: Path, monkeypatch
) -> None:
    working = conversions / "out" / "mixer" / "sections" / "routing.md"
    working.parent.mkdir(parents=True)
    working.write_text("# Routing\n")
    _fake_qmd(monkeypatch, ["/other/a.md", str(section.resolve())])
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(working)])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[1].endswith("← expected") and "(rank 2 of 10)" in lines[-1]
    (record,) = _log(conversions)
    assert (record["rank"], record["doc"], record["expected"]) == (2, "mixer", str(working))


def test_add_no_search_records_without_running_qmd(
    conversions: Path, section: Path, monkeypatch
) -> None:
    _no_qmd(monkeypatch)
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(section), "--no-search"])
    assert result.exit_code == 0, result.output
    assert "(not searched)" in result.output
    (record,) = _log(conversions)
    assert (record["searched"], record["rank"], record["results"]) == (False, None, [])


def test_add_says_so_when_qmd_is_not_installed(
    conversions: Path, section: Path, monkeypatch
) -> None:
    def run(argv: list[str], **kwargs: object) -> None:
        raise FileNotFoundError(2, "No such file or directory", "qmd")

    monkeypatch.setattr(qs.subprocess, "run", run)
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(section)])
    assert result.exit_code == 1
    assert "qmd is not installed" in result.output and "--no-search" in result.output
    assert not (conversions / "convictions.jsonl").exists()


def test_add_refuses_when_qmd_fails(conversions: Path, section: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        qs.subprocess, "run", lambda argv, **kw: SimpleNamespace(returncode=1, stdout="")
    )
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(section)])
    assert result.exit_code == 1 and "exited with status 1" in result.output
    assert not (conversions / "convictions.jsonl").exists()


def test_add_refuses_without_a_conversions_folder(tmp_path: Path, monkeypatch) -> None:
    _no_qmd(monkeypatch)
    missing = tmp_path / "nowhere"
    monkeypatch.setenv("PAGESPEAK_CONVERSIONS_DIR", str(missing))
    expected = tmp_path / "a.md"
    expected.write_text("x")
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(expected)])
    assert result.exit_code == 1
    assert "no conversions folder" in result.output and "PAGESPEAK_CONVERSIONS_DIR" in result.output
    assert not missing.exists()


def test_add_refuses_an_expected_file_that_is_not_there(conversions: Path, monkeypatch) -> None:
    _no_qmd(monkeypatch)
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(conversions / "no.md")])
    assert result.exit_code == 2
    assert not (conversions / "convictions.jsonl").exists()


def test_add_refuses_a_folder_as_the_expected_file(
    conversions: Path, section: Path, monkeypatch
) -> None:
    _no_qmd(monkeypatch)
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(section.parent)])
    assert result.exit_code == 2
    assert not (conversions / "convictions.jsonl").exists()


def test_add_refuses_a_log_it_cannot_read(conversions: Path, section: Path, monkeypatch) -> None:
    _no_qmd(monkeypatch)
    log = conversions / "convictions.jsonl"
    log.write_text("not json\n")
    result = runner.invoke(app, ["convict", "add", "q", "--expected", str(section), "--no-search"])
    assert result.exit_code == 1 and "convictions.jsonl:1 " in result.output
    assert log.read_text() == "not json\n"


def _seed(conversions: Path, section: Path) -> tuple[dict, dict]:
    log = conversions / "convictions.jsonl"
    common: dict = dict(expected=section, k=10, collection="manuals", hits=None, version="9.9.9")
    first = cv.new_record(query="first question", cause="split", note="a note", **common)
    second = cv.new_record(query="second question", cause=None, note=None, **common)
    second["doc"] = "other-doc"
    cv.append(log, first)
    cv.append(log, second)
    cv.resolve(log, first["id"], by="scalpel promote", version="9.9.9")
    return first, second


def test_list_shows_open_records_and_all_adds_the_resolved(
    conversions: Path, section: Path
) -> None:
    first, second = _seed(conversions, section)
    plain = runner.invoke(app, ["convict", "list"])
    assert plain.exit_code == 0, plain.output
    assert second["id"] in plain.output and first["id"] not in plain.output
    header, *rest = plain.output.splitlines()
    assert header.endswith("  other-doc  not searched")
    assert rest == ["    query:    second question", f"    expected: {section}", "1 open"]

    everything = runner.invoke(app, ["convict", "list", "--all"])
    assert first["id"] in everything.output and second["id"] in everything.output
    assert "by scalpel promote" in everything.output and "[split]" in everything.output
    assert "note:     a note" in everything.output
    assert everything.output.splitlines()[-1] == "1 open, 1 resolved"

    one_doc = runner.invoke(app, ["convict", "list", "--all", "--doc", "mixer"])
    assert first["id"] in one_doc.output and second["id"] not in one_doc.output
    assert one_doc.output.splitlines()[-1] == "0 open, 1 resolved"


def test_list_doc_names_one_document(conversions: Path, section: Path) -> None:
    first, second = _seed(conversions, section)
    other = runner.invoke(app, ["convict", "list", "--doc", "other-doc"])
    assert second["id"] in other.output and other.output.splitlines()[-1] == "1 open"
    mixer = runner.invoke(app, ["convict", "list", "--doc", "mixer"])
    assert second["id"] not in mixer.output and mixer.output.strip() == "0 open"


def test_list_doc_says_so_when_no_record_names_the_document(
    conversions: Path, section: Path
) -> None:
    empty = runner.invoke(app, ["convict", "list", "--doc", "mixr"])
    assert empty.exit_code == 0, empty.output
    assert empty.output.splitlines() == ["no record names the document 'mixr'", "0 open"]
    _seed(conversions, section)
    for extra in ([], ["--all"]):
        result = runner.invoke(app, ["convict", "list", "--doc", "mixr", *extra])
        assert result.exit_code == 0, result.output
        assert result.output.splitlines()[0] == (
            "no record names the document 'mixr'; on record: mixer, other-doc"
        )
        assert len(result.output.splitlines()) == 2


def test_list_doc_reads_past_records_that_name_no_document(conversions: Path) -> None:
    log = conversions / "convictions.jsonl"
    cv.append(log, {"id": "aaaa1111", "status": "open", "query": "q"})
    cv.append(log, {"id": "bbbb2222", "status": "open", "doc": 5})
    unnamed = runner.invoke(app, ["convict", "list", "--doc", "mixr"])
    assert unnamed.output.splitlines() == ["no record names the document 'mixr'", "0 open"]
    for number, name in enumerate(["zeta", "alpha", "mid", "beta"]):
        cv.append(log, {"id": f"cccc000{number}", "status": "open", "doc": name})
    named = runner.invoke(app, ["convict", "list", "--doc", "mixr"])
    assert named.output.splitlines()[0] == (
        "no record names the document 'mixr'; on record: alpha, beta, mid, zeta"
    )


def test_list_with_no_log_reports_none_open(conversions: Path) -> None:
    result = runner.invoke(app, ["convict", "list"])
    assert result.exit_code == 0 and result.output.strip() == "0 open"


def test_list_refuses_a_log_it_cannot_read(conversions: Path) -> None:
    (conversions / "convictions.jsonl").write_text("not json\n")
    result = runner.invoke(app, ["convict", "list"])
    assert result.exit_code == 1 and "convictions.jsonl:1 " in result.output


def test_export_gold_writes_a_fixture_and_keeps_an_existing_file(
    conversions: Path, section: Path, tmp_path: Path
) -> None:
    first, second = _seed(conversions, section)
    gold = tmp_path / "gold.json"
    result = runner.invoke(app, ["convict", "export-gold", str(gold)])
    assert result.exit_code == 0, result.output
    assert "wrote 2 query(ies)" in result.output and "qmd bench" in result.output
    fixture = json.loads(gold.read_text())
    assert fixture["collection"] == "manuals" and fixture["version"] == 1
    assert [q["id"] for q in fixture["queries"]] == [first["id"], second["id"]]
    assert fixture["queries"][0]["expected_files"] == ["mixer/sections/routing.md"]

    gold.write_text("curated by hand\n")
    again = runner.invoke(app, ["convict", "export-gold", str(gold)])
    assert again.exit_code == 1 and "not overwritten" in again.output
    assert gold.read_text() == "curated by hand\n"


def test_export_gold_makes_the_folder_of_its_file(
    conversions: Path, section: Path, tmp_path: Path
) -> None:
    _seed(conversions, section)
    gold = tmp_path / "gold" / "sets" / "mixer.json"
    result = runner.invoke(app, ["convict", "export-gold", str(gold)])
    assert result.exit_code == 0, result.output
    assert len(json.loads(gold.read_text())["queries"]) == 2


def test_export_gold_refuses_an_empty_log(conversions: Path, tmp_path: Path) -> None:
    gold = tmp_path / "gold" / "set.json"
    result = runner.invoke(app, ["convict", "export-gold", str(gold)])
    assert result.exit_code == 1 and "no convictions to export" in result.output
    assert not gold.parent.exists()


@pytest.mark.parametrize("breaker", ["\u2028", "\u2029", "\x85", "\x0c"])
def test_a_query_holding_a_line_breaking_character_keeps_the_log_readable(
    conversions: Path, section: Path, monkeypatch, breaker: str
) -> None:
    _no_qmd(monkeypatch)
    query = f"gain{breaker}staging"
    added = runner.invoke(
        app,
        [
            "convict",
            "add",
            query,
            "--expected",
            str(section),
            "--no-search",
            "--note",
            f"a{breaker}b",
        ],
    )
    assert added.exit_code == 0

    listed = runner.invoke(app, ["convict", "list"])
    exported = runner.invoke(app, ["convict", "export-gold", str(conversions / "gold.json")])

    assert listed.exit_code == 0 and listed.output.strip().endswith("1 open")
    assert exported.exit_code == 0
    assert json.loads((conversions / "gold.json").read_text())["queries"][0]["query"] == query
    assert [(r["query"], r["note"]) for r in _log(conversions)] == [(query, f"a{breaker}b")]
