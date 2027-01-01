"""Rate limits, kept in this process's memory.

Good for one API process, which is what version 1 runs. With N processes the real
limit is N times higher; move the counters to a shared store before scaling out.
"""

from __future__ import annotations

import math
import time
from collections import OrderedDict

from app.errors import AppError

_MAX_KEYS = 50_000


class RateLimiter:
    """Token buckets: a burst of up to `per_minute`, refilled evenly."""

    def __init__(self) -> None:
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()

    def check(self, key: str, per_minute: int) -> None:
        now = time.monotonic()
        tokens, last = self._buckets.pop(key, (float(per_minute), now))
        tokens = min(per_minute, tokens + (now - last) * per_minute / 60)
        if tokens < 1:
            self._buckets[key] = (tokens, now)
            wait = math.ceil((1 - tokens) * 60 / per_minute)
            raise AppError(
                429, "slow_down", "Too many requests. Wait a moment.", retry_after_s=wait
            )
        self._buckets[key] = (tokens - 1, now)
        if len(self._buckets) > _MAX_KEYS:
            self._buckets.popitem(last=False)
