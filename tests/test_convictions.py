from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from pw_foundation.exceptions import DataError, NotFoundError, PreconditionError

import pagespeak.services._convictions as cv
from pagespeak.services._qmd_search import SearchHit


@pytest.fixture
def delivered(tmp_path: Path) -> Path:
    """A section file reached through a delivery link whose name differs from
    the real folder's. Returns the typed path."""
    real = tmp_path / "collection" / "manuals" / "real-name"
    (real / "sections" / "ch1").mkdir(parents=True)
    (real / "sections" / "INDEX.md").write_text("index\n")
    (real / "sections" / "ch1" / "knee.md").write_text("# Knee\n")
    (tmp_path / "delivery").mkdir()
    (tmp_path / "delivery" / "link-name").symlink_to(real, target_is_directory=True)
    return tmp_path / "delivery" / "link-name" / "sections" / "ch1" / "knee.md"


def _record(expected: Path, hits: list[SearchHit] | None = None, **over: object) -> cv.Record:
    fields: dict = dict(
        query="how do I set the knee?",
        expected=expected,
        k=10,
        collection="manuals",
        hits=hits,
        cause=None,
        note=None,
        version="9.9.9",
    )
    fields.update(over)
    return cv.new_record(**fields)


def test_the_log_sits_in_the_conversions_folder(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAGESPEAK_CONVERSIONS_DIR", raising=False)
    assert cv.log_path() == Path.cwd() / "conversions" / "convictions.jsonl"
    monkeypatch.setenv("PAGESPEAK_CONVERSIONS_DIR", str(tmp_path / "elsewhere"))
    assert cv.log_path() == tmp_path / "elsewhere" / "convictions.jsonl"


def test_doc_folder_is_the_parent_of_the_sections_folder(tmp_path: Path) -> None:
    doc = tmp_path / "doc"
    nested = doc / "sections" / "part" / "sections"
    nested.mkdir(parents=True)
    (doc / "sections" / "INDEX.md").write_text("")
    assert cv.doc_folder(nested / "a.md") == doc
    assert cv.doc_folder(doc / "sections" / "a.md") == doc
    assert cv.doc_folder(tmp_path / "gone" / "sections" / "x" / "a.md") == tmp_path / "gone"
    assert cv.doc_folder(tmp_path / "loose" / "a.md") == tmp_path / "loose"


def test_a_path_typed_from_inside_the_folder_is_recorded_in_full(
    delivered: Path, monkeypatch
) -> None:
    monkeypatch.chdir(delivered.parent)
    record = _record(Path("knee.md"))
    assert record["expected_path"] == str(delivered.resolve())
    assert record["doc"] == "real-name"


def test_a_record_keeps_the_path_as_typed_and_where_it_really_is(delivered: Path) -> None:
    real = delivered.resolve()
    hits = [
        SearchHit(rank=1, file="qmd://manuals/gone.md", score=0.9, title=None),
        SearchHit(rank=2, file=str(real), score=0.8, title="Knee"),
    ]
    record = _record(delivered, hits, cause="heading-level", note="buried under Controls")
    assert record["expected"] == str(delivered)
    assert record["expected_path"] == str(real)
    assert record["doc"] == "link-name"
    assert (record["rank"], record["searched"], record["k"]) == (2, True, 10)
    assert record["results"][1] == {"rank": 2, "file": str(real), "score": 0.8, "title": "Knee"}
    assert (record["status"], record["collection"]) == ("open", "manuals")
    assert (record["cause"], record["note"]) == ("heading-level", "buried under Controls")
    assert record["pagespeak_version"] == "9.9.9"
    assert len(record["id"]) == 8 and record["time"].endswith("Z")


def test_a_record_holds_no_rank_when_the_file_is_not_returned_or_not_searched(
    delivered: Path,
) -> None:
    missed = _record(delivered, [SearchHit(rank=1, file="/other.md", score=1.0, title=None)])
    assert (missed["rank"], missed["searched"]) == (None, True)
    unsearched = _record(delivered, None)
    assert (unsearched["rank"], unsearched["searched"], unsearched["results"]) == (None, False, [])


def test_rank_finds_the_file_under_another_name(delivered: Path) -> None:
    hits = [
        SearchHit(rank=1, file="/other.md", score=1.0, title=None),
        SearchHit(rank=2, file=str(delivered), score=0.8, title=None),
    ]
    assert cv.rank_of(delivered.resolve(), hits) == 2


@pytest.fixture
def working(tmp_path: Path) -> Path:
    """A section file in a working folder under `out`, its delivered copy in a
    collection behind a delivery link, and another document's file of the same
    name. Returns the working file."""
    for doc in ("out/mixer", "collection/manuals/mixer", "collection/manuals/other"):
        (tmp_path / doc / "sections" / "ch1").mkdir(parents=True)
        (tmp_path / doc / "sections" / "INDEX.md").write_text("index\n")
        (tmp_path / doc / "sections" / "ch1" / "knee.md").write_text("# Knee\n")
    (tmp_path / "delivery").mkdir()
    (tmp_path / "delivery" / "mixer").symlink_to(
        tmp_path / "collection" / "manuals" / "mixer", target_is_directory=True
    )
    return tmp_path / "out" / "mixer" / "sections" / "ch1" / "knee.md"


def test_a_working_file_is_found_by_its_delivered_copy(working: Path, tmp_path: Path) -> None:
    manuals = tmp_path / "collection" / "manuals"
    copy = manuals / "mixer" / "sections" / "ch1" / "knee.md"
    hits = [
        SearchHit(rank=1, file=str(manuals / "other" / "sections" / "ch1" / "knee.md"), score=1.0, title=None),
        SearchHit(rank=2, file=str(copy.resolve()), score=0.8, title=None),
    ]  # fmt: skip
    record = _record(working, hits)
    assert (record["rank"], record["doc"]) == (2, "mixer")
    assert record["expected"] == str(working) and record["expected_path"] == str(working.resolve())
    assert cv.gold_fixture([record], description="d")["queries"][0]["expected_files"] == [
        "mixer/sections/ch1/knee.md"
    ]


def test_a_working_file_has_no_rank_when_only_another_documents_file_comes_back(
    working: Path, tmp_path: Path
) -> None:
    other = tmp_path / "collection" / "manuals" / "other" / "sections" / "ch1" / "knee.md"
    hits = [SearchHit(rank=1, file=str(other), score=1.0, title=None)]
    assert _record(working, hits)["rank"] is None


def test_a_working_file_with_no_delivered_copy_has_no_rank(working: Path, tmp_path: Path) -> None:
    copy = tmp_path / "delivery" / "mixer" / "sections" / "ch1" / "knee.md"
    hits = [SearchHit(rank=1, file=str(copy), score=1.0, title=None)]
    copy.unlink()
    assert _record(working, hits)["rank"] is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a folder whatever its mode")
def test_a_delivery_folder_that_cannot_be_read_gives_no_rank(working: Path, tmp_path: Path) -> None:
    delivered_to = tmp_path / "collection" / "manuals" / "mixer"
    hits = [SearchHit(rank=1, file="/elsewhere/knee.md", score=1.0, title=None)]
    delivered_to.chmod(0)
    try:
        assert _record(working, hits)["rank"] is None
    finally:
        delivered_to.chmod(0o755)


@pytest.mark.parametrize("layout", ["a section folder named out", "a linked working folder"])
def test_a_delivered_copy_is_found_from_the_path_as_typed(tmp_path: Path, layout: str) -> None:
    built = tmp_path / ("work/build" if "linked" in layout else "out/mixer")
    chapter = "out" if "named out" in layout else "ch1"
    for doc in (built, tmp_path / "delivery" / "mixer"):
        (doc / "sections" / chapter).mkdir(parents=True)
        (doc / "sections" / "INDEX.md").write_text("index\n")
        (doc / "sections" / chapter / "knee.md").write_text("# Knee\n")
    if "linked" in layout:
        (tmp_path / "out").mkdir()
        (tmp_path / "out" / "mixer").symlink_to(built, target_is_directory=True)
    typed = tmp_path / "out" / "mixer" / "sections" / chapter / "knee.md"
    copy = tmp_path / "delivery" / "mixer" / "sections" / chapter / "knee.md"
    hits = [SearchHit(rank=1, file=str(copy), score=1.0, title=None)]
    assert _record(typed, hits)["rank"] == 1


def test_the_working_file_itself_outranks_its_delivered_copy(working: Path, tmp_path: Path) -> None:
    copy = tmp_path / "collection" / "manuals" / "mixer" / "sections" / "ch1" / "knee.md"
    hits = [
        SearchHit(rank=1, file=str(copy), score=1.0, title=None),
        SearchHit(rank=2, file=str(working), score=0.8, title=None),
    ]
    assert _record(working, hits)["rank"] == 2


def test_a_new_id_avoids_the_ids_already_taken(delivered: Path, monkeypatch) -> None:
    ids = iter(["aaaaaaaa" + "0" * 24, "bbbbbbbb" + "0" * 24])
    monkeypatch.setattr(cv.uuid, "uuid4", lambda: type("U", (), {"hex": next(ids)})())
    assert _record(delivered, taken_ids={"aaaaaaaa"})["id"] == "bbbbbbbb"


def test_append_only_grows_the_log(tmp_path: Path, delivered: Path) -> None:
    log = tmp_path / "convictions.jsonl"
    first, second = _record(delivered), _record(delivered, query="ünïcode ✓")
    cv.append(log, first)
    before = log.read_bytes()
    cv.append(log, second)
    assert log.read_bytes().startswith(before)
    assert cv.read_lines(log) == [first, second]
    assert "ünïcode ✓" in log.read_text(encoding="utf-8")


def test_append_starts_a_new_line_after_a_torn_one(tmp_path: Path) -> None:
    log = tmp_path / "convictions.jsonl"
    log.write_text('{"id": "a"}')
    cv.append(log, {"id": "b"})
    assert [line["id"] for line in cv.read_lines(log)] == ["a", "b"]


@pytest.mark.parametrize("bad", ["not json", "[1, 2]", '{"query": "no id"}', '{"id": 7}'])
def test_a_line_that_is_not_a_record_is_refused_by_number(tmp_path: Path, bad: str) -> None:
    log = tmp_path / "convictions.jsonl"
    log.write_text('{"id": "a"}\n\n' + bad + "\n")
    with pytest.raises(DataError, match=r"convictions\.jsonl:3 "):
        cv.read_lines(log)


def test_a_missing_log_reads_as_empty(tmp_path: Path) -> None:
    assert cv.read_lines(tmp_path / "convictions.jsonl") == []


def test_fold_closes_a_record_with_its_resolved_line() -> None:
    lines = [
        {"id": "a", "status": "open", "query": "q1"},
        {"id": "b", "status": "open", "query": "q2"},
        {"id": "a", "status": "resolved", "time": "T2", "resolved_by": "scalpel promote"},
        {"id": "b", "status": "noted"},
    ]
    a, b = cv.fold(lines)
    assert (a["id"], a["status"], a["query"]) == ("a", "resolved", "q1")
    assert (a["resolved_time"], a["resolved_by"]) == ("T2", "scalpel promote")
    assert (b["id"], b["status"]) == ("b", "open")
    assert lines[0] == {"id": "a", "status": "open", "query": "q1"}


def test_resolve_appends_one_line_and_leaves_the_record_as_written(
    tmp_path: Path, delivered: Path
) -> None:
    log = tmp_path / "convictions.jsonl"
    record = _record(delivered)
    cv.append(log, record)
    before = log.read_bytes()
    closing = cv.resolve(log, record["id"], by="scalpel dehead", version="9.9.9")
    assert log.read_bytes().startswith(before)
    assert cv.read_lines(log) == [record, closing]
    assert closing["status"] == "resolved" and closing["resolved_by"] == "scalpel dehead"
    assert cv.fold(cv.read_lines(log))[0]["status"] == "resolved"
    with pytest.raises(PreconditionError, match="already resolved"):
        cv.resolve(log, record["id"], by="again", version="9.9.9")
    with pytest.raises(NotFoundError, match="no conviction deadbeef"):
        cv.find_open(log, "deadbeef")
    assert len(log.read_text().splitlines()) == 2


def test_a_gold_fixture_is_what_qmd_bench_reads(delivered: Path) -> None:
    first = _record(delivered, note="buried under Controls", k=5)
    again = _record(delivered)
    other = _record(delivered, query="another question", cause="split")
    fixture = cv.gold_fixture([first, again, other], description="from convictions")
    assert list(fixture) == ["description", "version", "collection", "queries"]
    assert (fixture["version"], fixture["collection"]) == (1, "manuals")
    assert fixture["queries"] == [
        {
            "id": first["id"],
            "query": "how do I set the knee?",
            "type": "semantic",
            "description": "buried under Controls",
            "expected_files": ["real-name/sections/ch1/knee.md"],
            "expected_in_top_k": 5,
        },
        {
            "id": other["id"],
            "query": "another question",
            "type": "semantic",
            "description": "split",
            "expected_files": ["real-name/sections/ch1/knee.md"],
            "expected_in_top_k": 10,
        },
    ]
    json.dumps(fixture)


def test_a_gold_fixture_keeps_each_expected_file_of_one_query(delivered: Path) -> None:
    index = delivered.parents[1] / "INDEX.md"
    fixture = cv.gold_fixture([_record(delivered), _record(index)], description="d")
    assert [q["expected_files"] for q in fixture["queries"]] == [
        ["real-name/sections/ch1/knee.md"],
        ["real-name/sections/INDEX.md"],
    ]


def test_a_gold_fixture_folds_paths_that_differ_only_in_letter_case(delivered: Path) -> None:
    first = _record(delivered)
    shouted = dict(_record(delivered), expected_path=first["expected_path"][:-7] + "KNEE.md")
    fixture = cv.gold_fixture([first, shouted], description="d")
    assert [q["id"] for q in fixture["queries"]] == [first["id"]]


def test_a_gold_fixture_leaves_out_a_record_with_no_query_or_no_file(delivered: Path) -> None:
    kept = _record(delivered)
    unasked = dict(_record(delivered), query="")
    unplaced = dict(_record(delivered, query="b"), expected_path=None)
    fixture = cv.gold_fixture([unasked, unplaced, kept], description="d")
    assert [q["id"] for q in fixture["queries"]] == [kept["id"]]


def test_a_gold_fixture_names_no_collection_when_the_records_disagree(delivered: Path) -> None:
    records = [_record(delivered), _record(delivered, query="b", collection=None)]
    assert "collection" not in cv.gold_fixture(records, description="d")
    unnamed = [_record(delivered, collection=None)]
    assert "collection" not in cv.gold_fixture(unnamed, description="d")
