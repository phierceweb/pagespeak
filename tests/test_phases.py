"""1:1 mirror of `orchestrators/_phases.py` — exercises the concrete
phases (and their `_load_input` checkpoint hydration) end-to-end via
`to_markdown` single-phase / `start` / `stop_after`. Dir-mode, offline
(no backend, no diagrams) so the pipeline is deterministic.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pagespeak import to_markdown

RAW = "# Doc Title\n\nIntro para.\n\n## A Section\n\nBody of A.\n\n## B Section\n\nBody of B.\n"


def _seed(tmp_path: Path) -> Path:
    """A dir-mode output dir with just a raw.md checkpoint."""
    (tmp_path / "doc.raw.md").write_text(RAW, encoding="utf-8")
    return tmp_path


def test_stop_after_cleanup_writes_cleaned_not_normalized(tmp_path: Path) -> None:
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False, stop_after="cleanup")
    assert (d / "doc.cleaned.md").exists()
    assert not (d / "doc.normalized.md").exists()


def test_stop_after_normalize_writes_through_normalized_only(tmp_path: Path) -> None:
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False, stop_after="normalize")
    assert (d / "doc.cleaned.md").exists()
    assert (d / "doc.normalized.md").exists()
    assert not (d / "doc.repaired.md").exists()  # repair is after normalize
    assert not (d / "doc.visioned.md").exists()


def test_stop_after_repair_writes_repaired_not_structured(tmp_path: Path) -> None:
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False, stop_after="repair")
    assert (d / "doc.normalized.md").exists()
    assert (d / "doc.repaired.md").exists()  # repair's own checkpoint
    assert not (d / "doc.structured.md").exists()
    assert not (d / "doc.visioned.md").exists()


def test_stop_after_structure_writes_structured_not_visioned(tmp_path: Path) -> None:
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False, stop_after="structure")
    assert (d / "doc.repaired.md").exists()
    assert (d / "doc.structured.md").exists()  # structure's own checkpoint
    assert not (d / "doc.visioned.md").exists()


def test_no_stop_after_runs_full_pipeline(tmp_path: Path) -> None:
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False)
    assert (d / "doc.cleaned.md").exists()
    assert (d / "doc.normalized.md").exists()
    assert (d / "doc.repaired.md").exists()
    assert (d / "doc.structured.md").exists()
    assert (d / "doc.visioned.md").exists()


def test_start_at_vision_loads_structured_checkpoint(tmp_path: Path) -> None:
    """Run through structure first (stop_after=structure), then start a
    fresh call at `vision`: it must hydrate from structured.md (vision's
    input checkpoint since the structure phase landed) and still produce
    its visioned output."""
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False, stop_after="structure")
    structured = (d / "doc.structured.md").read_text(encoding="utf-8")
    (d / "doc.visioned.md").unlink(missing_ok=True)

    res = to_markdown(d, output_dir=d, diagrams=False, start="vision")
    assert (d / "doc.visioned.md").exists()
    # vision ran on the structured checkpoint content
    assert res.markdown  # non-empty
    # structured.md is the input; vision (no diagrams) shouldn't rewrite it
    assert (d / "doc.structured.md").read_text(encoding="utf-8") == structured


def test_vision_phase_feeds_source_alt_to_gather(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The vision phase must extract each figure's existing alt text from the
    structured checkpoint and pass it to gather_diagrams (the alt-aware
    prompt's input)."""
    import pagespeak.services._diagrams as diag_mod

    d = _seed(tmp_path)  # doc.raw.md → stem detection
    (d / "doc.structured.md").write_text(
        "# Doc\n\n![Original source alt for pic](images/pic.webp)\n",
        encoding="utf-8",
    )
    # do_vision requires images present under out/images/ (gather is faked,
    # so the bytes don't matter — only that the glob finds the file).
    (d / "images").mkdir()
    (d / "images" / "pic.webp").write_bytes(b"not-a-real-image")
    captured: dict[str, object] = {}

    def _fake_gather(images: object, **kwargs: object) -> dict:
        captured["alt_by_basename"] = kwargs.get("alt_by_basename")
        return {}

    monkeypatch.setattr(diag_mod, "gather_diagrams", _fake_gather)
    to_markdown(d, output_dir=d, diagrams=True, start="vision", stop_after="vision")
    assert captured["alt_by_basename"] == {"pic.webp": "Original source alt for pic"}


def _gathered_images(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **kwargs: object) -> list:
    """Names the vision phase hands gather_diagrams for a text that references one
    of two pictures in images/."""
    import pagespeak.services._diagrams as diag_mod

    d = _seed(tmp_path)
    (d / "doc.structured.md").write_text("# Doc\n\n![A chart](images/in.png)\n", encoding="utf-8")
    (d / "images").mkdir()
    for name in ("in.png", "removed.png", ".DS_Store"):
        (d / "images" / name).write_bytes(b"x")
    (d / "images" / "sub").mkdir()  # vision sends files at the top of images/ only
    captured: list = []
    monkeypatch.setattr(
        diag_mod, "gather_diagrams", lambda images, **_: (captured.extend(images), {})[1]
    )
    to_markdown(d, output_dir=d, diagrams=True, start="vision", stop_after="vision", **kwargs)
    return sorted(p.name for p in captured)


def test_vision_captions_only_pictures_the_text_references(tmp_path, monkeypatch, caplog) -> None:
    caplog.set_level("INFO")
    assert _gathered_images(tmp_path, monkeypatch) == ["in.png"]
    assert "vision_unreferenced_skipped count=1" in caplog.text


def test_vision_matches_an_encoded_ref_to_its_file(tmp_path, monkeypatch) -> None:
    import pagespeak.services._diagrams as diag_mod

    d = _seed(tmp_path)
    (d / "doc.structured.md").write_text("![A chart](images/my%20shot.png?v=1)\n", encoding="utf-8")
    (d / "images").mkdir()
    (d / "images" / "my shot.png").write_bytes(b"x")
    captured: list = []
    monkeypatch.setattr(
        diag_mod, "gather_diagrams", lambda images, **_: (captured.extend(images), {})[1]
    )
    to_markdown(d, output_dir=d, diagrams=True, start="vision", stop_after="vision")
    assert [p.name for p in captured] == ["my shot.png"]
    assert "![A chart](images/my%20shot.png?v=1)" in (d / "doc.visioned.md").read_text()


def test_vision_all_images_captions_every_picture(tmp_path, monkeypatch) -> None:
    names = _gathered_images(tmp_path, monkeypatch, vision_all_images=True)
    assert names == ["in.png", "removed.png"]


def test_vision_phase_degrades_missing_image_ref(tmp_path: Path) -> None:
    """VisionPhase degrades an image ref whose local target is missing on disk
    into an italic caption — even with diagrams OFF — so a broken
    `![alt](missing)` link becomes the RAG-usable alt text in the checkpoint
    (and thus the master + split sections). No `images/missing.webp` on disk."""
    d = _seed(tmp_path)  # doc.raw.md → stem detection
    (d / "doc.structured.md").write_text(
        "# Doc\n\n![a chart of the missing figure](images/missing.webp)\n",
        encoding="utf-8",
    )
    to_markdown(d, output_dir=d, diagrams=False, start="vision", stop_after="vision")
    visioned = (d / "doc.visioned.md").read_text(encoding="utf-8")
    assert "![a chart of the missing figure]" not in visioned  # broken ref gone
    assert "_a chart of the missing figure_" in visioned  # degraded to a caption


def test_single_phase_start_equals_stop(tmp_path: Path) -> None:
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False, stop_after="cleanup")
    cleaned_before = (d / "doc.cleaned.md").read_text(encoding="utf-8")
    # Re-run ONLY cleanup: start==stop=="cleanup".
    to_markdown(d, output_dir=d, diagrams=False, start="cleanup", stop_after="cleanup")
    assert (d / "doc.cleaned.md").read_text(encoding="utf-8") == cleaned_before
    # downstream still absent — single phase didn't run them
    assert not (d / "doc.normalized.md").exists()


def test_unknown_stop_after_stage_raises(tmp_path: Path) -> None:
    d = _seed(tmp_path)
    with pytest.raises(ValueError):
        to_markdown(d, output_dir=d, diagrams=False, stop_after="bogus")


def test_stop_after_vision_writes_visioned_checkpoint(tmp_path: Path) -> None:
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False, stop_after="vision")
    assert (d / "doc.normalized.md").exists()
    assert (d / "doc.visioned.md").exists()  # vision's own checkpoint
    assert not (d / "sections").exists()  # split did not run


def test_from_split_reads_visioned_checkpoint(tmp_path: Path) -> None:
    """`--from split` must hydrate from visioned.md (vision's own
    checkpoint). Prove it with a sentinel: overwrite visioned.md, start
    at split, the sentinel must reach the output."""
    d = _seed(tmp_path)
    to_markdown(d, output_dir=d, diagrams=False, stop_after="vision")
    (d / "doc.visioned.md").write_text(
        "# Doc\n\n# 1. Alpha\n\n"
        "ALPHA-SENTINEL body long enough to clear the min-body filter here.\n\n"
        "# 2. Beta\n\nbeta section body also long enough to be kept as a file.\n",
        encoding="utf-8",
    )
    to_markdown(
        d, output_dir=d, diagrams=False, start="split", split_sections=True, min_body_chars=0
    )
    sections = d / "sections"
    assert sections.exists()
    blob = "\n".join(p.read_text(encoding="utf-8") for p in sections.rglob("*.md"))
    assert "ALPHA-SENTINEL" in blob  # split consumed visioned.md


def test_from_cleanup_reruns_not_resumes(tmp_path: Path) -> None:
    """`--from cleanup` must RE-RUN cleanup, not silently reuse a cached
    `cleaned.md`. The resume-from-cleaned shortcut exists for the normal
    full run; when cleanup is the EXPLICIT start phase, reusing the cache
    makes per-stage iteration (the whole point of `--from`) a no-op."""
    d = _seed(tmp_path)
    # First run produces a real cleaned.md + run.json.
    to_markdown(d, output_dir=d, diagrams=False, stop_after="cleanup")
    # Simulate a stale cached cleaned.md — e.g. left over from before a
    # cleanup-code change the dev is now trying to test.
    sentinel = "# STALE CACHED CONTENT CLEANUP WOULD NEVER PRODUCE\n"
    (d / "doc.cleaned.md").write_text(sentinel, encoding="utf-8")
    # Re-run ONLY cleanup. It must regenerate cleaned.md from raw.md.
    to_markdown(d, output_dir=d, diagrams=False, start="cleanup", stop_after="cleanup")
    cleaned = (d / "doc.cleaned.md").read_text(encoding="utf-8")
    assert "STALE CACHED CONTENT" not in cleaned, "cleanup resumed the stale cache"
    assert "Doc Title" in cleaned  # real content, re-derived from raw.md


# --- cleanup localizes remote images for markdown/dir-mode sources ----------

_PNG = b"\x89PNG\r\n\x1a\n" + b"body"


class _FakeFetcher:
    def __init__(self, responses: dict[str, bytes]) -> None:
        self._r = responses

    def get_bytes(self, url: str, *, timeout_s: float = 0.0) -> tuple[str, bytes]:
        return url, self._r[url]


def test_cleanup_localizes_remote_images_for_markdown_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A markdown/dir-mode source skips ingest (where HTML's image download
    lives), so its remote image refs are still remote at cleanup. Cleanup must
    pull them local + retarget so the vision pass can see them."""
    monkeypatch.delenv("PAGESPEAK_DOWNLOAD_REMOTE_IMAGES", raising=False)
    md = "# Doc\n\n![fig](https://cdn.x.com/images/a.png)\n\n## Sec\n\nBody.\n"
    (tmp_path / "doc.raw.md").write_text(md, encoding="utf-8")
    monkeypatch.setattr(
        "pagespeak.backends._remote_images._make_fetcher",
        lambda: _FakeFetcher({"https://cdn.x.com/images/a.png": _PNG}),
    )

    to_markdown(tmp_path, output_dir=tmp_path, diagrams=False, stop_after="cleanup")

    cleaned = (tmp_path / "doc.cleaned.md").read_text(encoding="utf-8")
    assert "](images/a.png)" in cleaned  # retargeted to local
    assert "https://" not in cleaned  # remote ref gone
    assert (tmp_path / "images" / "a.png").read_bytes() == _PNG


def test_cleanup_image_download_respects_disable_toggle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PAGESPEAK_DOWNLOAD_REMOTE_IMAGES", "0")
    md = "# Doc\n\n![fig](https://cdn.x.com/images/a.png)\n"
    (tmp_path / "doc.raw.md").write_text(md, encoding="utf-8")

    to_markdown(tmp_path, output_dir=tmp_path, diagrams=False, stop_after="cleanup")

    cleaned = (tmp_path / "doc.cleaned.md").read_text(encoding="utf-8")
    assert "](https://cdn.x.com/images/a.png)" in cleaned  # left remote
    assert not (tmp_path / "images").exists()


def test_orchestrators_write_documents_atomically() -> None:
    """A plain write interrupted mid-way leaves a truncated checkpoint that the
    mtime-based resume accepts as valid, shipping part of the document at exit 0."""
    import re

    root = Path(__file__).resolve().parents[1] / "src" / "pagespeak" / "orchestrators"
    offenders = [
        f"{path.name}:{lineno}"
        for path in sorted(root.glob("*.py"))
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if re.search(r"\.write_text\(", line)
    ]
    assert not offenders, f"use pw_foundation.utils.io.atomic_write_text: {offenders}"


def test_a_rerun_resuming_from_raw_sends_vision_only_top_level_files(tmp_path, monkeypatch) -> None:
    import pagespeak.services._diagrams as diag_mod

    src = tmp_path / "page.md"
    src.write_text("# Doc\n\n![A chart](images/in.png)\n", encoding="utf-8")
    out = tmp_path / "out"
    to_markdown(src, output_dir=out, diagrams=False)
    (out / "images").mkdir(exist_ok=True)
    (out / "images" / "in.png").write_bytes(b"x")
    (out / "images" / ".DS_Store").write_bytes(b"x")
    (out / "images" / "sub").mkdir()
    captured: list = []
    monkeypatch.setattr(
        diag_mod, "gather_diagrams", lambda images, **_: (captured.extend(images), {})[1]
    )
    to_markdown(src, output_dir=out, diagrams=True, vision_all_images=True)
    assert [p.name for p in captured] == ["in.png"]


def test_normalize_keeps_an_html_documents_heading_levels(tmp_path: Path) -> None:
    src = tmp_path / "motion.html"
    src.write_text(
        "<html><body><h1>Motion Book</h1><p>Intro.</p>"
        "<h2>2 Forces</h2><p>Forces body.</p><h3>2.1 Push</h3><p>Push body.</p>"
        "<h2>3 Motion</h2><p>Motion body.</p><h3>3.1 Speed</h3><p>Speed body.</p>"
        "<h3>3.2 Velocity</h3><p>Velocity body.</p></body></html>",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    to_markdown(
        src,
        output_dir=out,
        diagrams=False,
        normalize_headings=True,
        split_sections=True,
        nested_split=True,
    )
    assert "### 2.1 Push" in (out / "motion.normalized.md").read_text(encoding="utf-8")
    assert (out / "sections" / "motion-book" / "2-forces" / "2-1-push.md").is_file()


def test_normalize_phase_hands_the_run_settings_to_normalize_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def record(markdown: str, **kwargs: object) -> str:
        seen.update(kwargs, markdown=markdown)
        return markdown

    monkeypatch.setattr("pagespeak.services._normalize_step.normalize_document", record)
    src = tmp_path / "motion.html"
    src.write_text(
        "<html><body><h1>Motion</h1><p>Intro.</p><h2>Forces</h2><p>Body.</p></body></html>",
        encoding="utf-8",
    )
    out = tmp_path / "out"

    to_markdown(
        src,
        output_dir=out,
        diagrams=False,
        stop_after="normalize",
        normalize_headings=True,
        normalize_headings_mode="llm_dehead",
        normalize_headings_model="a-model",
        pdf_backend="docling",
        heading_hierarchy=True,
    )

    assert seen.pop("markdown") == (out / "motion.cleaned.md").read_text(encoding="utf-8")
    seen["src"], seen["out"] = Path(str(seen["src"])).resolve(), Path(str(seen["out"])).resolve()
    assert seen == {
        "mode": "llm_dehead",
        "src": src.resolve(),
        "out": out.resolve(),
        "pdf_backend": "docling",
        "heading_hierarchy": True,
        "model": "a-model",
        "authored_in_memory": True,
    }


def test_resumed_normalize_reads_the_authored_claim_from_the_marker(tmp_path: Path) -> None:
    src = tmp_path / "motion.html"
    src.write_text(
        "<html><body><h1>Motion Book</h1><p>Intro.</p>"
        "<h2>2 Forces</h2><p>Forces body.</p><h3>2.1 Push</h3><p>Push body.</p>"
        "<h2>3 Motion</h2><p>Motion body.</p><h3>3.1 Speed</h3><p>Speed body.</p>"
        "<h3>3.2 Velocity</h3><p>Velocity body.</p></body></html>",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    to_markdown(src, output_dir=out, diagrams=False)
    to_markdown(out, output_dir=out, diagrams=False, start="normalize", normalize_headings=True)
    assert "### 2.1 Push" in (out / "motion.normalized.md").read_text(encoding="utf-8")
