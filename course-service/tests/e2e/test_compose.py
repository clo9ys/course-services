import os
import time
from datetime import datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from httpx2 import Client, Response

from src.core.config import AuthSettings
from src.domain.enums import Role
from src.web.security import issue_token

pytestmark = pytest.mark.e2e

BASE_URL = os.getenv("E2E_BASE_URL", "http://127.0.0.1:8000")


class Actor:
    def __init__(self, role: Role) -> None:
        self.id: UUID = uuid4()
        secret = os.environ["AUTH__JWT_SECRET"]
        self.token = issue_token(self.id, role, AuthSettings(jwt_secret=secret))

    def request(self, method: str, url: str, body: object = None) -> Response:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Idempotency-Key": str(uuid4()),
        }
        with Client(base_url=BASE_URL, timeout=10) as client:
            return client.request(method, url, headers=headers, json=body)


def test_student_gets_check_result() -> None:
    admin, professor, student = (
        Actor(Role.ADMIN),
        Actor(Role.PROFESSOR),
        Actor(Role.STUDENT),
    )
    course = admin.request(
        "POST",
        "/api/v1/courses",
        {
            "title": "Backend-разработка на Python",
            "description": "Курс по проектированию и разработке backend-сервисов",
            "teacher_id": str(professor.id),
            "status": "ACTIVE",
        },
    ).json()
    course_url = f"/api/v1/courses/{course['id']}"
    assert student.request("GET", course_url).status_code == 403
    enroll = admin.request("POST", f"{course_url}/students/{student.id}")
    assert enroll.status_code == 201
    assert student.request("GET", course_url).status_code == 200

    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    assignment = professor.request(
        "POST",
        "/api/v1/assignments",
        {
            "course_id": course["id"],
            "title": "Лабораторная работа 8",
            "date_start": str(today),
            "date_end": str(today + timedelta(days=7)),
        },
    ).json()
    created = student.request(
        "POST",
        "/api/v1/submissions",
        {
            "assignment_id": assignment["id"],
            "repository_url": "https://github.com/student/course-services",
        },
    )
    assert created.status_code == 201, created.text
    url = f"/api/v1/submissions/{created.json()['id']}"

    deadline = time.monotonic() + 40
    status = "SUBMITTED"
    while status in ("SUBMITTED", "PROCESSING") and time.monotonic() < deadline:
        time.sleep(1)
        status = student.request("GET", url).json()["status"]
    assert status in ("COMPLETED", "FAILED")

    review = professor.request("POST", f"{url}/review", {"mark": 9, "status": "PASSED"})
    assert review.json()["code"] == "REVIEW_BEFORE_DEADLINE"


def test_update_is_visible_after_cached_read() -> None:
    admin, professor = Actor(Role.ADMIN), Actor(Role.PROFESSOR)
    course = admin.request(
        "POST",
        "/api/v1/courses",
        {
            "title": "Backend-разработка на Python",
            "description": "Курс по проектированию и разработке backend-сервисов",
            "teacher_id": str(professor.id),
        },
    ).json()
    url = f"/api/v1/courses/{course['id']}"
    assert admin.request("GET", url).json()["status"] == "DRAFT"
    professor.request("PATCH", url, {"status": "ACTIVE"})
    assert admin.request("GET", url).json()["status"] == "ACTIVE"
