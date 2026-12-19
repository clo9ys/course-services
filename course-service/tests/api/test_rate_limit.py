import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.core.config import RateLimitSettings
from src.web.app import create_app
from src.web.lifespans import lifespan_app
from src.web.routers import api_routers
from tests.conftest import build_settings, create_schema
from tests.helpers import Api, assert_error


@pytest.fixture
def limited(tmp_path: Path) -> Iterator[Api]:
    limits = RateLimitSettings(requests=3, submissions=1, window_seconds=3600)
    settings = build_settings(tmp_path).model_copy(update={"rate_limit": limits})
    asyncio.run(create_schema(settings.db.url))
    app = create_app(settings, api_routers, lifespan=lifespan_app)
    with TestClient(app) as client:
        yield Api(client, settings)


def test_limit_is_per_user(limited: Api) -> None:
    responses = [limited.get("/api/v1/courses", limited.admin) for _ in range(4)]
    assert [r.status_code for r in responses] == [200, 200, 200, 429]
    assert responses[0].headers["X-RateLimit-Remaining"] == "2"
    assert_error(responses[3], 429, "RATE_LIMIT_EXCEEDED")
    assert int(responses[3].headers["Retry-After"]) > 0
    assert limited.get("/api/v1/courses", limited.student).status_code == 200


def test_submissions_have_own_limit(limited: Api) -> None:
    body = "00000000-0000-0000-0000-000000000000"
    assert_error(limited.submit(body), 404, "ASSIGNMENT_NOT_FOUND")
    assert_error(limited.submit(body), 429, "RATE_LIMIT_EXCEEDED")


def test_unauthenticated_requests_get_401(limited: Api) -> None:
    for _ in range(5):
        assert_error(limited.get("/api/v1/courses", None), 401, "TOKEN_MISSING")
