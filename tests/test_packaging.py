"""Package-data drift guard.

Non-`.py` files under `src/` reach an installed user only if a
`[tool.setuptools.package-data]` glob matches them. Nothing else catches a
miss: the suite imports from the source tree where every asset exists, and
`twine check` inspects metadata, not payload. So an asset added without a
matching glob passes every gate and fails at runtime for installed users
only.

Both checks resolve the declared globs against the real tree, the same way
setuptools does.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SRC = _ROOT / "src"
_PKG = _SRC / "pagespeak"

_PYPROJECT = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
_PACKAGE_DATA: dict[str, list[str]] = _PYPROJECT["tool"]["setuptools"]["package-data"]
_EXTRAS: dict[str, list[str]] = _PYPROJECT["project"]["optional-dependencies"]


def _base_dir(package: str) -> Path:
    return _SRC / package.replace(".", "/")


def _declared() -> set[Path]:
    """Every file the package-data globs actually resolve to."""
    return {
        path.resolve()
        for package, globs in _PACKAGE_DATA.items()
        for glob in globs
        for path in _base_dir(package).glob(glob)
        if path.is_file()
    }


def _runtime_assets() -> set[Path]:
    """Every shippable non-`.py` file in the package (`src/*.egg-info` is local build metadata)."""
    return {
        path.resolve()
        for path in _PKG.rglob("*")
        if path.is_file()
        and path.suffix != ".py"
        and not path.name.startswith(".")
        and "__pycache__" not in path.parts
    }


def test_every_runtime_asset_is_declared() -> None:
    """No non-`.py` file under `src/` is missing from package-data."""
    missing = sorted(p.relative_to(_ROOT).as_posix() for p in _runtime_assets() - _declared())
    assert not missing, (
        "these files ship in the repo but not in the wheel — add a matching glob to "
        "[tool.setuptools.package-data] in pyproject.toml:\n  " + "\n  ".join(missing)
    )


def test_no_package_data_glob_is_dead() -> None:
    """Every declared glob still matches something (catches a moved asset)."""
    dead = sorted(
        f"{package} = {glob!r}"
        for package, globs in _PACKAGE_DATA.items()
        for glob in globs
        if not any(p.is_file() for p in _base_dir(package).glob(glob))
    )
    assert not dead, "package-data globs matching no file:\n  " + "\n  ".join(dead)


def _packages(extra: str) -> set[str]:
    return {re.split(r"[<>=!~\[ ]", requirement, maxsplit=1)[0] for requirement in _EXTRAS[extra]}


def test_the_pdf_extra_installs_the_default_reader() -> None:
    assert _packages("pdf") == {"docling", "pypdfium2"}
    assert _EXTRAS["pdf-docling"] == _EXTRAS["pdf"]


def test_marker_has_its_own_extra() -> None:
    assert _packages("pdf-marker") == {"marker-pdf", "rapidfuzz", "pdftext", "pypdfium2"}


def test_setup_all_installs_every_extra() -> None:
    setup = (_ROOT / "bin" / "setup").read_text(encoding="utf-8")
    all_line = next(line for line in setup.splitlines() if line.strip().startswith('EXTRAS="dev,'))
    assert set(all_line.strip().removeprefix('EXTRAS="').rstrip('"').split(",")) == set(_EXTRAS)


def test_setup_pdf_flags_pick_the_reader_extras() -> None:
    setup = (_ROOT / "bin" / "setup").read_text(encoding="utf-8")
    picks = dict(
        re.findall(r'^    (--[a-z-]+)\)\n      EXTRAS="\$EXTRAS,([a-z-]+)"', setup, re.MULTILINE)
    )
    assert (picks["--pdf"], picks["--marker"], picks["--docling"]) == (
        "pdf",
        "pdf-marker",
        "pdf-docling",
    )
