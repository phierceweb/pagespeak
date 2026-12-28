"""Generated documents whose right outcome is known from how each one was built."""

from __future__ import annotations

import random
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pytest
from PIL import Image

from pagespeak.services import _decorations
from pagespeak.services._decorations import detect_and_strip_decorations

_CASES = 1500
_SIZES = [(40, 40), (199, 199), (200, 10), (10, 200), (376, 84), (900, 700)]
_ALTS = ["", "Wiring diagram", "the Edit menu", "7", "User-added image", "<file>"]
_NAMES_THE_PICTURE = {"Wiring diagram", "the Edit menu", "7"}
_LINES = {
    "alone": "{}",
    "sentence": "Tap {} to open the settings.",
    "row with words": "| {} | Opens the settings |",
    "row of pictures": "| {} | |",
}
_WITH_WORDS = {"sentence", "row with words"}


@dataclass(frozen=True)
class _File:
    path: Path
    size: tuple[int, int]


@dataclass(frozen=True)
class _Ref:
    file: _File
    copy: tuple[int, int, int]  # (family, member, hash): members of a family only look alike
    alt: str
    line: str

    @property
    def picture(self) -> tuple[int, int]:
        return self.copy[:2]


@pytest.fixture(scope="module")
def pool(tmp_path_factory) -> list[_File]:
    folder = tmp_path_factory.mktemp("pool")
    files = []
    for size in _SIZES:
        for i in range(32):
            path = folder / f"pic {size[0]}x{size[1]} {i}.png"
            Image.new("L", size).save(path)
            files.append(_File(path, size))
    return files


def _phash(family: int, member: int, copy: int) -> str:
    """Families 16+ bits apart, members of one 6 or 12, copies of a member 0, 2 or 4."""
    base = ("000000000", "fffffffff", "0f0f0f0f0", "f0f0f0f0f")[family]
    return f"{base}{(0, 0x3F, 0xFC0)[member]:05x}{(0, 3, 0xC)[copy % 3]:02x}"


def _build(rng: random.Random, pool: list[_File]) -> tuple:
    files = rng.sample(pool, len(pool))
    phashes: dict[str, str] = {}
    copies: Counter = Counter()
    same_hash: Counter = Counter()
    refs = []
    for family in range(rng.randint(1, 4)):
        for member in range(rng.randint(1, 3)):
            for copy in range(rng.choice([1, 2, 4, 5, 6, 16])):
                file = files.pop()
                phashes[file.path.name] = _phash(family, member, copy)
                copies[family, member] += 1
                same_hash[family, member, copy % 3] += 1
                for _ in range(rng.choice([0, 1, 1, 2, 9])):
                    alt = rng.choice(_ALTS).replace("<file>", file.path.name)
                    line = rng.choice(list(_LINES))
                    refs.append(_Ref(file, (family, member, copy % 3), alt, line))
    rng.shuffle(refs)
    return refs, phashes, copies, same_hash


def _outcome(ref: _Ref, *, copies, same_hash, uses, threshold, distance, max_uses, min_px) -> str:
    keeps = max_uses > 0 and uses[ref.picture] <= max_uses and max(ref.file.size) >= min_px
    if distance == 0 and same_hash[ref.copy] < threshold:
        return "picture"
    if copies[ref.picture] >= threshold:
        if ref.alt in _NAMES_THE_PICTURE and ref.line in _WITH_WORDS:
            return "text"
        return "picture" if keeps else "nothing"
    family = sum(n for (f, _), n in copies.items() if f == ref.picture[0])
    if distance == 12 and family >= threshold and not keeps:
        return "text" if ref.alt and ref.alt != ref.file.path.name else "picture"
    return "picture"


def test_every_ref_ends_as_its_construction_says(pool, monkeypatch) -> None:
    rng = random.Random(20261227)
    phashes: dict[str, str] = {}
    monkeypatch.setattr(_decorations, "compute_phash", lambda p: phashes[p.name])
    reached: Counter = Counter()
    for case in range(_CASES):
        refs, phashes, copies, same_hash = _build(rng, pool)
        rule = {
            "threshold": rng.choice([5, 5, 2]),
            "distance": rng.choice([None, 2, 12, 0]),
            "max_uses": rng.choice([50, 50, 10, 0]),
            "min_px": rng.choice([200, 200, 0, 377]),
        }
        monkeypatch.setenv("PAGESPEAK_DECORATION_KEEP_MAX_USES", str(rule["max_uses"]))
        monkeypatch.setenv("PAGESPEAK_DECORATION_KEEP_MIN_PX", str(rule["min_px"]))
        uses = Counter(ref.picture for ref in refs)
        before, after = [], []
        for ref in refs:
            url = ref.file.path.name.replace(" ", "%20") + rng.choice(["", "?v=1", "#top"])
            image = f"![{ref.alt}](images/{url})"
            outcome = _outcome(ref, copies=copies, same_hash=same_hash, uses=uses, **rule)
            left = {"picture": image, "text": f"_{ref.alt}_", "nothing": ""}[outcome]
            before.append(_LINES[ref.line].format(image))
            after.append(_LINES[ref.line].format(left))
            large = "large" if max(ref.file.size) >= rule["min_px"] else "small"
            repeated = "repeat" if copies[ref.picture] >= rule["threshold"] else "single"
            reached[repeated, large, outcome] += 1
        out = detect_and_strip_decorations(
            "\n\n".join(before),
            images=[f.path for f in pool if f.path.name in phashes],
            threshold=rule["threshold"],
            hamming_distance=rule["distance"],
        )
        assert out == re.sub(r"\n{3,}", "\n\n", "\n\n".join(after)), (case, rule)
    wanted = {("repeat", s, o) for s in ("large", "small") for o in ("text", "nothing")}
    wanted |= {("repeat", "large", "picture"), ("single", "small", "text")}
    assert all(reached[key] >= 500 for key in wanted), reached
