import asyncio
import random
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import StrEnum


class CircuitOpenError(Exception):
    pass


class BulkheadFullError(Exception):
    pass


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int,
        reset_timeout: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._reset_timeout = reset_timeout
        self._clock = clock
        self._lock = asyncio.Lock()
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._opened_at = 0.0
        self._trial_in_progress = False

    @property
    def state(self) -> CircuitState:
        return self._state

    async def before_call(self) -> None:
        async with self._lock:
            if self._state is CircuitState.OPEN:
                if self._clock() - self._opened_at < self._reset_timeout:
                    raise CircuitOpenError("Circuit is open")
                self._state = CircuitState.HALF_OPEN
                self._trial_in_progress = False
            if self._state is CircuitState.HALF_OPEN:
                if self._trial_in_progress:
                    raise CircuitOpenError("Circuit is half-open, trial in progress")
                self._trial_in_progress = True

    async def record_success(self) -> None:
        async with self._lock:
            self._state = CircuitState.CLOSED
            self._failures = 0
            self._trial_in_progress = False

    async def record_failure(self) -> None:
        async with self._lock:
            self._failures += 1
            self._trial_in_progress = False
            if (
                self._state is CircuitState.HALF_OPEN
                or self._failures >= self._failure_threshold
            ):
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()


class Bulkhead:
    def __init__(self, max_concurrent: int, max_wait: float) -> None:
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._max_wait = max_wait

    @asynccontextmanager
    async def slot(self) -> AsyncGenerator[None]:
        try:
            async with asyncio.timeout(self._max_wait):
                await self._semaphore.acquire()
        except TimeoutError as exc:
            raise BulkheadFullError("Too many concurrent calls") from exc
        try:
            yield
        finally:
            self._semaphore.release()


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int
    backoff: float
    max_backoff: float

    def delay(self, attempt: int) -> float:
        ceiling = min(self.max_backoff, self.backoff * 2 ** (attempt - 1))
        return random.uniform(ceiling / 2, ceiling)
