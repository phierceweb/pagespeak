"""Tests for Docling heading-hierarchy option construction + level fixups.

Pure functions — no Docling conversion. The option-construction tests need
the docling package for the real `HeadingHierarchyOptions` model; the
markdown fixups do not.
"""

from __future__ import annotations

import copy
import random
import re
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, model_validator

from pagespeak.backends._docling_headings import (
    HEADING_MAX_LEVEL,
    clamp_heading_overflow,
    coerce_option_value,
    enable_heading_hierarchy,
    promote_headings_without_h1,
)

# --- promote_headings_without_h1 ---


def test_promote_shifts_up_when_no_h1() -> None:
    md = "## Chapter\n\ntext\n\n### Section\n\n###### Deep\n"
    out = promote_headings_without_h1(md)
    assert out.splitlines()[0] == "# Chapter"
    assert "## Section" in out
    assert "##### Deep" in out


def test_promote_noop_when_h1_present() -> None:
    """Docling emitted a TitleItem — shifting would destroy the title."""
    md = "# Title\n\n## Chapter\n\n### Section\n"
    assert promote_headings_without_h1(md) == md


def test_promote_ignores_fenced_code() -> None:
    """A `#` comment inside a fence is not a heading: it must neither
    suppress the shift nor be rewritten."""
    md = "## Chapter\n\n```python\n# not a heading\n```\n\n### Section\n"
    out = promote_headings_without_h1(md)
    assert "# not a heading" in out
    assert "# Chapter" in out
    assert "## Section" in out


def test_promote_handles_tilde_fences() -> None:
    md = "## Chapter\n\n~~~\n# fake\n~~~\n\n### Section\n"
    out = promote_headings_without_h1(md)
    assert "# fake" in out
    assert "## Section" in out


def test_promote_leaves_non_heading_hashes_alone() -> None:
    md = "## Chapter\n\n#hashtag not a heading\n"
    out = promote_headings_without_h1(md)
    assert "#hashtag not a heading" in out


def test_promote_no_headings_is_unchanged() -> None:
    md = "just body text\n\nmore text\n"
    assert promote_headings_without_h1(md) == md


def test_promote_empty_document() -> None:
    assert promote_headings_without_h1("") == ""


def test_promote_preserves_trailing_newline() -> None:
    md = "## Chapter\n\nbody\n"
    assert promote_headings_without_h1(md).endswith("body\n")


def test_promote_is_idempotent_once_an_h1_exists() -> None:
    """A second pass is a no-op — the first pass created the H1."""
    once = promote_headings_without_h1("## Chapter\n\n### Section\n")
    assert promote_headings_without_h1(once) == once


def test_promote_rescues_seven_hash_headings() -> None:
    """The no-title shift alone brings a level-6 heading (7 hashes) back to
    valid markdown — the deepest tier survives distinct from level 5."""
    md = "## Chapter\n\n###### Banner\n\n####### Payload\n"
    out = promote_headings_without_h1(md)
    assert "# Chapter" in out
    assert "##### Banner" in out
    assert "###### Payload" in out


# --- clamp_heading_overflow ---


def test_clamp_rewrites_seven_hashes_to_six() -> None:
    md = "# Title\n\n####### Deep\n"
    assert "###### Deep" in clamp_heading_overflow(md)


def test_clamp_leaves_valid_headings_alone() -> None:
    md = "# Title\n\n###### Deep\n\nbody\n"
    assert clamp_heading_overflow(md) == md


def test_clamp_ignores_fenced_code() -> None:
    md = "# Title\n\n```\n####### not a heading\n```\n"
    assert clamp_heading_overflow(md) == md


# --- coerce_option_value ---


class _Model:
    """Stand-in for a pydantic options model (duck-typed on model_fields)."""

    model_fields = {"enabled": None, "max_level": None}

    def __init__(self, enabled: bool = False, max_level: int = 6) -> None:
        self.enabled = enabled
        self.max_level = max_level


def test_coerce_rebuilds_model_from_dict() -> None:
    out = coerce_option_value(_Model(), {"enabled": True, "max_level": 4})
    assert isinstance(out, _Model)
    assert out.enabled is True
    assert out.max_level == 4


def test_coerce_passes_through_non_dict() -> None:
    assert coerce_option_value(_Model(), 2.5) == 2.5


def test_coerce_passes_through_when_target_is_not_a_model() -> None:
    """A plain scalar field assigned a dict stays a dict — only nested
    option models are rebuilt."""
    value = {"a": 1}
    assert coerce_option_value(1.0, value) is value


def test_coerce_bad_dict_warns_and_passes_through(
    caplog: pytest.LogCaptureFixture,
) -> None:
    value = {"not_a_field": True}
    with caplog.at_level("WARNING"):
        out = coerce_option_value(_Model(), value)
    assert out is value
    assert any("docling_option_coercion_failed" in r.message for r in caplog.records)


class _Inner(BaseModel):
    scale: float = 1.0


class _Options(BaseModel):
    enabled: bool = False
    inner: _Inner = _Inner()

    @model_validator(mode="before")
    @classmethod
    def _accept_old_name(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.pop("turned_on", False):
            data["enabled"] = True
        return data


class _KeepsExtraKeys(BaseModel):
    model_config = ConfigDict(extra="allow")
    enabled: bool = False


class _RejectsExtraKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False


def _unknown_key_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.message for r in caplog.records if "docling_unknown_pipeline_option" in r.message]


def test_coerce_warns_on_a_key_the_model_ignores(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING"):
        out = coerce_option_value(
            _Options(), {"enabled": True, "not_a_field": 1}, key="some_options"
        )
    assert isinstance(out, _Options)
    assert out.enabled is True
    warnings = _unknown_key_warnings(caplog)
    assert len(warnings) == 1
    assert "some_options.not_a_field" in warnings[0]


def test_coerce_warns_on_an_ignored_key_of_a_model_inside_the_model(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING"):
        out = coerce_option_value(
            _Options(), {"inner": {"scale": 2.0, "bogus": 1}}, key="some_options"
        )
    assert out.inner.scale == 2.0
    warnings = _unknown_key_warnings(caplog)
    assert len(warnings) == 1
    assert "some_options.inner.bogus" in warnings[0]


def test_coerce_known_keys_log_nothing(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING"):
        out = coerce_option_value(
            _Options(), {"enabled": True, "inner": {"scale": 2.0}}, key="some_options"
        )
    assert out.enabled is True
    assert caplog.records == []


def test_coerce_key_a_validator_renames_is_not_unknown(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A deprecated name the model still accepts is not a field of it."""
    value = {"turned_on": True}
    with caplog.at_level("WARNING"):
        out = coerce_option_value(_Options(), value, key="some_options")
    assert out.enabled is True
    assert value == {"turned_on": True}
    assert caplog.records == []


def test_coerce_still_rebuilds_when_pydantic_cannot_forbid_per_call(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """pydantic before 2.12: `model_validate` takes no `extra`."""
    monkeypatch.setattr(_Options, "model_validate", staticmethod(lambda obj: _Options(**obj)))
    with caplog.at_level("WARNING"):
        out = coerce_option_value(
            _Options(), {"enabled": True, "not_a_field": 1}, key="some_options"
        )
    assert isinstance(out, _Options)
    assert out.enabled is True
    assert caplog.records == []


def test_coerce_model_that_keeps_extra_keys_logs_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING"):
        out = coerce_option_value(_KeepsExtraKeys(), {"anything": 1}, key="some_options")
    assert isinstance(out, _KeepsExtraKeys)
    assert caplog.records == []


def test_coerce_model_that_rejects_extra_keys_reports_only_the_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    value = {"anything": 1}
    with caplog.at_level("WARNING"):
        out = coerce_option_value(_RejectsExtraKeys(), value, key="some_options")
    assert out is value
    assert any("docling_option_coercion_failed" in r.message for r in caplog.records)
    assert _unknown_key_warnings(caplog) == []


class _GenLeaf(BaseModel):
    scale: float = 1.0
    label: str = ""


class _GenNode(BaseModel):
    enabled: bool = False
    leaf: _GenLeaf = _GenLeaf()
    leaves: list[_GenLeaf] = []
    params: dict[str, Any] = {}

    @model_validator(mode="before")
    @classmethod
    def _accept_old_name(cls, data: Any) -> Any:
        if isinstance(data, dict) and "turned_on" in data:
            data["enabled"] = bool(data.pop("turned_on"))
        return data


def _generated_leaf(rng: random.Random, path: str, unknown: set[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if rng.random() < 0.5:
        out["scale"] = rng.choice([0.5, 2.0])
    if rng.random() < 0.5:
        out["label"] = "x"
    for _ in range(rng.choice([0, 0, 1, 2])):
        name = f"zz_{rng.randrange(1000)}"
        out[name] = rng.choice([1, "a", None, {"k": 1}])
        unknown.add(f"{path}.{name}")
    return out


def _generated_node(rng: random.Random, unknown: set[str]) -> dict[str, Any]:
    """A dict for `_GenNode`; `unknown` receives the dotted path of every key no model has."""
    out = _generated_leaf(rng, "opt", unknown)
    out.pop("scale", None)
    out.pop("label", None)
    if rng.random() < 0.5:
        out[rng.choice(["enabled", "turned_on"])] = True
    if rng.random() < 0.5:
        out["leaf"] = _generated_leaf(rng, "opt.leaf", unknown)
    if rng.random() < 0.5:
        out["leaves"] = [
            _generated_leaf(rng, f"opt.leaves.{i}", unknown) for i in range(rng.randrange(3))
        ]
    if rng.random() < 0.5:
        out["params"] = {f"zz_{rng.randrange(1000)}": 1, "anything": {"nested": True}}
    return out


def test_coerce_reports_exactly_the_dropped_keys_over_generated_dicts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rng = random.Random(20261201)
    key_re = re.compile(r"key='([^']+)'")
    with_unknown = 0
    for _ in range(10_000):
        unknown: set[str] = set()
        value = _generated_node(rng, unknown)
        before = copy.deepcopy(value)
        caplog.clear()
        with caplog.at_level("WARNING"):
            out = coerce_option_value(_GenNode(), value, key="opt")
        assert out == _GenNode(**copy.deepcopy(before))
        assert value == before
        reported = [key_re.search(m).group(1) for m in _unknown_key_warnings(caplog)]  # type: ignore[union-attr]
        assert sorted(reported) == sorted(unknown), before
        assert len(caplog.records) == len(reported)
        with_unknown += bool(unknown)
    assert 2_000 < with_unknown < 9_500


# --- enable_heading_hierarchy ---


def test_enable_warns_and_noops_on_old_docling(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Docling < 2.109 has no heading_hierarchy_options — degrade to flat
    levels with a warning rather than raising."""
    opts = SimpleNamespace()
    with caplog.at_level("WARNING"):
        enable_heading_hierarchy(opts)
    assert any("docling_heading_hierarchy_unavailable" in r.message for r in caplog.records)
    assert not hasattr(opts, "heading_hierarchy_options")


def test_enable_sets_real_instance_full_depth_and_parsed_pages() -> None:
    pytest.importorskip("docling")
    from docling.datamodel.pipeline_options import (
        HeadingHierarchyOptions,
        PdfPipelineOptions,
    )

    opts = PdfPipelineOptions()
    enable_heading_hierarchy(opts)

    assert isinstance(opts.heading_hierarchy_options, HeadingHierarchyOptions)
    assert opts.heading_hierarchy_options.enabled is True
    # Full depth; the 7-hash render overflow is handled at the markdown
    # layer (promotion, then clamp), not by discarding the deepest tier.
    assert opts.heading_hierarchy_options.max_level == HEADING_MAX_LEVEL == 6
    assert opts.generate_parsed_pages is True


def test_parsed_pages_stay_on_for_a_docling_that_keeps_its_own_heading_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A Docling that keeps its own heading lines (2.144+) still gets parsed pages:
    # its heading-region lines level some headings differently from the full page.
    pytest.importorskip("docling")
    from docling.datamodel.pipeline_options import PdfPipelineOptions

    class HeadingHierarchyModel:
        def retain_parsed_lines(self, page: object) -> None:
            return None

    model = ModuleType("heading_hierarchy_model")
    model.HeadingHierarchyModel = HeadingHierarchyModel
    monkeypatch.setitem(
        sys.modules, "docling.models.stages.heading_hierarchy.heading_hierarchy_model", model
    )
    opts = PdfPipelineOptions()

    enable_heading_hierarchy(opts)

    assert opts.generate_parsed_pages is True
