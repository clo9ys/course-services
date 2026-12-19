import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from httpx2 import Response

from src.core.config import Settings
from src.domain.enums import Role
from src.infrastructure.integrations.signing import sign
from src.web.security import issue_token


@dataclass(frozen=True)
class User:
    role: Role
    id: UUID = field(default_factory=uuid4)


def today(settings: Settings) -> date:
    return datetime.now(ZoneInfo(settings.rules.timezone)).date()


class Api:
    def __init__(self, client: TestClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings
        self.admin = User(Role.ADMIN)
        self.professor = User(Role.PROFESSOR)
        self.other_professor = User(Role.PROFESSOR)
        self.student = User(Role.STUDENT)
        self.other_student = User(Role.STUDENT)

    def headers(self, user: User | None, key: bool = True) -> dict[str, str]:
        headers = {}
        if user is not None:
            token = issue_token(user.id, user.role, self.settings.auth)
            headers["Authorization"] = f"Bearer {token}"
        if key:
            headers["Idempotency-Key"] = str(uuid4())
        return headers

    def get(self, url: str, user: User | None, **kwargs: Any) -> Response:
        return self.client.get(url, headers=self.headers(user, key=False), **kwargs)

    def post(
        self, url: str, user: User | None, json_body: Any = None, key: bool = True
    ) -> Response:
        return self.client.post(url, headers=self.headers(user, key), json=json_body)

    def patch(self, url: str, user: User | None, json_body: Any) -> Response:
        return self.client.patch(
            url, headers=self.headers(user, key=False), json=json_body
        )

    def delete(self, url: str, user: User | None) -> Response:
        return self.client.delete(url, headers=self.headers(user, key=False))

    def create_course(self, status: str = "ACTIVE", teacher: User | None = None) -> str:
        response = self.post(
            "/api/v1/courses",
            self.admin,
            {
                "title": "Backend-разработка на Python",
                "description": "Курс по проектированию и разработке backend-сервисов",
                "teacher_id": str((teacher or self.professor).id),
                "status": status,
            },
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def enroll(self, course_id: str, student: User | None = None) -> None:
        student_id = (student or self.student).id
        response = self.post(
            f"/api/v1/courses/{course_id}/students/{student_id}", self.admin
        )
        assert response.status_code == 201, response.text

    def create_assignment(
        self,
        course_id: str,
        start_shift: int = -1,
        end_shift: int = 1,
        attempts_limit: int = 3,
    ) -> str:
        now = today(self.settings)
        response = self.post(
            "/api/v1/assignments",
            self.professor,
            {
                "course_id": course_id,
                "title": "Лабораторная работа 1",
                "attempts_limit": attempts_limit,
                "date_start": str(now + timedelta(days=start_shift)),
                "date_end": str(now + timedelta(days=end_shift)),
                "materials_url": "https://example.com/lab-01.pdf",
            },
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def submit(self, assignment_id: str, student: User | None = None) -> Response:
        return self.post(
            "/api/v1/submissions",
            student or self.student,
            {
                "assignment_id": assignment_id,
                "repository_url": "https://github.com/student/course-services",
            },
        )

    def setup_submission(self) -> tuple[str, str, str]:
        course_id = self.create_course()
        self.enroll(course_id)
        assignment_id = self.create_assignment(course_id)
        response = self.submit(assignment_id)
        assert response.status_code == 201, response.text
        return course_id, assignment_id, str(response.json()["id"])

    def close_assignment(self, assignment_id: str) -> None:
        now = today(self.settings)
        response = self.patch(
            f"/api/v1/assignments/{assignment_id}",
            self.professor,
            {
                "date_start": str(now - timedelta(days=3)),
                "date_end": str(now - timedelta(days=1)),
            },
        )
        assert response.status_code == 200, response.text

    def webhook(
        self,
        payload: dict[str, Any],
        timestamp: int | None = None,
        secret: str | None = None,
    ) -> Response:
        body = json.dumps(payload).encode()
        sent_at = str(timestamp or int(datetime.now().timestamp()))
        key = secret or self.settings.webhook.secret.get_secret_value()
        return self.client.post(
            "/api/v1/webhooks/code-coordinator",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Signature": sign(key, sent_at, body),
                "X-Signature-Timestamp": sent_at,
            },
        )


def assert_error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    body = response.json()
    assert body["code"] == code
    assert body["status"] == status
    assert body["path"] == response.request.url.path
    assert UUID(body["request_id"])
