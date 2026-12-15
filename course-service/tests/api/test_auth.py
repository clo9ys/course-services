from datetime import timedelta
from uuid import UUID, uuid4

import jwt

from src.domain.enums import Role
from src.web.security import issue_token
from tests.helpers import Api, assert_error

COURSES = "/api/v1/courses"


def test_missing_token(api: Api) -> None:
    assert_error(api.get(COURSES, None), 401, "TOKEN_MISSING")


def test_invalid_token(api: Api) -> None:
    response = api.client.get(COURSES, headers={"Authorization": "Bearer broken"})
    assert_error(response, 401, "TOKEN_INVALID")
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_token_signed_with_other_secret(api: Api) -> None:
    token = jwt.encode(
        {"sub": str(uuid4()), "role": "admin", "exp": 4102444800},
        "another-secret-that-is-long-enough",
        "HS256",
    )
    response = api.client.get(COURSES, headers={"Authorization": f"Bearer {token}"})
    assert_error(response, 401, "TOKEN_INVALID")


def test_expired_token(api: Api) -> None:
    token = issue_token(
        uuid4(), Role.ADMIN, api.settings.auth, ttl=timedelta(seconds=-10)
    )
    response = api.client.get(COURSES, headers={"Authorization": f"Bearer {token}"})
    assert_error(response, 401, "TOKEN_EXPIRED")


def test_unknown_role(api: Api) -> None:
    token = jwt.encode(
        {"sub": str(uuid4()), "role": "hacker", "exp": 4102444800},
        api.settings.auth.jwt_secret.get_secret_value(),
        "HS256",
    )
    response = api.client.get(COURSES, headers={"Authorization": f"Bearer {token}"})
    assert_error(response, 401, "TOKEN_INVALID")


def test_wrong_role(api: Api) -> None:
    response = api.post(COURSES, api.student, {"title": "x"})
    assert_error(response, 403, "ACCESS_FORBIDDEN")


def test_auth_is_checked_before_idempotency_key(api: Api) -> None:
    assert_error(api.post(COURSES, None, {}, key=False), 401, "TOKEN_MISSING")


def test_request_id_is_generated(api: Api) -> None:
    response = api.get(COURSES, api.admin)
    assert UUID(response.headers["X-Request-ID"])
    assert float(response.headers["X-Process-Time"]) >= 0


def test_request_id_is_propagated(api: Api) -> None:
    request_id = str(uuid4())
    response = api.client.get(COURSES, headers={"X-Request-ID": request_id})
    assert response.headers["X-Request-ID"] == request_id
    assert response.json()["request_id"] == request_id


def test_invalid_request_id_is_replaced(api: Api) -> None:
    response = api.client.get(COURSES, headers={"X-Request-ID": "not-uuid"})
    assert response.headers["X-Request-ID"] != "not-uuid"
