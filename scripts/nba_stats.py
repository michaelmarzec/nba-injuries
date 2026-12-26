"""Retry helpers for stats.nba.com, which often times out from CI runners."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

NBA_TIMEOUT = 60


def nba_call(fn: Callable[[], T], *, attempts: int = 4, delay: float = 2.0) -> T:
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:
            last = e
            if i == attempts - 1:
                break
            wait = delay * (i + 1)
            print(f"  NBA stats retry {i + 1}/{attempts - 1} after {e} (sleep {wait:.0f}s)")
            time.sleep(wait)
    assert last is not None
    raise last
