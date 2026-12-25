"""The text one use of a picture reads: the source's own name for it, then the saved caption.

A picture has one saved caption, and the name in it comes from one use; another use can call
the same picture something else. Where a small picture stands in a sentence under a name of
its own, that name goes first and any other name the caption opens or closes with goes.
See `docs/diagrams.md`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import cache
from pathlib import Path

from PIL import Image
from pw_foundation.utils.env import resolve_int

from ._image_refs import ImageRef, stands_in_a_sentence
from ._verify_captions import _SENTENCE_RE, describes_picture
from ._vision_parse import failure_in_caption

_ICON_MAX_PX_DEFAULT = 200
_ICON_MAX_PX_ENV_VAR = "PAGESPEAK_ICON_MAX_PX"

_MAX_NAME_WORDS = 12
_MAX_OPENING_WORDS = 9

_THING = (
    r"(?:button|icon|key|knob|menu|tool|control|symbol|indicator|pointer|arrow|slider|handle)s?"
)
_CAPS = r"(?:[A-Z0-9][\w'’&/+-]*\s+){1,5}?"
# Word's own alt text, in its new and its old wording
_STAMPS = ("ai-generated content may be incorrect", "description automatically generated")
_PICTURE_OF_RE = re.compile(
    r"(?:(?:an?|the)\s+)?(?:image|photo|photograph|picture|illustration|drawing|diagram)"
    r"\s+(?:of|showing)\b",
    re.IGNORECASE,
)
# Talk about the text the model was given, or that the picture does not look like it
_TALK_RE = re.compile(
    r"\b(?:source|existing|given|provided|original|supplied)\s+"
    r"(?:description|text|label|caption|title|alt|document)\b"
    r"|\bthat description\b"
    r"|\bthe\s+[\"“][^\"”]{1,80}[\"”]\s+(?:source\s+|existing\s+)?description\b"
    r"|\b(?:it|this|the (?:image|picture|icon|glyph|symbol))\s+"
    r"(?:does not|doesn't|do not|don't)\s+"
    r"(?:look like|match|appear to|resemble|show (?:a|an|the)\b)",
    re.IGNORECASE,
)
# "the Move button: …", "The minus button (…", "A Missing File icon, …"
_ARTICLE_NAME_RE = re.compile(
    rf"(?:[Tt]he\s|An?\s+(?=[A-Z]))[^:(,.;]{{1,60}}?\b{_THING}"
    r"(?:\s+in\s+the\s+[^:(,.;]{1,30}?)?(?=:\s|\s\(|,\s|\.?$)"
)
# "Wi-Fi icon: …", "Analog: …"
_COLON_NAME_RE = re.compile(rf"(?:[^:(,.;]{{1,60}}?\b{_THING}|[A-Z][\w-]*)(?=:\s)", re.IGNORECASE)
# "…, shown as the Mute button.", "… for the Change Image button."
_CLOSING_NAME_RE = re.compile(
    rf"(?:,\s*(?:shown|labeled|labelled|used|marked)\s+(?:as|for)\s+the\s+"
    rf"[A-Z0-9][\w'’&/+-]*\s+(?:[\w'’&/+-]+\s+){{0,4}}?{_THING}"
    rf"|(?:,\s*(?:(?:shown|labeled|labelled|used|marked)\s+)?(?:(?:as|for)\s+)?"
    rf"|\s+(?:shown\s+)?for\s+)"
    rf"the\s+{_CAPS}{_THING}(?:\s+or\s+(?:the\s+)?{_CAPS}{_THING})?)(?=\.?$)"
)


def is_name(text: str) -> bool:
    """Whether a source text is what the document calls the picture, not a filler, a code,
    a description or a finished text read again ("the Edit button: a gray pencil")."""
    text = text.strip()
    if ": " in text or any(stamp in text.casefold() for stamp in _STAMPS):
        return False
    if not describes_picture(text) or _PICTURE_OF_RE.match(text):
        return False
    count = len(text.split())
    return count <= _MAX_NAME_WORDS and not (count == 1 and (text.islower() or text.isupper()))


def named_text(source: str, caption: str) -> str:
    """`caption` under the name `source` gives the picture."""
    name = " ".join(source.split()).rstrip(".").rstrip()
    look = _without_talk(caption)
    if _opens_with(look, name):
        return look
    look = _CLOSING_NAME_RE.sub("", look)
    other = _own_name(look)
    rest = look[len(other) :]
    if not rest.strip(" .:,"):
        return name
    return name + rest if other else f"{name}: {look}"


def is_icon(picture: Path, max_px: int) -> bool:
    """Both sides at most `max_px`; False for a picture whose size cannot be read."""
    try:
        with Image.open(picture) as im:
            return max(im.size) <= max_px
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


def text_per_use(markdown: str) -> Callable[[ImageRef, Path, str], str]:
    """`(ref, picture file, saved caption)` → the text that use reads, for one pass over `markdown`."""
    max_px = resolve_int(None, _ICON_MAX_PX_ENV_VAR, default=_ICON_MAX_PX_DEFAULT)

    @cache
    def small(picture: Path) -> bool:
        return is_icon(picture, max_px)

    def text(ref: ImageRef, picture: Path, caption: str) -> str:
        if (
            max_px > 0
            and is_name(ref.alt)
            and failure_in_caption(caption) is None
            and stands_in_a_sentence(markdown, ref)
            and small(picture)
        ):
            return named_text(ref.alt, caption)
        return caption

    return text


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[^\W_]+", text.casefold()) if w not in {"a", "an", "the"}]


def _opens_with(text: str, name: str) -> bool:
    """Whether `text` starts with the words of `name`; "Wi-Fi", "WiFi" and "Wi Fi" are one word."""
    wanted, have = _words(name), _words(text)
    return any("".join(have[:k]) == "".join(wanted) for k in range(1, len(wanted) + 4))


def _without_talk(caption: str) -> str:
    kept = []
    for i, sentence in enumerate(_SENTENCE_RE.split(caption.strip())):
        talk = _TALK_RE.search(sentence)
        if talk is None:
            kept.append(sentence)
        elif i == 0:
            head = sentence[: talk.start()]
            cut = max(head.rfind(", "), head.rfind("; "))
            if cut > 0:
                kept.append(head[:cut] + ".")
    return " ".join(kept)


def _own_name(look: str) -> str:
    """The name the caption itself opens with, or ''."""
    for pattern in (_ARTICLE_NAME_RE, _COLON_NAME_RE):
        match = pattern.match(look)
        if match and len(match[0].split()) <= _MAX_OPENING_WORDS:
            return match[0]
    return ""


__all__ = ["is_icon", "is_name", "named_text", "text_per_use"]
