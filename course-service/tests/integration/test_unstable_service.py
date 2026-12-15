import socket
import subprocess
import sys
import time
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

import httpx2 as httpx
import pytest

from src.infrastructure.integrations.http import ResilientHttpClient, UpstreamError
from src.infrastructure.integrations.resilience import (
    Bulkhead,
    CircuitBreaker,
    CircuitOpenError,
    RetryPolicy,
)

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@pytest.fixture
def unstable_service() -> Iterator[str]:
    port = free_port()
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "tests.integration.unstable_service:app",
            "--port",
            str(port),
            "--log-level",
            "critical",
        ],
        cwd=ROOT,
    )
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            httpx.get(base_url, timeout=0.5)
            break
        except httpx.TransportError:
            time.sleep(0.1)
    else:
        process.kill()
        pytest.fail("Unstable service did not start")
    yield base_url
    process.terminate()
    process.wait(timeout=10)


class Recorder:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


@pytest.fixture
async def http(
    unstable_service: str,
) -> AsyncGenerator[tuple[ResilientHttpClient, Recorder, CircuitBreaker]]:
    recorder = Recorder()
    breaker = CircuitBreaker(failure_threshold=3, reset_timeout=60)
    async with httpx.AsyncClient(
        base_url=unstable_service, timeout=httpx.Timeout(2, connect=0.5)
    ) as client:
        resilient = ResilientHttpClient(
            client,
            timeout=0.5,
            retry=RetryPolicy(attempts=3, backoff=0.01, max_backoff=0.05),
            breaker=breaker,
            bulkhead=Bulkhead(max_concurrent=5, max_wait=1),
            sleep=recorder,
        )
        yield resilient, recorder, breaker


Http = tuple[ResilientHttpClient, Recorder, CircuitBreaker]


async def test_success(http: Http) -> None:
    client, recorder, _ = http
    response = await client.request("GET", "/")
    assert response.status_code == 200
    assert recorder.delays == []


async def test_server_error_is_retried(http: Http) -> None:
    client, recorder, _ = http
    with pytest.raises(UpstreamError) as error:
        await client.request("GET", "/", params={"status_code": 500})
    assert error.value.status_code == 500
    assert len(recorder.delays) == 2


async def test_client_error_is_not_retried(http: Http) -> None:
    client, recorder, breaker = http
    with pytest.raises(UpstreamError) as error:
        await client.request("GET", "/", params={"status_code": 404})
    assert error.value.retryable is False
    assert recorder.delays == []
    await breaker.before_call()


async def test_slow_response_hits_timeout(http: Http) -> None:
    client, _, _ = http
    started = time.monotonic()
    with pytest.raises(UpstreamError) as error:
        await client.request("GET", "/", params={"delay": 1})
    assert error.value.reason == "timeout"
    assert time.monotonic() - started < 3.5


async def test_broken_content_length(http: Http) -> None:
    client, recorder, _ = http
    with pytest.raises(UpstreamError) as error:
        await client.request("GET", "/", params={"broken_content": "true"})
    assert error.value.reason.startswith("transport error")
    assert len(recorder.delays) == 2


async def test_broken_stream(http: Http) -> None:
    client, _, _ = http
    with pytest.raises(UpstreamError) as error:
        await client.request("GET", "/", params={"broken_stream": "true", "delay": 0})
    assert error.value.reason.startswith("transport error")


async def test_crashed_service_opens_circuit(http: Http) -> None:
    client, _, breaker = http
    with pytest.raises((UpstreamError, CircuitOpenError)):
        await client.request("GET", "/", params={"bet_on_fail": 1})
    with pytest.raises(CircuitOpenError):
        await client.request("GET", "/")
    assert breaker.state == "open"


async def test_graceful_shutdown(http: Http) -> None:
    client, _, _ = http
    response = await client.request("GET", "/", params={"shutdown": "true", "delay": 0})
    assert response.status_code == 200
    time.sleep(0.5)
    with pytest.raises((UpstreamError, CircuitOpenError)):
        await client.request("GET", "/")
