from __future__ import annotations

from PIL import Image

from pagespeak.web._cost import (
    cache_miss_count,
    gate_decision,
    rerun_clears_vision_cache,
    vision_will_run,
)
from tests.fixtures.pictures import drawing, picture, save_caption


def test_cache_miss_count_unreadable_image_counts_as_miss(tmp_path):
    # A non-image file must NOT raise (caption_key raises on it) — it counts
    # as an uncached miss, the conservative direction. Guards the live gate
    # against a 500 on an unreadable extracted image.
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "bad.png").write_bytes(b"not an image")
    res = cache_miss_count(tmp_path)
    assert res == (1, 0, 1)


def test_cache_miss_count_oversized_picture_counts_as_miss(tmp_path, monkeypatch):
    picture(tmp_path / "images" / "huge.png", 0)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    assert cache_miss_count(tmp_path) == (1, 0, 1)


def test_vision_will_run_truth_table():
    assert vision_will_run(None, None, diagrams=True, cache_only=False) is True
    assert vision_will_run(None, None, diagrams=True, cache_only=True) is False
    assert vision_will_run(None, None, diagrams=False, cache_only=False) is False
    assert vision_will_run("ingest", "cleanup", diagrams=True, cache_only=False) is False
    assert vision_will_run("split", "split", diagrams=True, cache_only=False) is False
    assert vision_will_run("vision", "vision", diagrams=True, cache_only=False) is True


def test_cache_miss_count_none_when_no_images(tmp_path):
    assert cache_miss_count(tmp_path) is None


def test_cache_miss_count_counts(tmp_path, monkeypatch):
    import pagespeak.web._cost as cost

    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.png").write_bytes(b"a")
    (tmp_path / "images" / "b.png").write_bytes(b"b")
    cache = tmp_path / ".vision-cache"
    cache.mkdir()
    monkeypatch.setattr(cost, "caption_key", lambda p: p.stem)
    (cache / "a.json").write_text("{}", encoding="utf-8")

    res = cache_miss_count(tmp_path)
    assert res == (2, 1, 1)


def test_gate_decision_no_gate_when_vision_not_running():
    d = gate_decision(out_dir=None, will_run=False, backend="claude_code", confirmed=False)
    assert d.needs_confirm is False and d.blocked is False


def test_gate_decision_paid_unknown_is_blocked(tmp_path):
    d = gate_decision(out_dir=tmp_path, will_run=True, backend="openrouter", confirmed=False)
    assert d.blocked is True


def test_gate_decision_claude_code_unknown_needs_confirm(tmp_path):
    d = gate_decision(out_dir=tmp_path, will_run=True, backend="claude_code", confirmed=False)
    assert d.needs_confirm is True and d.blocked is False


def test_gate_decision_confirmed_passes(tmp_path):
    d = gate_decision(out_dir=tmp_path, will_run=True, backend="claude_code", confirmed=True)
    assert d.needs_confirm is False and d.blocked is False


def test_rerun_clears_vision_cache_only_for_the_vision_stage():
    """Only the named stage's own content-keyed cache is deleted by a re-run."""
    assert rerun_clears_vision_cache("vision") is True
    assert rerun_clears_vision_cache("ingest") is False
    assert rerun_clears_vision_cache(None) is False


def test_gate_counts_every_image_as_a_miss_when_the_run_clears_the_cache(tmp_path, monkeypatch):
    """`--rerun-from vision` deletes `.vision-cache/` before it runs; quoting the
    current hits as free understates the call count by exactly that many."""
    import pagespeak.web._cost as cost

    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.png").write_bytes(b"a")
    cache = tmp_path / ".vision-cache"
    cache.mkdir()
    (cache / "a.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cost, "caption_key", lambda p: p.stem)

    d = gate_decision(
        out_dir=tmp_path, will_run=True, backend="openrouter", confirmed=False, cache_cleared=True
    )
    assert (d.images, d.cached, d.misses) == (1, 0, 1)
    assert d.needs_confirm is True


def test_cache_miss_count_counts_every_file_vision_could_send(tmp_path):
    images = tmp_path / "images"
    svg = drawing(images / "drawing.svg")
    (images / "figure.tif").write_bytes(b"not decodable")
    (images / ".DS_Store").write_bytes(b"")
    assert cache_miss_count(tmp_path) == (2, 0, 2)
    save_caption(tmp_path, svg)
    assert cache_miss_count(tmp_path) == (2, 1, 1)


def test_gate_message_says_up_to(tmp_path, monkeypatch):
    import pagespeak.web._cost as cost

    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.png").write_bytes(b"a")
    monkeypatch.setattr(cost, "caption_key", lambda p: p.stem)
    d = gate_decision(out_dir=tmp_path, will_run=True, backend="claude_code", confirmed=False)
    assert d.message is not None
    assert "1 images · 0 cached · up to 1 live calls on claude_code" in d.message
    assert "→ up to 1 Max-quota calls ($0)" in d.message
