from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import pagespeak.services._qmd_search as qs


def _fake_qmd(monkeypatch, *, stdout: str = "[]", returncode: int = 0) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(argv: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append(argv)
        assert kwargs.get("stdout") is subprocess.PIPE and "shell" not in kwargs
        return SimpleNamespace(returncode=returncode, stdout=stdout)

    monkeypatch.setattr(qs.subprocess, "run", run)
    return calls


def test_search_runs_qmd_query_with_the_documented_command_line(monkeypatch) -> None:
    calls = _fake_qmd(monkeypatch)
    assert qs.search("how do I set the knee?", k=7, collection="manuals") == []
    assert calls == [
        ["qmd", "query", "how do I set the knee?", "--format", "json", "-n", "7", "--full-path"]
        + ["-c", "manuals"]
    ]


def test_search_without_a_collection_passes_no_collection_flag(monkeypatch) -> None:
    calls = _fake_qmd(monkeypatch)
    qs.search("q", k=10)
    assert "-c" not in calls[0]


def test_search_returns_hits_in_rank_order_with_paths_on_disk(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    rows = [
        {"score": 0.93, "file": "/abs/doc/sections/a.md", "line": 3, "title": "A", "snippet": "…"},
        {"score": 0.5, "file": "./doc/sections/b.md", "line": 1, "title": "B"},
        {"docid": "#abc123", "score": 0.4, "file": "qmd://manuals/doc/gone.md", "line": 1},
    ]
    _fake_qmd(monkeypatch, stdout=json.dumps(rows))
    hits = qs.search("q", k=3)
    assert [h.rank for h in hits] == [1, 2, 3]
    assert hits[0] == qs.SearchHit(rank=1, file="/abs/doc/sections/a.md", score=0.93, title="A")
    assert hits[1].file == str(tmp_path.resolve() / "doc/sections/b.md")
    assert hits[2].file == "qmd://manuals/doc/gone.md"
    assert hits[2].title is None


def test_search_says_so_plainly_when_qmd_is_not_installed(monkeypatch) -> None:
    def run(argv: list[str], **kwargs: object) -> None:
        raise FileNotFoundError(2, "No such file or directory", "qmd")

    monkeypatch.setattr(qs.subprocess, "run", run)
    with pytest.raises(qs.QmdNotInstalledError, match="qmd.*not installed"):
        qs.search("q", k=10)


def test_search_reports_a_failed_qmd_run_with_its_exit_code(monkeypatch) -> None:
    _fake_qmd(monkeypatch, stdout="", returncode=1)
    with pytest.raises(qs.QmdSearchError, match="exited with status 1"):
        qs.search("q", k=10, collection="nope")


_NO_LIST, _NO_FILE = "did not print a JSON result list", "names no file"


@pytest.mark.parametrize(
    ("stdout", "said"),
    [
        ("not json", _NO_LIST),
        ('{"file": "x"}', _NO_LIST),
        ('"file"', _NO_LIST),
        ('[{"score": 1}]', "qmd result 1 " + _NO_FILE),
        ('[{"file": "/a.md"}, 3]', "qmd result 2 " + _NO_FILE),
    ],
)
def test_search_refuses_output_it_cannot_read(monkeypatch, stdout: str, said: str) -> None:
    _fake_qmd(monkeypatch, stdout=stdout)
    with pytest.raises(qs.QmdSearchError, match=said):
        qs.search("q", k=10)


def test_search_reads_a_real_process(monkeypatch, tmp_path: Path) -> None:
    script = tmp_path / "qmd"
    script.write_text(
        '#!/bin/sh\n[ "$2" = fail ] && { echo progress >&2; exit 3; }\n'
        """printf '[{"file": "/abs/a.md", "score": 0.5}]'\n"""
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/bin:/usr/bin")

    assert qs.search("q", k=1) == [qs.SearchHit(rank=1, file="/abs/a.md", score=0.5, title=None)]
    with pytest.raises(qs.QmdSearchError, match="exited with status 3"):
        qs.search("fail", k=1)
