import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2 as httpx

from src.infrastructure.integrations.resilience import (
    Bulkhead,
    CircuitBreaker,
    RetryPolicy,
)

logger = logging.getLogger(__name__)

IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})
TOO_MANY_REQUESTS = 429


class UpstreamError(Exception):
    def __init__(
        self, reason: str, status_code: int | None = None, retryable: bool = True
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code
        self.retryable = retryable


class ResilientHttpClient:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        timeout: float,
        retry: RetryPolicy,
        breaker: CircuitBreaker,
        bulkhead: Bulkhead,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._client = client
        self._timeout = timeout
        self._retry = retry
        self._breaker = breaker
        self._bulkhead = bulkhead
        self._sleep = sleep

    async def request(
        self,
        method: str,
        url: str,
        *,
        retry_unsafe: bool = False,
        **kwargs: Any,
    ) -> httpx.Response:
        can_retry = retry_unsafe or method.upper() in IDEMPOTENT_METHODS
        async with self._bulkhead.slot():
            attempt = 1
            while True:
                await self._breaker.before_call()
                try:
                    response = await self._send(method, url, **kwargs)
                except UpstreamError as exc:
                    if exc.retryable:
                        await self._breaker.record_failure()
                    else:
                        await self._breaker.record_success()
                    if (
                        not (exc.retryable and can_retry)
                        or attempt >= self._retry.attempts
                    ):
                        raise
                    delay = self._retry.delay(attempt)
                    logger.info(
                        "%s %s failed (%s), retry %d in %.2fs",
                        method,
                        url,
                        exc.reason,
                        attempt,
                        delay,
                    )
                    await self._sleep(delay)
                    attempt += 1
                else:
                    await self._breaker.record_success()
                    return response

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            async with asyncio.timeout(self._timeout):
                response = await self._client.request(method, url, **kwargs)
                await response.aread()
        except TimeoutError as exc:
            raise UpstreamError("timeout") from exc
        except httpx.TimeoutException as exc:
            raise UpstreamError("timeout") from exc
        except httpx.TransportError as exc:
            raise UpstreamError(f"transport error: {type(exc).__name__}") from exc
        if response.status_code >= 500 or response.status_code == TOO_MANY_REQUESTS:
            raise UpstreamError(
                f"status {response.status_code}", response.status_code, retryable=True
            )
        if response.status_code >= 400:
            raise UpstreamError(
                f"status {response.status_code}", response.status_code, retryable=False
            )
        return response
