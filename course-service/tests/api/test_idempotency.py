import asyncio
from pathlib import Path
from uuid import uuid4

import httpx2 as httpx

from src.domain.enums import Role
from src.web.app import create_app
from src.web.routers import api_routers
from src.web.security import issue_token
from tests.conftest import build_settings, create_schema
from tests.helpers import Api, User, assert_error

COURSES = "/api/v1/courses"


def body(api: Api, title: str = "Backend-разработка на Python") -> dict[str, str]:
    return {
        "title": title,
        "description": "Курс по проектированию и разработке backend-сервисов",
        "teacher_id": str(api.professor.id),
    }


def test_repeated_request_returns_same_response(api: Api) -> None:
    headers = api.headers(api.admin)
    first = api.client.post(COURSES, headers=headers, json=body(api))
    second = api.client.post(COURSES, headers=headers, json=body(api))
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert second.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert api.get(COURSES, api.admin).json()["pagination"]["total"] == 1


def test_same_key_with_other_body(api: Api) -> None:
    headers = api.headers(api.admin)
    api.client.post(COURSES, headers=headers, json=body(api))
    response = api.client.post(
        COURSES, headers=headers, json=body(api, "Другой курс по бэкенду на Python")
    )
    assert_error(response, 422, "IDEMPOTENCY_KEY_REUSED")


def test_same_key_from_other_user_is_not_replayed(api: Api) -> None:
    key = str(uuid4())
    first = api.headers(api.admin) | {"Idempotency-Key": key}
    other_admin = api.headers(User(Role.ADMIN)) | {"Idempotency-Key": key}
    one = api.client.post(COURSES, headers=first, json=body(api))
    two = api.client.post(COURSES, headers=other_admin, json=body(api))
    assert one.json()["id"] != two.json()["id"]


def test_failed_request_is_not_cached(api: Api) -> None:
    headers = api.headers(api.admin)
    invalid = body(api, "short")
    assert api.client.post(COURSES, headers=headers, json=invalid).status_code == 422
    response = api.client.post(COURSES, headers=headers, json=invalid)
    assert "Idempotent-Replayed" not in response.headers


async def test_concurrent_duplicates_create_one_course(tmp_path: Path) -> None:
    settings = build_settings(tmp_path)
    await create_schema(settings.db.url)
    app = create_app(settings, api_routers)
    token = issue_token(uuid4(), Role.ADMIN, settings.auth)
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())}
    payload = {
        "title": "Backend-разработка на Python",
        "description": "Курс по проектированию и разработке backend-сервисов",
        "teacher_id": str(uuid4()),
    }
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        responses = await asyncio.gather(
            *(client.post(COURSES, headers=headers, json=payload) for _ in range(5))
        )
        listing = await client.get(
            COURSES, headers={"Authorization": f"Bearer {token}"}
        )
    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["id"] for r in responses}) == 1
    assert listing.json()["pagination"]["total"] == 1
    await app.state.db.dispose()
