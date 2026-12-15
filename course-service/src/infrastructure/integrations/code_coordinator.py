import httpx2 as httpx

from src.application.messages import CheckRequest
from src.application.ports import ExternalServiceError
from src.core.config import CodeCoordinatorSettings
from src.infrastructure.integrations.http import ResilientHttpClient, UpstreamError
from src.infrastructure.integrations.resilience import (
    Bulkhead,
    BulkheadFullError,
    CircuitBreaker,
    CircuitOpenError,
    RetryPolicy,
)

SERVICE_NAME = "code-coordinator"


class CodeCoordinatorClient:
    def __init__(self, http: ResilientHttpClient, callback_url: str) -> None:
        self._http = http
        self._callback_url = callback_url

    async def start_check(self, request: CheckRequest) -> None:
        payload = {
            "external_id": str(request.submission_id),
            "repository": request.repository_url,
            "callback_url": self._callback_url,
        }
        try:
            await self._http.request(
                "POST",
                "/api/v1/checks",
                json=payload,
                headers={"Idempotency-Key": str(request.request_id)},
                retry_unsafe=True,
            )
        except UpstreamError as exc:
            raise ExternalServiceError(SERVICE_NAME, exc.reason) from exc
        except CircuitOpenError as exc:
            raise ExternalServiceError(SERVICE_NAME, "circuit open") from exc
        except BulkheadFullError as exc:
            raise ExternalServiceError(SERVICE_NAME, "bulkhead full") from exc


def build_code_coordinator(
    settings: CodeCoordinatorSettings, client: httpx.AsyncClient
) -> CodeCoordinatorClient:
    http = ResilientHttpClient(
        client,
        timeout=settings.timeout_seconds,
        retry=RetryPolicy(
            attempts=settings.retry_attempts,
            backoff=settings.retry_backoff_seconds,
            max_backoff=settings.retry_max_backoff_seconds,
        ),
        breaker=CircuitBreaker(
            failure_threshold=settings.breaker_failure_threshold,
            reset_timeout=settings.breaker_reset_seconds,
        ),
        bulkhead=Bulkhead(
            max_concurrent=settings.max_concurrency,
            max_wait=settings.max_queue_wait_seconds,
        ),
    )
    return CodeCoordinatorClient(http, settings.callback_url)


def build_http_client(settings: CodeCoordinatorSettings) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.base_url,
        timeout=httpx.Timeout(
            settings.timeout_seconds, connect=settings.connect_timeout_seconds
        ),
    )
