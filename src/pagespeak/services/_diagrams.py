"""Vision diagram extraction: the per-pass orchestration.

The vision backends — the three `analyze(image) -> Diagram` LLM clients, the
`VisionBackend` protocol, the `build_backend` factory, and the response →
`Diagram` parsing — live in `_vision_backends.py`; the markdown-injection
half (`inject_diagrams`, `alt_text_by_basename`) lives in
`_vision_inject.py`. This module owns the per-pass orchestration
(`gather_diagrams`, concurrency, cache-miss detection) and the
`enrich_with_diagrams` wrapper. Backend + injection names are re-exported
below.
"""

from __future__ import annotations

import contextvars
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from pw_foundation.log import get_logger
from pw_foundation.utils.env import resolve_int

from ..models._models import Diagram, IngestResult
from ._vision_backends import (
    CLAUDE_CODE_TIMEOUT_S_DEFAULT as CLAUDE_CODE_TIMEOUT_S_DEFAULT,
)
from ._vision_backends import (
    AnthropicVisionBackend as AnthropicVisionBackend,
)
from ._vision_backends import (
    ClaudeCodeVisionBackend as ClaudeCodeVisionBackend,
)
from ._vision_backends import (
    OpenRouterVisionBackend as OpenRouterVisionBackend,
)
from ._vision_backends import (
    VisionBackend as VisionBackend,
)
from ._vision_backends import (
    VisionBackendName as VisionBackendName,
)
from ._vision_backends import (
    _claude_code_timeout_s as _claude_code_timeout_s,
)
from ._vision_backends import (
    _media_type as _media_type,
)
from ._vision_backends import (
    build_backend as build_backend,
)
from ._vision_inject import (
    _escape_alt as _escape_alt,
)
from ._vision_inject import (
    _inject_diagrams as _inject_diagrams,
)
from ._vision_inject import (
    alt_text_by_basename as alt_text_by_basename,
)
from ._vision_inject import (
    inject_diagrams as inject_diagrams,
)
from ._vision_parse import (
    VisionParseError as VisionParseError,
)
from ._vision_parse import (
    _build_diagram as _build_diagram,
)
from ._vision_parse import (
    _failure_caption as _failure_caption,
)
from ._vision_parse import (
    _normalize_parsed as _normalize_parsed,
)
from ._vision_parse import (
    _parse_response as _parse_response,
)

logger = get_logger(__name__)

DEFAULT_VISION_CONCURRENCY = 6
_CONCURRENCY_ENV_VAR = "PAGESPEAK_VISION_CONCURRENCY"


def _resolve_concurrency(concurrency: int | None) -> int:
    """Pick the per-image worker pool size. Explicit arg > env var > default 6.

    Empty / non-numeric env var values fall back to the default with a
    structured `env_var_malformed` warning (via `pw_foundation.utils.env`) so
    a typo doesn't accidentally serialize the pass. Result is clamped to
    `>= 1` so an explicit `0` / negative arg doesn't deadlock the pool.
    """
    n: int = resolve_int(concurrency, _CONCURRENCY_ENV_VAR, default=DEFAULT_VISION_CONCURRENCY)
    return max(1, n)


# --- Top-level orchestrator (backend-agnostic) ---------------------------


def _process_one_image(
    image_path: Path,
    *,
    backend: VisionBackend | None,
    backend_name: VisionBackendName,
    model: str | None,
    cache_dir: Path | None,
    cache_only: bool = False,
    original_alt: str = "",
) -> tuple[Diagram | None, bool, bool, bool, str | None]:
    """Caption key → cache lookup → backend call (on miss) → cache write.

    Pure per-image work — no shared state, safe to run concurrently across
    a thread pool. Returns `(diagram, was_cache_hit, was_backend_failure,
    was_skipped, cached_model)` so the orchestrator can keep hits/misses/
    failures/skipped counters without re-doing work. `cached_model` is a
    hit's recorded provenance model (None otherwise), aggregated into the
    model-mismatch warning. `diagram` is None for a cache-only skip:
    no handoff entry, so inject leaves the ref's authored alt untouched.
    """
    # The key first: it names the saved caption and tags the call's `llm_runs` row.
    cache_path: Path | None = None
    cache_key: str | None = None
    try:
        from ..utils._caption_key import caption_key

        cache_key = caption_key(image_path)
    except Exception as e:  # pragma: no cover — defensive
        logger.warning("vision_phash_compute_failed path=%s error=%s", image_path, e)
        cache_key = None

    if cache_dir is not None and cache_key is not None:
        try:
            from . import _vision_cache as vcache

            cache_path = cache_dir / f"{cache_key}.json"
            hit = vcache.load(cache_path)
            if hit is not None:
                diagram = vcache.diagram_from_cache(hit, image_path)
                return diagram, True, False, False, hit.get("model")
        except Exception as e:
            # Cache lookup failure is never fatal; fall through to live call.
            logger.warning("vision_cache_lookup_failed path=%s error=%s", image_path, e)
            cache_path = None

    if cache_only:
        # A miss is skipped, never sent to the model, and yields no diagram: the
        # figure keeps its authored alt (a skip placeholder must never ship).
        return None, False, False, True, None

    assert backend is not None  # built by `gather_diagrams` unless cache_only
    try:
        diagram = backend.analyze(image_path, phash=cache_key, original_alt=original_alt)
    except Exception as e:
        # A failed call or an unparseable reply is not cached, so a re-run tries again.
        event = (
            "vision_response_unparseable"
            if isinstance(e, VisionParseError)
            else "diagram_extraction_failed"
        )
        logger.warning("%s path=%s error=%s", event, image_path, e)
        return (
            Diagram(
                image_path=image_path,
                caption=_failure_caption(image_path, original_alt),
                mermaid=None,
            ),
            False,  # not a hit
            True,  # failed
            False,  # not skipped
            None,  # no cached model
        )

    if cache_path is not None:
        try:
            from . import _vision_cache as vcache

            vcache.write(
                cache_path,
                diagram=diagram,
                backend=backend_name,
                model=model,
                phash=cache_key,
                source_paths=[image_path.name],
            )
        except Exception as e:
            logger.warning("vision_cache_write_failed path=%s error=%s", cache_path, e)

    return diagram, False, False, False, None


def _any_cache_miss(
    images: list[Path],
    *,
    cache_dir: Path | None,
) -> bool:
    """True if any image would need a live backend call, i.e. is not already
    in the caption cache (whichever backend wrote it). Stops at the first miss."""
    if cache_dir is None:
        return True  # no cache → every image is a live call
    from ..utils._caption_key import caption_key
    from . import _vision_cache as vcache

    for image_path in images:
        try:
            key = caption_key(image_path)
        except Exception:
            return True  # no key → can't confirm a hit → treat as work
        if vcache.load(cache_dir / f"{key}.json") is None:
            return True
    return False


def referenced_images(images: list[Path], alt_by_basename: dict[str, str]) -> list[Path]:
    """The images a ref in the text points at (`alt_text_by_basename` keys); logs the rest."""
    kept = [p for p in images if p.name in alt_by_basename]
    if len(kept) < len(images):
        logger.info("vision_unreferenced_skipped count=%d", len(images) - len(kept))
    return kept


def gather_diagrams(
    images: list[Path],
    *,
    backend: VisionBackend | None = None,
    backend_name: VisionBackendName | None = None,
    model: str | None = None,
    cache_dir: Path | None = None,
    concurrency: int | None = None,
    cache_only: bool = False,
    alt_by_basename: dict[str, str] | None = None,
) -> dict[str, Diagram]:
    """Pure side-file producer for the vision pass. Calls the backend on
    every image (or hits the caption cache), writes sidecars, returns
    a `{basename: Diagram}` map. Does NOT mutate any markdown.

    Pair with `inject_diagrams()` to rewrite a markdown stream with the
    gathered captions + Mermaid blocks. The dict is the only handoff
    between gather and inject.

    `cache_dir`, if given, is used as a per-image checkpoint store:
    each successful call writes `<cache_dir>/<caption_key>.json`, content-keyed
    so the same image rasterized at two paths still hits one entry —
    regardless of backend/model (`_vision_cache.load()` never gates on
    them). A model switch served from cache is surfaced by one aggregate
    `vision_cache_model_mismatch` warning, log-only.

    `concurrency` controls the per-image worker pool. None resolves to
    `$PAGESPEAK_VISION_CONCURRENCY` then `DEFAULT_VISION_CONCURRENCY=6`.
    """
    if not images:
        return {}

    # None means `resolve_backend` decides. Resolved before `backend`
    # so the name is there for the cache record even with an injected backend.
    if backend_name is None:
        from .._agent_runtime import resolve_backend as _resolve

        backend_name = _resolve("vision")
    # Cache-only makes no call, so it needs nothing a backend needs to start.
    if backend is None and not cache_only:
        backend = build_backend(backend_name, model=model)

    # Auth preflight (a backend that has one) only when a call will be made: a
    # fully cached pass must not fail on a missing or invalid key.
    preflight = getattr(backend, "preflight_check", None)
    if callable(preflight) and not cache_only and _any_cache_miss(images, cache_dir=cache_dir):
        preflight()

    alt_map = alt_by_basename or {}
    workers = _resolve_concurrency(concurrency)
    total = len(images)
    by_basename: dict[str, Diagram] = {}
    cache_hits = 0
    cache_misses = 0
    backend_failures = 0
    skipped_basenames: list[str] = []
    hit_models: dict[str | None, int] = {}

    log_every = max(10, total // 20)

    # A fresh context copy per submit keeps pw-core's ContextVar recording window
    # visible to the workers; one Context can't be entered concurrently.
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {
            ex.submit(
                contextvars.copy_context().run,
                _process_one_image,
                image_path,
                backend=backend,
                backend_name=backend_name,
                model=model,
                cache_dir=cache_dir,
                cache_only=cache_only,
                original_alt=alt_map.get(image_path.name, ""),
            ): image_path
            for image_path in images
        }
        for completed_count, future in enumerate(as_completed(futures), start=1):
            image_path = futures[future]
            try:
                diagram, hit, failed, skipped, cached_model = future.result()
            except Exception as e:
                # Only a bug in the worker lands here: `_process_one_image`
                # turns backend failures into a placeholder Diagram itself.
                logger.warning("vision_worker_crashed path=%s error=%s", image_path, e)
                diagram = Diagram(
                    image_path=image_path,
                    caption=_failure_caption(image_path, alt_map.get(image_path.name, "")),
                    mermaid=None,
                )
                hit = False
                failed = True
                skipped = False
                cached_model = None
            if diagram is not None:
                by_basename[diagram.image_path.name] = diagram
            if skipped:
                skipped_basenames.append(image_path.name)
            if hit:
                cache_hits += 1
                hit_models[cached_model] = hit_models.get(cached_model, 0) + 1
            else:
                cache_misses += 1
            if failed:
                backend_failures += 1
            if completed_count % log_every == 0 or completed_count == total:
                logger.info(
                    "vision_progress completed=%d/%d hits=%d misses=%d failures=%d workers=%d",
                    completed_count,
                    total,
                    cache_hits,
                    cache_misses,
                    backend_failures,
                    workers,
                )

    if cache_only and skipped_basenames:
        logger.warning(
            "vision_cache_only_skipped count=%d images=%s — not in .vision-cache/, "
            "left without a description. Re-run this document WITHOUT "
            "--vision-cache-only to describe them.",
            len(skipped_basenames),
            ", ".join(sorted(skipped_basenames)),
        )

    if cache_dir is not None:
        logger.info(
            "vision_cache_stats hits=%d misses=%d total=%d",
            cache_hits,
            cache_misses,
            cache_hits + cache_misses,
        )
        from . import _vision_cache as vcache

        vcache.warn_on_model_mismatch(hit_models, active_model=model)

    # One summary line per run: INFO at 0 failures, ERROR at 25% or more so a
    # near-total failure stands out from the per-image WARNINGs.
    if backend_failures and total:
        rate = backend_failures / total
        emit = logger.error if rate >= 0.25 else logger.warning
        emit(
            "vision_failure_summary failures=%d/%d rate=%.1f%% workers=%d",
            backend_failures,
            total,
            rate * 100,
            workers,
        )
    elif total:
        logger.info(
            "vision_failure_summary failures=0/%d rate=0.0%% workers=%d",
            total,
            workers,
        )

    return by_basename


def enrich_with_diagrams(
    result: IngestResult,
    *,
    backend: VisionBackend | None = None,
    backend_name: VisionBackendName = "anthropic",
    model: str | None = None,
    cache_dir: Path | None = None,
    concurrency: int | None = None,
) -> IngestResult:
    """Backward-compat wrapper: gather diagrams, inject them into
    `result.markdown`, populate `result.diagrams`. New code should
    prefer the gather + inject pair so vision can run concurrently
    with other side-file producers.
    """
    if not result.images:
        return result

    by_basename = gather_diagrams(
        result.images,
        backend=backend,
        backend_name=backend_name,
        model=model,
        cache_dir=cache_dir,
        concurrency=concurrency,
        alt_by_basename=alt_text_by_basename(result.markdown),
    )
    diagrams = sorted(by_basename.values(), key=lambda d: d.image_path.name)
    result.markdown = inject_diagrams(result.markdown, by_basename)
    result.diagrams = diagrams
    return result
