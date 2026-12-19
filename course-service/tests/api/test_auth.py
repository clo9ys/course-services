from uuid import uuid4

import pytest

from tests.helpers import Api, assert_error

COURSES = "/api/v1/courses"


def test_auth_is_checked_before_idempotency_key(api: Api) -> None:
    assert_error(api.post(COURSES, None, {}, key=False), 401, "TOKEN_MISSING")


def test_request_id_is_propagated(api: Api, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    request_id = str(uuid4())
    response = api.client.get(COURSES, headers={"X-Request-ID": request_id})
    assert response.headers["X-Request-ID"] == request_id
    assert response.json()["request_id"] == request_id
    assert "GET /api/v1/courses -> 401" in caplog.text
