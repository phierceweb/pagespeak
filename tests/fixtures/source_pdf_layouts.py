"""Generated input folders and run records for the source-PDF lookup, with what
docs/repair-tables.md promises about them.

Truth comes only from what the generator wrote: the names and bytes of the files it made, the
folders and links it made, and the record it wrote. Nothing here asks pagespeak, or the file
system on pagespeak's behalf, which file is the source.
"""

from __future__ import annotations

import hashlib
import os
import random
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_TAGS = [b"A", b"B", b"C"]
DIGESTS = [hashlib.sha256(b"%PDF-1.4\n" + t).hexdigest() for t in _TAGS]
_PLACES = ["", "a/", "a/b/", ".hid/", "a b/", "B/", "[x]/"]
_STEMS = [
    "harbour-light",
    "exam-1",
    "a[1]",
    unicodedata.normalize("NFC", "café-notes"),
    unicodedata.normalize("NFD", "café-notes"),
]


def _folded(name: str) -> str:
    """A name as this disk compares it: any letter case, either Unicode form."""
    return unicodedata.normalize("NFC", name).lower()


def _other_form(name: str) -> str:
    nfd = unicodedata.normalize("NFD", name)
    return unicodedata.normalize("NFC", name) if nfd == name else nfd


@dataclass
class LookupCase:
    in_dir: Path
    stem: str
    record: dict[str, Any] | None = None
    name: str | None = None  # the source's file name the record holds, its folders left out
    sha256: str | None = None  # the source's SHA-256 the record holds
    real: dict[str, list[tuple[Path, bytes]]] = field(default_factory=dict)
    linked: dict[Path, bytes] = field(default_factory=dict)  # paths behind a folder link it made
    exact: Path | None = None  # a file named exactly `<stem>.pdf` directly in the input folder


def _bytes(tag: bytes) -> bytes:
    return b"%PDF-1.4\n" + tag


def _write(path: Path, tag: bytes) -> bool:
    """Write a PDF unless the name is taken (in a form this disk may fold onto it)."""
    if _taken(path.parent, path.name):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_bytes(tag))
    return True


def _real_file(case: LookupCase, path: Path, tag: bytes) -> None:
    if _write(path, tag):
        case.real.setdefault(path.name, []).append((path, _bytes(tag)))
        stem_pdf = unicodedata.normalize("NFC", f"{case.stem}.pdf")
        if path.parent == case.in_dir and unicodedata.normalize("NFC", path.name) == stem_pdf:
            case.exact = path  # the docs match `<stem>.pdf` in either Unicode form


def _taken(folder: Path, name: str) -> bool:
    return folder.exists() and any(_folded(p.name) == _folded(name) for p in folder.iterdir())


def _odd_stem_pdf(rng: random.Random, case: LookupCase, root: Path) -> None:
    """A `<stem>.pdf` that is not a file, or a file named so in another letter case."""
    s, top = case.stem, case.in_dir
    shapes = ["folder", "dangling", "loop", "cased", "link to file", "in a subfolder", "other form"]
    shape = rng.choice(shapes)
    name = f"{s}.pdf"
    if shape == "other form":
        _real_file(case, top / _other_form(name), rng.choice(_TAGS))
    elif shape == "cased":
        _real_file(
            case, top / rng.choice([f"{s.upper()}.pdf", f"{s}.PDF", f"{s.title()}.pdf"]), b"A"
        )
    elif shape == "in a subfolder":
        _real_file(case, top / rng.choice(["a/", "a/b/", ".hid/"]) / name, rng.choice(_TAGS))
    elif _taken(top, name):
        return
    elif shape == "folder":
        (top / name).mkdir()
        (top / name / "inner.pdf").write_bytes(_bytes(b"A"))
    elif shape == "dangling":
        os.symlink(root / "nowhere.pdf", top / name)
    elif shape == "loop":
        os.symlink(top / name, top / name)
    else:
        target = root / "up" / "loose" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        tag = rng.choice(_TAGS)
        target.write_bytes(_bytes(tag))
        os.symlink(target, top / name)
        case.real.setdefault(name, []).append((top / name, _bytes(tag)))
        case.exact = top / name


def _add_link(rng: random.Random, case: LookupCase, root: Path, k: int, names: list[str]) -> None:
    """A folder link; the paths behind it go in `linked`, which the docs make no promise about."""
    link_name = rng.choice([case.stem, "Guide", "link", ".dotlink", "bundle"])
    target = root / "up" / f"t{k}" / rng.choice([link_name, "elsewhere"])
    files = rng.choice(
        [
            [f"{link_name}.pdf", "manifest.json"],
            [rng.choice(names)],
            ["Guide.pdf", "Other.pdf"],
            ["Guide.pdf", "notes.md"],
            ["sub/Guide.pdf"],
            [f"{link_name}.html", f"{link_name}.pdf"],
            [f"{link_name}.txt", "manual.pdf"],
            [f"{link_name}.pdf", "Guide.pdf", "images/a.png"],
        ]
    )
    made = {}
    for f in files:
        (target / f).parent.mkdir(parents=True, exist_ok=True)
        made[f] = _bytes(rng.choice(_TAGS))
        (target / f).write_bytes(made[f])
    link = case.in_dir / rng.choice(["", "", "a/"]) / link_name
    if not _taken(link.parent, link.name):
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, link, target_is_directory=True)
        names.append(f"{link_name}.pdf")
        case.linked.update({link / f: b for f, b in made.items()})


NAME_KINDS = (
    "no record", "pdf made", "pdf not made", "pdf with folders", "stem pdf", "checkpoint",
    "checkpoint in capitals", "other checkpoint", "html", "no extension", "empty",
)  # fmt: skip
SHA_KINDS = ("none", "a digest", "zeros")


def _recorded_name(rng: random.Random, case: LookupCase, names: list[str], kind: str) -> str:
    s = case.stem
    return {
        "pdf made": rng.choice(names),
        "pdf not made": "elsewhere.pdf",
        "pdf with folders": "/elsewhere/a/" + rng.choice(names),
        "stem pdf": f"{s}.pdf",
        "checkpoint": f"{s}.raw.md",
        "checkpoint in capitals": f"{s}.RAW.MD",
        "other checkpoint": f"{s}.cleaned.md",
        "html": "doc.html",
        "no extension": "noext",
        "empty": "",
    }[kind]


RECORD_SHAPES = [
    "identity",
    "input",
    "checkpoint input",
    "identity sha without file",
    "identity file beside a pdf input",
    "identity sha not a string",
]


def _pdf(name: str) -> bool:
    return name.lower().endswith(".pdf")


def _record(
    rng: random.Random,
    case: LookupCase,
    names: list[str],
    name_kind: str,
    sha_kind: str,
    shape: str | None,
) -> None:
    s = case.stem
    if name_kind == "no record":
        return
    named = _recorded_name(rng, case, sorted(case.real) or names, name_kind)
    tag = rng.choice(_TAGS)
    sha = {"none": None, "a digest": DIGESTS[_TAGS.index(tag)], "zeros": "0" * 64}[sha_kind]
    if name_kind == "pdf made" and rng.random() < 0.5:  # a later copy, with the digest's bytes
        _real_file(case, case.in_dir / rng.choice(_PLACES) / "z" / named, tag)
    if name_kind == "pdf made" and rng.random() < 0.3:  # an earlier entry of that name, not a file
        odd = case.in_dir / "0" / named
        odd.parent.mkdir(exist_ok=True)
        odd_shape = rng.choice(["folder", "dangling", "loop"])
        if odd_shape == "folder":
            odd.mkdir()
        else:
            os.symlink(odd if odd_shape == "loop" else case.in_dir / "nowhere.pdf", odd)
    checkpoint = f"{s}.raw.md"
    stray = rng.choice(DIGESTS)  # a real file's bytes, in a place the docs say is not read
    pdf_input = rng.choice([n for n in names if _pdf(n)])
    shape = shape or rng.choice(RECORD_SHAPES)
    if shape == "identity":
        identity: dict[str, Any] = {"file": named, "source_id": s}
        if sha is not None:
            identity["sha256"] = sha
        case.record = {"source_identity": identity, "input": checkpoint}
        if rng.random() < 0.5:  # the checkpoint's own
            case.record["input_sha256"] = stray
        case.sha256 = sha
    elif shape == "input":
        case.record = {"input": named}
        if sha is not None:
            case.record["input_sha256"] = sha
            case.sha256 = None if named.endswith(".raw.md") else sha
    elif shape == "checkpoint input":
        named = checkpoint
        case.record = {"input": checkpoint, "input_sha256": sha or stray}
    elif shape == "identity sha without file":
        case.record = {"source_identity": {"source_id": s, "sha256": stray}, "input": named}
        if sha is not None:
            case.record["input_sha256"] = sha
            case.sha256 = None if named.endswith(".raw.md") else sha
    elif shape == "identity file beside a pdf input":
        identity = {"file": named, "source_id": s}
        case.record = {
            "source_identity": identity,
            "input": pdf_input,
            "input_sha256": sha or stray,
        }
    else:
        odd_sha = rng.choice([7, ["x"], None, {"v": sha or stray}])
        identity = {"file": named, "source_id": s, "sha256": odd_sha}
        case.record = {
            "source_identity": identity,
            "input": pdf_input,
            "input_sha256": sha or stray,
        }
    case.name = named.rsplit("/", 1)[-1]


def build_case(
    rng: random.Random,
    root: Path,
    *,
    name_kind: str | None = None,
    sha_kind: str | None = None,
    stem_pdf: bool = False,
    shape: str | None = None,
) -> LookupCase:
    """A random input folder under `root`, and the run record a document might have: the kind of
    name and SHA-256 it holds, and the record's shape, as given, else drawn at random.
    `stem_pdf` puts a file named exactly `<stem>.pdf` directly in the input folder."""
    case = LookupCase(root / "in", rng.choice(_STEMS))
    case.in_dir.mkdir(parents=True)
    s = case.stem
    names = ["Exam 1.pdf", "Guide [1].pdf", "Guide.PDF", "Guide.pdf", "guide.pdf", f"{s}.pdf"]
    names += [f"{s}.PDF", "Harbour Light Guide.pdf", "Harbour Light.pdf", "Other.pdf"]
    names += [
        _other_form(f"{s}.pdf"),
        unicodedata.normalize("NFC", "Café Notes.pdf"),
        unicodedata.normalize("NFD", "Café Notes.pdf"),
    ]
    if stem_pdf:
        _real_file(case, case.in_dir / f"{s}.pdf", rng.choice(_TAGS))
    for _ in range(rng.randint(0, 5)):
        _real_file(case, case.in_dir / rng.choice(_PLACES) / rng.choice(names), rng.choice(_TAGS))
    if rng.random() < 0.3:
        _odd_stem_pdf(rng, case, root)
    if rng.random() < 0.1:
        folder = (
            case.in_dir / rng.choice(["a/", ""]) / rng.choice(["harbour light v2.pdf", "Guide.pdf"])
        )
        if not _taken(folder.parent, folder.name):
            folder.mkdir(parents=True)
    for k in range(rng.choice([0, 0, 1, 2])):
        _add_link(rng, case, root, k, names)
    for name in rng.sample(names, rng.choice([0, 0, 1, 2])):  # beside the input folder, never used
        (root / name).write_bytes(_bytes(rng.choice(_TAGS)))
    name_kind = name_kind or rng.choice(NAME_KINDS[:1] * 2 + NAME_KINDS)
    _record(rng, case, names, name_kind, sha_kind or rng.choice(SHA_KINDS), shape)
    return case


def _words(name: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", name.lower()))


def _kind(name: str | None) -> str:
    if name is None:
        return "none"
    if name.lower().endswith(".pdf"):
        return "pdf"
    return "checkpoint" if name.endswith(".raw.md") else "other"


def documented(case: LookupCase, got: Path | None) -> bool:
    """Whether `got` is what docs/repair-tables.md ("Finding the source PDF") allows."""
    kind = _kind(case.name)
    if kind == "other":
        return got is None
    made = {p: b for entries in case.real.values() for p, b in entries} | case.linked
    if got is not None and got not in made:
        return False
    same_name = [p for p in made if kind == "pdf" and p.name == case.name]
    named = case.real.get(case.name or "", []) if kind == "pdf" else []
    if case.sha256 is None:
        if named:  # which of several same-named files is used is not promised
            return got in same_name
        return got == case.exact or got in same_name
    if got is not None and hashlib.sha256(made[got]).hexdigest() != case.sha256:
        return False
    if named:
        if any(hashlib.sha256(b).hexdigest() == case.sha256 for _, b in named):
            return got in same_name
        return got is None or got in same_name
    return got is None or got in same_name or bool(_words(case.stem) & _words(got.stem))


_LOOKUP_RULE = (
    (
        "Without `--source`, `repair-tables` looks for the source PDF in `conversions/in/` and "
        "`audit --text-coverage` in its `--in-dir`; `verify` looks in its `--in-dir` when it does "
        "not use the PDF its source map names ([verify.md](verify.md)). Each goes by the source "
        "file name and SHA-256 recorded for the document: in its run record, or for `verify` with a "
        "source map, in the map. In a run record, they are the `file` and `sha256` strings of its "
        "`source_identity` when that holds a `file` string; when that `sha256` is missing or not a "
        "string, no SHA-256 is on record, whatever else the record holds. When the "
        "`source_identity` holds no `file` string, or there is none, the name is that of the "
        "record's `input`, and the SHA-256 on record is its `input_sha256` unless the `input` name "
        "ends in `.raw.md`, in lowercase: that checkpoint's `input_sha256` is its own and is not on "
        "record. A `sha256` in a `source_identity` that holds no `file` string is not read. "
        "`<stem>` is the document's name. The lookup promises this:"
    ),
    (
        "- It never uses a PDF whose bytes differ from the SHA-256 on record. Any other SHA-256 a "
        "record holds is not checked against the PDF."
    ),
    (
        "- It uses no PDF when the recorded name is that of another format: a name that ends "
        "neither in `.pdf`, in any letter case, nor in `.raw.md`, in lowercase. An empty name "
        "counts as another format."
    ),
    (
        "- For any other document with a SHA-256 on record, it uses only a PDF with those bytes. "
        "When the recorded name ends in `.pdf`, it looks for a file of that name, leaving "
        "out any folders recorded with it; when it finds no file of that name, or the recorded name "
        "is a `.raw.md` checkpoint, or no name is recorded, it picks a PDF by the words of the "
        "document's name. A file whose name is exactly the recorded name, its folders left out, "
        "with those bytes, in the input folder or a folder below it not reached through a link, is "
        "always found."
    ),
    (
        "- For any other document with no SHA-256 on record, it checks no bytes. When the recorded "
        "name ends in `.pdf`, it looks for a file of that name, leaving out any folders "
        "recorded with it, and uses one it finds; which one, when several share the name, is not "
        "promised. A file whose name is exactly the recorded name, its folders left out, in the "
        "input folder or a folder below it not reached through a link, is always found. When it "
        "finds no file of that name, or the recorded name is a `.raw.md` checkpoint, or no name is "
        "recorded, it uses only a file named `<stem>.pdf`, letter case included, directly "
        "in the input folder (a link to a file counts), and no PDF when there is none."
    ),
    (
        "- When it uses no PDF, `verify` gives the reason in the check rows marked `did not run`, "
        "`repair-tables` gives it and exits 1, and `audit --text-coverage` names the document under "
        "`no source PDF`. `repair-tables`, and `audit --text-coverage` given one document's folder, "
        "take `--source <pdf>`. `verify` has no `--source`: `verify --in-dir <the folder holding "
        "the PDF>` looks there by these same rules."
    ),
)

_CHANGELOG_LOOKUP = (
    "- **`verify`, `repair-tables` and `audit --text-coverage` take a document's source PDF "
    "from its run record** "
    "([docs/repair-tables.md](docs/repair-tables.md#finding-the-source-pdf) gives the rules). "
    "They could take a PDF whose name merely shared words with the document's, which can be "
    "another document's PDF. `repair-tables` changes nothing and exits 1 when the record "
    "confirms no PDF, and `audit --text-coverage` does not check a document that was not "
    "converted from a PDF. The source's SHA-256 is the `sha256` beside the file name in the "
    "record's `source_identity`, or, when that names no file, the `input_sha256` of its `input` "
    "unless that name ends in `.raw.md`, in lowercase: a checkpoint's `input_sha256` is the "
    "checkpoint's own and does not count. A document whose run record holds no SHA-256 of its "
    "source gets a file of the PDF name its record holds, unchecked, when there is one, and "
    "otherwise only `<stem>.pdf` directly in the input folder; for any other PDF, pass "
    "`--source` to `repair-tables` or `audit --text-coverage`, or run `verify --in-dir <the "
    "folder holding the PDF>`, which looks there by the same rules."
)
