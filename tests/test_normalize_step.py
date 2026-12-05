"""Tests for services/_normalize_step.py: normalize as the pipeline runs it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pagespeak.services._normalize_decision import NormalizeModeOption
from pagespeak.services._normalize_step import normalize_document

_DOC = "# Book\n\n## One\n\nbody one\n\n## Two\n\nbody two\n"


def _run(
    out: Path, *, mode: NormalizeModeOption = "heuristic", authored_in_memory: bool = False
) -> str:
    return normalize_document(
        _DOC,
        mode=mode,
        src=out / "book.pdf",
        out=out,
        pdf_backend="docling",
        heading_hierarchy=True,
        model="a-model",
        authored_in_memory=authored_in_memory,
    )


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Record what reaches the routing and the leveller; nothing calls a model."""
    seen: dict[str, object] = {}

    def resolve(md: str) -> str:
        seen["resolved_from"] = md
        return "llm_full"

    def route(mode: str, src: Path, **kwargs: object) -> str:
        seen["routed"] = (mode, src, kwargs)
        return "llm_dehead"

    def gather(md: str, **kwargs: object) -> str:
        seen["gathered"] = (md, kwargs)
        return "handoff"

    def apply(md: str, data: object) -> str:
        seen["applied"] = (md, data)
        return "levelled"

    monkeypatch.setattr("pagespeak.services._normalize_decision.resolve_normalize_mode", resolve)
    monkeypatch.setattr(
        "pagespeak.services._normalize_decision.route_authoritative_hierarchy", route
    )
    monkeypatch.setattr("pagespeak.services._heading_normalize.gather_normalize_levels", gather)
    monkeypatch.setattr("pagespeak.services._heading_normalize.apply_normalization", apply)
    return seen


def test_auto_is_settled_from_the_markdown_before_the_routing(
    tmp_path: Path, calls: dict[str, object]
) -> None:
    _run(tmp_path, mode="auto")

    assert calls["resolved_from"] == _DOC
    mode, src, kwargs = calls["routed"]  # type: ignore[misc]
    assert mode == "llm_full" and src == tmp_path / "book.pdf"
    assert kwargs == {
        "pdf_backend": "docling",
        "heading_hierarchy": True,
        "out": tmp_path,
        "markdown": _DOC,
    }


def test_a_concrete_mode_goes_to_the_routing_unresolved(
    tmp_path: Path, calls: dict[str, object]
) -> None:
    _run(tmp_path, mode="llm")

    assert "resolved_from" not in calls
    assert calls["routed"][0] == "llm"  # type: ignore[index]


def test_the_routed_mode_reaches_the_leveller_with_its_cache_and_model(
    tmp_path: Path, calls: dict[str, object]
) -> None:
    result = _run(tmp_path)

    md, kwargs = calls["gathered"]  # type: ignore[misc]
    assert md == _DOC
    assert kwargs == {
        "mode": "llm_dehead",
        "cache_dir": tmp_path / ".heading-normalize-cache",
        "model": "a-model",
        "authored_levels": False,
    }
    assert calls["applied"] == (_DOC, "handoff")
    assert result == "levelled"


@pytest.mark.parametrize(
    ("marker", "in_memory", "expected"),
    [(None, False, False), (None, True, True), (True, False, True), (False, True, True)],
)
def test_authored_headings_come_from_the_marker_or_the_run(
    tmp_path: Path,
    calls: dict[str, object],
    marker: bool | None,
    in_memory: bool,
    expected: bool,
) -> None:
    if marker is not None:
        (tmp_path / ".pagespeak-hierarchy.json").write_text(
            json.dumps({"authored_headings": marker}), encoding="utf-8"
        )

    _run(tmp_path, authored_in_memory=in_memory)

    assert calls["gathered"][1]["authored_levels"] is expected  # type: ignore[index]
