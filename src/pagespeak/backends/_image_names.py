"""On-disk names for downloaded pictures: the 200-byte cap."""

from __future__ import annotations

import hashlib
import re

# Under a disk's 255-byte name limit, with room for the atomic write's temp-file
# affixes (14 bytes) and an extension sniffed from the data (up to 5).
MAX_NAME_BYTES = 200

_EXTENSION_RE = re.compile(r"\.[A-Za-z0-9]{1,5}$")
_DIGEST_LEN = 10


def capped_name(name: str, url: str) -> str:
    """``name``, or when it is over ``MAX_NAME_BYTES`` its start, a digest of ``url``
    and its extension, so two URLs whose names share a long start keep their own files."""
    if len(name.encode()) <= MAX_NAME_BYTES:
        return name
    match = _EXTENSION_RE.search(name)
    ext = match.group() if match else ""
    tail = f"-{hashlib.sha256(url.encode()).hexdigest()[:_DIGEST_LEN]}{ext}"
    room = MAX_NAME_BYTES - len(tail)
    start = name.encode()[:room].decode(errors="ignore")
    return f"{start}{tail}"


__all__ = ["MAX_NAME_BYTES", "capped_name"]
