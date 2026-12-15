"""Tests for `orchestrators/_dispatch_setup.prepare_output_dir`.

The output-dir preflight owns the two destructive steps in the pipeline —
cache invalidation and the auto-baseline that is the only copy taken before
it — so their ORDER is the contract, not an implementation detail.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pagespeak.orchestrators._dispatch_setup import prepare_output_dir


def _converted_dir(base: Path, *, version: str) -> Path:
    """An output dir shaped like a finished `--split-sections` conversion."""
    for name in ("doc.raw.md", "doc.cleaned.md", "doc.structured.md", "doc.md", "INDEX.md"):
        (base / name).write_text("x", encoding="utf-8")
    sections = base / "sections"
    sections.mkdir()
    (sections / "01-intro.md").write_text("# intro", encoding="utf-8")
    (base / ".pagespeak-run.json").write_text(
        json.dumps({"version": version, "input": "doc.pdf"}), encoding="utf-8"
    )
    return base


def test_baseline_is_taken_before_invalidation_deletes_sections(tmp_path: Path) -> None:
    """The auto-baseline exists to preserve the previous version's output across
    a destructive re-run. Invalidating first removes `sections/`, and pw-core
    skips a snapshot whose sections are gone — so the one run that needs the
    backup is exactly the run that never gets one."""
    import pagespeak

    out = _converted_dir(tmp_path, version="0.0.1-previous")
    assert pagespeak.__version__ != "0.0.1-previous"

    prepare_output_dir(
        out,
        None,
        qti_mode=False,
        rerun_from="cleanup",
        cross_refs="keep",
        cross_refs_was_default=False,
        allow_partial_ingest=False,
    )

    baselines = out / ".baselines"
    assert baselines.is_dir(), "no baseline taken before the destructive re-run"
    assert "0.0.1-previous" in [p.name for p in baselines.iterdir()]
    # …and the invalidation still happened.
    assert not (out / "sections").exists()


def test_no_baseline_when_the_version_is_unchanged(tmp_path: Path) -> None:
    """Snapshotting early must not start snapshotting on every ordinary re-run."""
    import pagespeak

    out = _converted_dir(tmp_path, version=pagespeak.__version__)
    prepare_output_dir(
        out,
        None,
        qti_mode=False,
        rerun_from="cleanup",
        cross_refs="keep",
        cross_refs_was_default=False,
        allow_partial_ingest=False,
    )
    assert not (out / ".baselines").exists()


def _listing(root: Path) -> dict[str, bytes | str]:
    return {
        str(p.relative_to(root)): "dir" if p.is_dir() else p.read_bytes()
        for p in sorted(root.rglob("*"))
    }


def test_rerun_from_ingest_on_an_output_folder_is_refused_before_anything_changes(
    tmp_path: Path,
) -> None:
    """An output folder holds no source, so re-reading one can only delete the
    checkpoints and then fail on the missing `raw.md`."""
    out = _converted_dir(tmp_path, version="0.0.1-previous")
    before = _listing(tmp_path)

    with pytest.raises(ValueError, match="pagespeak convert <document> -o <output folder>"):
        prepare_output_dir(
            out,
            None,
            qti_mode=False,
            rerun_from="ingest",
            cross_refs="keep",
            cross_refs_was_default=False,
            allow_partial_ingest=False,
        )

    assert _listing(tmp_path) == before


def test_unknown_rerun_stage_is_rejected_before_anything_is_touched(tmp_path: Path) -> None:
    out = _converted_dir(tmp_path, version="0.0.1-previous")
    try:
        prepare_output_dir(
            out,
            None,
            qti_mode=False,
            rerun_from="not-a-stage",
            cross_refs="keep",
            cross_refs_was_default=False,
            allow_partial_ingest=False,
        )
    except ValueError as exc:
        assert "unknown rerun_from stage" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("a bogus stage must raise")
    assert (out / "sections").exists(), "nothing may be deleted before the stage is validated"


def test_to_markdown_records_pdf_backend_kwargs(tmp_path: Path, monkeypatch) -> None:
    from pagespeak import to_markdown
    from pagespeak.backends import _pdf_dispatch
    from pagespeak.models._models import IngestResult
    from pagespeak.services._run_record import read_run_record

    monkeypatch.setattr(
        _pdf_dispatch,
        "convert",
        lambda *a, **k: IngestResult(markdown="# Doc\n", images=[], source_format="pdf"),
    )
    src = tmp_path / "doc.pdf"
    src.write_bytes(b"%PDF-fake")
    out = tmp_path / "out"
    kwargs = {"IgnoreTextProcessor_max_streak": 100000}

    to_markdown(src, output_dir=out, diagrams=False, pdf_backend_kwargs=kwargs)

    record = read_run_record(out)
    assert record is not None
    assert record["resolved_flags"]["pdf_backend_kwargs"] == kwargs
    assert record["ingest_flags"]["pdf_backend_kwargs"] == kwargs


def _rerun(src: Path, out: Path | None, stage: str) -> None:
    prepare_output_dir(
        src,
        out,
        qti_mode=False,
        rerun_from=stage,
        cross_refs="keep",
        cross_refs_was_default=False,
        allow_partial_ingest=False,
    )


def _checkpoint_folder(out: Path) -> Path:
    (out / "images").mkdir(parents=True)
    (out / "sections").mkdir()
    for name in ("doc.raw.md", "doc.cleaned.md", "images/keep.txt", "sections/keep.txt"):
        (out / name).write_text("x", encoding="utf-8")
    return out


def test_a_rerun_given_the_folder_s_own_raw_checkpoint_as_a_file_is_refused(tmp_path: Path) -> None:
    out = _checkpoint_folder(tmp_path / "out")
    before = _listing(out)

    with pytest.raises(ValueError) as refusal:
        _rerun(out / "doc.raw.md", out, "ingest")

    assert "'doc'" in str(refusal.value) and "'doc.raw'" in str(refusal.value)
    assert _listing(out) == before


def test_a_rerun_from_a_source_of_another_name_is_refused(tmp_path: Path) -> None:
    out = _checkpoint_folder(tmp_path / "out")
    src = tmp_path / "other.html"
    src.write_text("<p>x</p>", encoding="utf-8")
    before = _listing(out)

    with pytest.raises(ValueError, match="none named 'other'"):
        _rerun(src, out, "cleanup")

    assert _listing(out) == before


def test_a_rerun_of_the_folder_itself_still_runs(tmp_path: Path) -> None:
    out = _checkpoint_folder(tmp_path / "out")

    _rerun(out, None, "cleanup")

    assert (out / "doc.raw.md").exists() and not (out / "doc.cleaned.md").exists()


def test_a_rerun_from_the_source_the_folder_was_made_from_still_runs(tmp_path: Path) -> None:
    out = _checkpoint_folder(tmp_path / "out")
    src = tmp_path / "doc.html"
    src.write_text("<p>x</p>", encoding="utf-8")

    _rerun(src, out, "ingest")

    assert not (out / "doc.raw.md").exists() and not (out / "images").exists()
