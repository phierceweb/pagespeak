"""Tests for cli._manifest_seed: provenance defaults from a pagespring manifest."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from pagespeak import IngestResult
from pagespeak.cli import app
from pagespeak.cli._manifest_seed import apply_manifest_defaults

runner = CliRunner()

MANIFEST = {"schema_version": 6, "pagespring_version": "0.9.0", "slug": "doc", "title": "Doc Guide"}


def _staged(tmp_path: Path, manifest: object = MANIFEST) -> Path:
    """A document staged the way pagespring leaves one: the file beside its manifest."""
    folder = tmp_path / "in" / "doc"
    folder.mkdir(parents=True)
    src = folder / "doc.md"
    src.write_text("# Doc\n\n## Setup\n\nPlug it in and wait for the light.\n", encoding="utf-8")
    if manifest is not None:
        text = manifest if isinstance(manifest, str) else json.dumps(manifest)
        (folder / "manifest.json").write_text(text, encoding="utf-8")
    return src


def _capture(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    def fake(input_path: Path, **kwargs: Any) -> IngestResult:
        captured.update(kwargs)
        return IngestResult(markdown="# x", source_format="md")

    monkeypatch.setattr("pagespeak.cli._convert.to_markdown", fake)
    return captured


def _convert(src: Path, out: Path, *flags: str) -> Any:
    return runner.invoke(app, ["convert", str(src), "-o", str(out), "--no-diagrams", *flags])


def test_a_first_conversion_takes_provenance_and_the_title(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _capture(monkeypatch)
    src = _staged(tmp_path)
    result = _convert(src, tmp_path / "out")
    assert result.exit_code == 0, result.output
    assert (captured["provenance"], captured["source_label"]) == (True, "Doc Guide")
    notice = f"defaults inherited from {src.parent / 'manifest.json'}: "
    assert notice + "provenance=True, source_label='Doc Guide'" in result.output.replace("\n", "")


def test_a_typed_label_beats_the_title(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture(monkeypatch)
    result = _convert(_staged(tmp_path), tmp_path / "out", "--source-label", "Typed")
    assert (captured["provenance"], captured["source_label"]) == (True, "Typed")
    assert "provenance=True" in result.output and "Doc Guide" not in result.output


def test_typed_no_provenance_takes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture(monkeypatch)
    result = _convert(_staged(tmp_path), tmp_path / "out", "--no-provenance")
    assert (captured["provenance"], captured["source_label"]) == (False, None)
    assert "manifest.json" not in result.output


def test_typed_provenance_still_takes_the_title(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _capture(monkeypatch)
    result = _convert(_staged(tmp_path), tmp_path / "out", "--provenance")
    assert (captured["provenance"], captured["source_label"]) == (True, "Doc Guide")
    assert "source_label='Doc Guide'" in result.output and "provenance=True" not in result.output


@pytest.mark.parametrize(
    "record",
    [{"resolved_flags": {"provenance": False}}, {"resolved_flags": {}}, "not json"],
    ids=["a record with provenance off", "a record of an ingest", "an unreadable record"],
)
def test_a_folder_with_a_record_takes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, record: object
) -> None:
    captured = _capture(monkeypatch)
    out = tmp_path / "out"
    out.mkdir()
    text = record if isinstance(record, str) else json.dumps(record)
    (out / ".pagespeak-run.json").write_text(text, encoding="utf-8")
    result = _convert(_staged(tmp_path), out)
    assert result.exit_code == 0, result.output
    assert captured["provenance"] in (None, False)
    assert captured["source_label"] is None
    assert "manifest.json" not in result.output


def test_no_inherit_takes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture(monkeypatch)
    result = _convert(_staged(tmp_path), tmp_path / "out", "--no-inherit")
    assert (captured["provenance"], captured["source_label"]) == (None, None)
    assert "manifest.json" not in result.output


@pytest.mark.parametrize(("preset", "label"), [("rag-default", "Doc Guide"), ("flat", None)])
def test_a_typed_preset_decides_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, preset: str, label: str | None
) -> None:
    """The title is taken only where the preset turns frontmatter on: a label alone turns it on."""
    captured = _capture(monkeypatch)
    result = _convert(_staged(tmp_path), tmp_path / "out", "--preset", preset)
    assert result.exit_code == 0, result.output
    assert (captured["provenance"], captured["source_label"]) == (None, label)
    assert "provenance=True" not in result.output


@pytest.mark.parametrize(
    "manifest",
    [
        None,
        {"title": "Doc Guide", "name": "a web app manifest"},
        "{not json",
        json.dumps(["pagespring_version"]),
        json.dumps("pagespring_version"),
    ],
    ids=["no manifest", "another tool's manifest", "not JSON", "a JSON list", "a JSON string"],
)
def test_a_manifest_that_is_not_pagesprings_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, manifest: object
) -> None:
    captured = _capture(monkeypatch)
    result = _convert(_staged(tmp_path, manifest), tmp_path / "out")
    assert result.exit_code == 0, result.output
    assert (captured["provenance"], captured["source_label"]) == (None, None)
    assert "defaults inherited" not in result.output


def test_an_unreadable_manifest_does_not_stop_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _capture(monkeypatch)
    src = _staged(tmp_path, None)
    (src.parent / "manifest.json").mkdir()
    result = _convert(src, tmp_path / "out")
    assert result.exit_code == 0, result.output
    assert (captured["provenance"], captured["source_label"]) == (None, None)
    (src.parent / "manifest.json").rmdir()
    (src.parent / "manifest.json").write_bytes(b"\xff\xfe\x00{")
    assert _convert(src, tmp_path / "out").exit_code == 0
    assert (captured["provenance"], captured["source_label"]) == (None, None)


@pytest.mark.parametrize("title", [None, "", "   ", 7, ["Doc Guide"]])
def test_without_a_usable_title_only_provenance_is_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, title: object
) -> None:
    captured = _capture(monkeypatch)
    manifest = {"pagespring_version": "0.9.0", "title": title}
    result = _convert(_staged(tmp_path, manifest), tmp_path / "out")
    assert (captured["provenance"], captured["source_label"]) == (True, None)
    assert "provenance=True" in result.output and "source_label" not in result.output


def test_a_manifest_without_a_title_key_seeds_provenance_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _capture(monkeypatch)
    _convert(_staged(tmp_path, {"pagespring_version": "0.1.0"}), tmp_path / "out")
    assert (captured["provenance"], captured["source_label"]) == (True, None)


def test_nothing_else_is_read_from_the_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither a stale `convert_recipe` nor any source tag reaches the run."""
    bare = _capture(monkeypatch)
    _convert(_staged(tmp_path / "bare", {"pagespring_version": "0.9.0"}), tmp_path / "bare-out")
    bare = dict(bare)
    recipe = {
        "split_sections": True,
        "nested_split": True,
        "cleanup": "aggressive",
        "pdf_backend": "marker",
        "source_type": "manual",
        "normalize_headings_mode": "llm_full",
    }
    manifest = {
        "pagespring_version": "0.9.0",
        "convert_recipe": recipe,
        "source_type": "manual",
        "kind": "markdown",
        "slug": "doc-slug",
        **recipe,
    }
    captured = _capture(monkeypatch)
    result = _convert(_staged(tmp_path / "full", manifest), tmp_path / "full-out")
    assert result.exit_code == 0, result.output
    assert captured.pop("output_dir") != bare.pop("output_dir")
    assert captured == bare
    assert captured["source_type"] is None and captured["source_label"] is None


def test_a_folder_given_as_input_takes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _capture(monkeypatch)
    out = tmp_path / "out"
    out.mkdir()
    (out / "doc.raw.md").write_text("# Doc\n", encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
    (tmp_path / "manifest.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
    result = runner.invoke(app, ["convert", str(out), "--no-diagrams"])
    assert result.exit_code == 0, result.output
    assert (captured["provenance"], captured["source_label"]) == (None, None)


def test_apply_manifest_defaults_echoes_one_line(tmp_path: Path) -> None:
    src = _staged(tmp_path)
    lines: list[str] = []
    seeded = apply_manifest_defaults(
        src,
        output_dir=tmp_path / "out",
        explicit=set(),
        provenance=False,
        preset=None,
        echo=lines.append,
    )
    assert seeded == {"provenance": True, "source_label": "Doc Guide"}
    assert lines == [
        f"defaults inherited from {src.parent / 'manifest.json'}: provenance=True, "
        "source_label='Doc Guide' (explicit flags win; --no-inherit for bare defaults)"
    ]


def test_the_title_reaches_the_master_and_a_section(tmp_path: Path) -> None:
    """The real pipeline: a staged markdown document, first conversion, split."""
    src, out = _staged(tmp_path), tmp_path / "out"
    result = _convert(src, out, "--split-sections")
    assert result.exit_code == 0, result.output
    master = (out / "doc.md").read_text(encoding="utf-8")
    assert master.startswith("---\n") and 'source_label: "Doc Guide"' in master.split("---")[1]
    assert "source_type" not in master.split("---")[1]
    section = next(p for p in (out / "sections").rglob("*.md") if p.name != "INDEX.md")
    assert 'source_label: "Doc Guide"' in section.read_text(encoding="utf-8").split("---")[1]
    record = json.loads((out / ".pagespeak-run.json").read_text(encoding="utf-8"))
    assert record["resolved_flags"]["provenance"] is True
    assert record["resolved_flags"]["source_label"] == "Doc Guide"

    rerun = _convert(src, out)
    assert rerun.exit_code == 0, rerun.output
    assert "manifest.json" not in rerun.output
    assert (out / "doc.md").read_text(encoding="utf-8") == master


# --- generated inputs: the expected result is known from how each case is built ---

_VALID = {
    "schema_version": 9,
    "pagespring_version": "0.24.0",
    "source_url": "https://example.com/docs",
    "pattern": "docs_probe",
    "slug": "doc",
    "kind": "markdown",
    "title": "Doc Guide",
    "deliverable": "doc.md",
    "pages": [{"url": "https://example.com/docs/a", "sha256": "0" * 64}],
    "convert_recipe": {"split_sections": True, "source_type": "manual"},
}
_ODD_VALUES: tuple[object, ...] = (
    None, True, False, 0, -1, 2.5, "", " ", "x", "\n", "a\tb", "💿 ü", "]](x)", "---",
    [], [1], ["t"], {}, {"title": "nested"}, "9" * 400,
)  # fmt: skip
_TITLES: tuple[tuple[object, str], ...] = (
    ("Doc Guide", "Doc Guide"), ("  Padded \n", "Padded"), ("ü 手册 💿", "ü 手册 💿"),
    ('a: "b" \\ ]](c) | d', 'a: "b" \\ ]](c) | d'), ("---", "---"), ("0", "0"),
    ("", ""), ("   ", ""), ("\n\t", ""), (None, ""), (0, ""), (1, ""), (True, ""),
    (2.5, ""), ([], ""), (["Doc Guide"], ""), ({"title": "x"}, ""),
)  # fmt: skip
_NOT_PAGESPRINGS: tuple[bytes, ...] = (
    b"", b"{", b"null", b"true", b"7", b'"pagespring_version"', b'["pagespring_version"]',
    b'{"title": "T"}', b'{"Pagespring_Version": "1", "title": "T"}', b"\xff\xfe\x00",
    b'{"pagespring_version": "1", "title": "T"', b"[" * 100_000,
)  # fmt: skip
_PRESETS = {"rag-default": True, "flat": False, "textbook": False, "archival": False, "qti": False}
_KINDS = ("absent", "folder", "junk", "valid", "valid", "valid", "valid", "valid")


def _generated_case(rng: Any, folder: Path) -> tuple[dict[str, Any], dict[str, object]]:
    """Write one case's files; return the call's keyword arguments and the expected defaults."""
    src, out = folder / "doc.md", folder / "out"
    src.write_text("# Doc\n", encoding="utf-8")
    out.mkdir()
    manifest_path = folder / "manifest.json"
    kind = rng.choice(_KINDS)
    label = ""
    if kind == "folder":
        manifest_path.mkdir()
    elif kind == "junk":
        manifest_path.write_bytes(rng.choice(_NOT_PAGESPRINGS))
    elif kind == "valid":
        manifest = dict(_VALID)
        for key in rng.sample(
            sorted(set(_VALID) - {"pagespring_version", "title"}), rng.randrange(4)
        ):
            if rng.random() < 0.3:
                del manifest[key]
            else:
                manifest[key] = rng.choice(_ODD_VALUES)
        manifest["pagespring_version"] = rng.choice((*_ODD_VALUES, "0.9.0"))
        if rng.random() < 0.15:
            del manifest["title"]
        else:
            usable = [t for t in _TITLES if t[1]]
            manifest["title"], label = rng.choice(usable if rng.random() < 0.4 else _TITLES)
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    record = rng.choice(("none",) * 6 + ("readable", "junk"))
    if record != "none":
        text = "{" if record == "junk" else json.dumps({"resolved_flags": {"provenance": False}})
        (out / ".pagespeak-run.json").write_text(text, encoding="utf-8")
    explicit = {
        name
        for name in ("provenance", "source_label", "preset", "source_type", "cleanup")
        if rng.random() < 0.25
    }
    typed_provenance = rng.random() < 0.5
    preset = rng.choice((None, *_PRESETS))
    as_input = rng.choice(("file",) * 6 + ("folder", "missing"))
    input_path = {"file": src, "folder": folder, "missing": folder / "nope.md"}[as_input]

    expected: dict[str, object] = {}
    if kind == "valid" and record == "none" and as_input == "file":
        if "provenance" in explicit:
            frontmatter_on = typed_provenance
        elif "preset" in explicit and preset is not None:
            frontmatter_on = _PRESETS[preset]
        else:
            frontmatter_on = expected["provenance"] = True
        if frontmatter_on and label and "source_label" not in explicit:
            expected["source_label"] = label
    kwargs = {
        "output_dir": out,
        "explicit": explicit,
        "provenance": typed_provenance,
        "preset": preset,
    }
    return {"input_path": input_path, **kwargs}, expected


def test_generated_manifests_seed_exactly_what_their_construction_says(tmp_path: Path) -> None:
    import random
    from collections import Counter

    rng = random.Random(27)
    seen: Counter[str] = Counter()
    for i in range(12_000):
        folder = tmp_path / str(i)
        folder.mkdir()
        kwargs, expected = _generated_case(rng, folder)
        lines: list[str] = []
        got = apply_manifest_defaults(kwargs.pop("input_path"), **kwargs, echo=lines.append)
        assert got == expected, (i, kwargs, sorted(p.name for p in folder.iterdir()))
        assert len(lines) == (1 if expected else 0)
        seen["+".join(sorted(expected)) or "nothing"] += 1
    minimum = {
        "nothing": 5000,
        "provenance": 1200,
        "provenance+source_label": 700,
        "source_label": 150,
    }
    assert all(seen[kind] >= least for kind, least in minimum.items()), seen


@pytest.mark.parametrize("title", [t for t, label in _TITLES if label])
def test_a_seeded_title_survives_the_pipeline_as_written(tmp_path: Path, title: str) -> None:
    src, out = _staged(tmp_path, {"pagespring_version": "0.9.0", "title": title}), tmp_path / "out"
    result = _convert(src, out, "--split-sections")
    assert result.exit_code == 0, result.output
    for page in [out / "doc.md", *(p for p in (out / "sections").rglob("*.md"))]:
        text = page.read_text(encoding="utf-8")
        if page.name == "INDEX.md" and not text.startswith("---\n"):
            continue
        block = text.split("\n---\n")[0]
        labels = [ln for ln in block.splitlines() if ln.startswith("source_label: ")]
        assert [json.loads(ln.split(": ", 1)[1]) for ln in labels] == [title.strip()], page
