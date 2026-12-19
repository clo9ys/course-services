import asyncio
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Protocol


class IdempotencyUnavailableError(Exception):
    pass


@dataclass(frozen=True)
class StoredResponse:
    fingerprint: str
    status: int
    headers: list[tuple[bytes, bytes]]
    body: bytes


class IdempotencyStore(Protocol):
    def lock(self, key: str) -> AbstractAsyncContextManager[None]: ...

    async def get(self, key: str) -> StoredResponse | None: ...

    async def save(self, key: str, response: StoredResponse) -> None: ...


class InMemoryIdempotencyStore:
    def __init__(
        self, ttl_seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._responses: dict[str, tuple[float, StoredResponse]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._waiters: dict[str, int] = {}

    @asynccontextmanager
    async def lock(self, key: str) -> AsyncGenerator[None]:
        lock = self._locks.setdefault(key, asyncio.Lock())
        self._waiters[key] = self._waiters.get(key, 0) + 1
        try:
            async with lock:
                yield
        finally:
            self._waiters[key] -= 1
            if self._waiters[key] == 0:
                del self._waiters[key]
                del self._locks[key]

    async def get(self, key: str) -> StoredResponse | None:
        expires_at, response = self._responses.get(key, (0.0, None))
        if response is not None and expires_at <= self._clock():
            del self._responses[key]
            return None
        return response

    async def save(self, key: str, response: StoredResponse) -> None:
        self._responses[key] = (self._clock() + self._ttl, response)
