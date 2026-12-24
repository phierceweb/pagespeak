"""Small pictures for the caption and picture checks, and captions saved for them."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from pagespeak.models._models import Diagram
from pagespeak.services._diagrams import (
    alt_text_by_basename,
    gather_diagrams,
    inject_diagrams,
)
from pagespeak.services._vision_backends import VisionBackend


def picture(path: Path, shape: int) -> Path:
    """A picture whose perceptual hash differs with `shape`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("L", (64, 64), 255)
    draw = ImageDraw.Draw(img)
    if shape == 0:
        draw.rectangle((4, 4, 30, 60), fill=0)
    elif shape == 1:
        draw.ellipse((10, 10, 60, 40), fill=0)
    else:
        draw.polygon([(0, 63), (63, 63), (32, 0)], fill=0)
    img.save(path)
    return path


def drawing(path: Path, radius: int = 4) -> Path:
    """An SVG, which has no perceptual hash; its bytes differ with `radius`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    svg = f"<svg xmlns='http://www.w3.org/2000/svg'><circle r='{radius}'/></svg>"
    path.write_text(svg, encoding="utf-8")
    return path


class _Captioner:
    def __init__(self, caption: str) -> None:
        self._caption = caption

    def analyze(
        self, image_path: Path, *, phash: str | None = None, original_alt: str | None = None
    ) -> Diagram:
        return Diagram(image_path=image_path, caption=self._caption, mermaid=None)


class NoAnswer:
    """A model whose every call fails."""

    def analyze(
        self, image_path: Path, *, phash: str | None = None, original_alt: str | None = None
    ) -> Diagram:
        raise RuntimeError("no answer")


def caption_with(backend: VisionBackend, root: Path, markdown: str, image: Path) -> str:
    """`markdown` after a vision pass on `image`, its captions saved under `root`."""
    found = gather_diagrams(
        [image],
        backend=backend,
        backend_name="claude_code",
        cache_dir=root / ".vision-cache",
        alt_by_basename=alt_text_by_basename(markdown),
    )
    return inject_diagrams(markdown, found)


def save_caption(root: Path, image: Path, caption: str = "A caption.") -> None:
    """Run the vision pass on `image` with a stub model, saving under `root`."""
    caption_with(_Captioner(caption), root, "", image)
