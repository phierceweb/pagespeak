"""Find the PDF a converted document was made from, by the rules in docs/repair-tables.md
("Finding the source PDF")."""

from __future__ import annotations

import glob
import os
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pw_core.pipeline.run_record import file_sha256

from pagespeak.services._provenance import _identity_from_record
from pagespeak.services._run_record import read_run_record
from pagespeak.services._staging import staged_sources

_SOURCE_MATCH_MIN = 0.6  # fraction of out-dir tokens a PDF must share to auto-match


def _name_tokens(name: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", name.lower()))


def _exact_pdf(stem: str, in_dir: Path) -> Path | None:
    name = unicodedata.normalize("NFC", f"{stem}.pdf")
    try:
        entries = sorted(os.listdir(in_dir))
    except OSError:
        return None
    for entry in entries:  # exists() would also match another letter case
        if unicodedata.normalize("NFC", entry) == name and (in_dir / entry).is_file():
            return in_dir / entry
    return None


def find_source_pdf(stem: str, in_dir: Path = Path("conversions/in")) -> Path | None:
    """`<stem>.pdf` directly in `in_dir` (letter case exact, either Unicode form, a link
    counts), else the PDF under `in_dir` whose name shares the most of the stem's words."""
    direct = _exact_pdf(stem, in_dir)
    if direct is not None:
        return direct
    if not in_dir.exists():
        return None
    want = _name_tokens(stem)
    if not want:
        return None
    # rglob does not descend a symlinked directory, so a bundle-staged PDF is
    # invisible to it; staged_sources resolves each bundle to its deliverable.
    candidates = {p for p in in_dir.rglob("*.pdf") if p.is_file()}
    candidates |= {p for p in staged_sources(in_dir) if p.suffix.lower() == ".pdf"}
    best: Path | None = None
    best_score = 0.0
    for p in sorted(candidates):
        score = len(want & _name_tokens(p.stem)) / len(want)
        if score > best_score:
            best, best_score = p, score
    return best if best_score >= _SOURCE_MATCH_MIN else None


@dataclass(frozen=True)
class SourcePdf:
    """The source PDF found for a converted document, or why none was."""

    path: Path | None
    reason: str  # "" when path is set


def recorded_source(record: Mapping[str, Any] | None) -> tuple[str | None, str | None]:
    """The source's file name and SHA-256 on record, as docs/repair-tables.md defines them;
    either may be None."""
    record = record or {}
    identity = record.get("source_identity")
    if isinstance(identity, dict) and isinstance(identity.get("file"), str):
        sha = identity.get("sha256")
        return identity["file"], sha if isinstance(sha, str) else None
    name = record.get("input")
    if not isinstance(name, str):
        return None, None
    rebuilt = _identity_from_record(
        {k: record[k] for k in ("input", "input_sha256") if k in record}
    )
    return Path(name).name, (rebuilt or {}).get("sha256")


def recorded_source_of(folder: Path) -> tuple[str | None, str | None]:
    """`recorded_source` of the folder's run record; one that cannot be read names nothing."""
    try:
        return recorded_source(read_run_record(folder))
    except (ValueError, RecursionError):
        return None, None


def readable_sha256(path: Path) -> str | None:
    """A plain file's SHA-256; None for anything else, or when it cannot be read."""
    try:
        return file_sha256(path) if path.is_file() else None
    except OSError:
        return None


def _named(name: str, in_dir: Path) -> list[Path]:
    if not in_dir.is_dir():
        return []
    found = {p for p in in_dir.rglob(glob.escape(name), case_sensitive=True) if p.is_file()}
    found |= {p for p in staged_sources(in_dir) if p.name == name}
    return sorted(found)


def _confirmed(candidates: list[Path], sha256: str, in_dir: Path) -> SourcePdf:
    digests = [readable_sha256(p) for p in candidates]
    for path, digest in zip(candidates, digests, strict=True):
        if digest == sha256:
            return SourcePdf(path, "")
    first = candidates[0].name
    if digests[0] is None:
        return SourcePdf(None, f"could not read {first} under {in_dir}")
    return SourcePdf(
        None, f"{first} under {in_dir} is not the file that was converted (SHA-256 differs)"
    )


def locate_source_pdf(
    stem: str, in_dir: Path, *, name: str | None, sha256: str | None
) -> SourcePdf:
    """The PDF a document was converted from, by the rules in docs/repair-tables.md
    ("Finding the source PDF"), or None and the reason."""
    if name is not None:
        name = Path(name).name
        if not name.lower().endswith(".pdf") and not name.endswith(".raw.md"):
            return SourcePdf(None, f"the source is {Path(name).suffix or name}, not a PDF")
        if name.lower().endswith(".pdf") and (candidates := _named(name, in_dir)):
            if sha256 is None:
                return SourcePdf(candidates[0], "")
            return _confirmed(candidates, sha256, in_dir)
    pick = find_source_pdf(stem, in_dir)
    if pick is None:
        return SourcePdf(None, f"no source PDF found under {in_dir}")
    if sha256 is not None:
        return _confirmed([pick], sha256, in_dir)
    if pick == _exact_pdf(stem, in_dir):
        return SourcePdf(pick, "")
    return SourcePdf(None, f"no SHA-256 on record to confirm {pick.name} under {in_dir}")
