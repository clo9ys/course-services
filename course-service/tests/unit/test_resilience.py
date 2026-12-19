import asyncio
import json
from collections.abc import Callable
from uuid import uuid4

import httpx2 as httpx
import pytest

from src.application.messages import CheckRequest
from src.application.ports import ExternalServiceError
from src.infrastructure.integrations.code_coordinator import CodeCoordinatorClient
from src.infrastructure.integrations.http import ResilientHttpClient, UpstreamError
from src.infrastructure.integrations.resilience import (
    Bulkhead,
    CircuitBreaker,
    CircuitOpenError,
    CircuitState,
    RetryPolicy,
)

Handler = Callable[[httpx.Request], httpx.Response]


class ManualClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


async def no_sleep(_: float) -> None:
    return None


def make_client(
    handler: Handler,
    attempts: int = 3,
    breaker: CircuitBreaker | None = None,
    timeout: float = 1.0,
) -> ResilientHttpClient:
    return ResilientHttpClient(
        httpx.AsyncClient(
            transport=httpx.MockTransport(handler), base_url="http://upstream"
        ),
        timeout=timeout,
        retry=RetryPolicy(attempts=attempts, backoff=0.1, max_backoff=1),
        breaker=breaker or CircuitBreaker(failure_threshold=10, reset_timeout=30),
        bulkhead=Bulkhead(max_concurrent=5, max_wait=1),
        sleep=no_sleep,
    )


def sequence(*statuses: int) -> tuple[Handler, list[httpx.Request]]:
    calls: list[httpx.Request] = []
    replies = list(statuses)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(replies.pop(0))

    return handler, calls


async def test_retries_server_errors_until_success() -> None:
    handler, calls = sequence(503, 500, 200)
    response = await make_client(handler).request("GET", "/")
    assert response.status_code == 200
    assert len(calls) == 3


async def test_client_errors_are_not_retried() -> None:
    handler, calls = sequence(400)
    with pytest.raises(UpstreamError) as error:
        await make_client(handler).request("GET", "/")
    assert error.value.retryable is False
    assert len(calls) == 1


async def test_post_is_not_retried_without_permission() -> None:
    handler, calls = sequence(503, 200)
    with pytest.raises(UpstreamError):
        await make_client(handler).request("POST", "/")
    assert len(calls) == 1
    handler, calls = sequence(503, 200)
    await make_client(handler).request("POST", "/", retry_unsafe=True)
    assert len(calls) == 2


def state_of(breaker: CircuitBreaker) -> CircuitState:
    return breaker.state


async def test_circuit_breaker_lifecycle() -> None:
    clock = ManualClock()
    breaker = CircuitBreaker(failure_threshold=2, reset_timeout=10, clock=clock)
    await breaker.before_call()
    await breaker.record_failure()
    await breaker.before_call()
    await breaker.record_failure()
    assert state_of(breaker) is CircuitState.OPEN
    with pytest.raises(CircuitOpenError):
        await breaker.before_call()
    clock.now = 10
    await breaker.before_call()
    assert state_of(breaker) is CircuitState.HALF_OPEN
    with pytest.raises(CircuitOpenError):
        await breaker.before_call()
    await breaker.record_failure()
    assert state_of(breaker) is CircuitState.OPEN
    clock.now = 20
    await breaker.before_call()
    await breaker.record_success()
    assert state_of(breaker) is CircuitState.CLOSED


async def test_bulkhead_limits_concurrency() -> None:
    bulkhead = Bulkhead(max_concurrent=2, max_wait=0.05)
    active = 0
    peak = 0

    async def work() -> None:
        nonlocal active, peak
        async with bulkhead.slot():
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1

    await asyncio.gather(*(work() for _ in range(4)))
    assert peak == 2


async def test_acl_translates_request_and_errors() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(202)

    acl = CodeCoordinatorClient(make_client(handler), "http://me/webhook")
    request = CheckRequest(uuid4(), uuid4(), "https://git/x")
    await acl.start_check(request)
    assert seen[0].url.path == "/api/v1/checks"
    assert seen[0].headers["Idempotency-Key"] == str(request.request_id)
    assert json.loads(seen[0].content) == {
        "external_id": str(request.submission_id),
        "repository": "https://git/x",
        "callback_url": "http://me/webhook",
    }

    failing, _ = sequence(500, 500, 500)
    with pytest.raises(ExternalServiceError) as error:
        await CodeCoordinatorClient(make_client(failing), "u").start_check(request)
    assert error.value.reason == "status 500"
