"""Named pipes for tests, and a call that fails the test where it would wait on one."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable

import pytest

with_pipes = pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes on this system")


def soon[T](call: Callable[[], T], *, seconds: float = 10) -> T:
    """What `call` returns or raises; fails the test if it has not ended in time."""
    got: list[T] = []
    raised: list[Exception] = []

    def run() -> None:
        try:
            got.append(call())
        except Exception as exc:  # raised again in the test's own thread
            raised.append(exc)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    if raised:
        raise raised[0]
    if not got:
        pytest.fail(f"still waiting after {seconds:g} seconds")
    return got[0]
