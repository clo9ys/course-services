import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    retry_after: int


class RateLimiter(Protocol):
    async def hit(
        self, key: str, limit: int, window_seconds: int
    ) -> RateLimitResult: ...


def build_result(count: int, limit: int, window: int, now: float) -> RateLimitResult:
    return RateLimitResult(
        allowed=count <= limit,
        limit=limit,
        remaining=max(0, limit - count),
        retry_after=max(1, math.ceil(window - now % window)),
    )


class InMemoryRateLimiter:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._counters: dict[str, tuple[int, int]] = {}

    async def hit(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        now = self._clock()
        window = int(now // window_seconds)
        saved_window, count = self._counters.get(key, (window, 0))
        count = count + 1 if saved_window == window else 1
        self._counters[key] = (window, count)
        return build_result(count, limit, window_seconds, now)
