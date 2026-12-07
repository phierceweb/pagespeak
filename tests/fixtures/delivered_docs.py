"""A converted document folder for the delivery tests, and the working folder they run in."""

from __future__ import annotations

from pathlib import Path

import pytest

_MASTER = "# Exam\n\n## Question 001\n\nq1\n"


@pytest.fixture(autouse=True)
def _outside_the_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify's source-PDF fallback is `conversions/in` under the working folder."""
    monkeypatch.chdir(tmp_path)


def _make_doc(doc_dir: Path, stem: str) -> None:
    """A converted document dir: master .md + stage checkpoints + run record
    + images/ + sections/ + vision cache."""
    doc_dir.mkdir(parents=True, exist_ok=True)
    (doc_dir / f"{stem}.md").write_text(_MASTER, encoding="utf-8")
    for stage in ("raw", "cleaned", "normalized", "repaired", "visioned"):
        (doc_dir / f"{stem}.{stage}.md").write_text(f"{stage}\n", encoding="utf-8")
    (doc_dir / ".pagespeak-run.json").write_text("{}\n", encoding="utf-8")
    (doc_dir / "manifest.json").write_text("{}\n", encoding="utf-8")
    (doc_dir / "images").mkdir()
    (doc_dir / "images" / "fig.png").write_bytes(b"\x89PNG\r\n")
    (doc_dir / "sections").mkdir()
    (doc_dir / "sections" / "Question 001.md").write_text(
        "## Question 001\n\nq1\n", encoding="utf-8"
    )
    (doc_dir / "sections" / "INDEX.md").write_text("idx\n", encoding="utf-8")
    (doc_dir / ".vision-cache").mkdir()
    (doc_dir / ".vision-cache" / "abc.json").write_text("{}\n", encoding="utf-8")
