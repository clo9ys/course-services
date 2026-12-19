import asyncio

from fastapi import FastAPI
from sqlalchemy import select

from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.models import OutboxMessageModel
from tests.helpers import Api, User

SUBMISSIONS = "/api/v1/submissions"


def outbox_payloads(app: FastAPI) -> list[dict[str, str]]:
    async def load() -> list[dict[str, str]]:
        db = DatabaseManager(app.state.settings.db.url)
        async with db.session_factory() as session:
            rows = await session.scalars(select(OutboxMessageModel))
            payloads = [dict(row.payload) for row in rows]
        await db.dispose()
        return payloads

    return asyncio.run(load())


def test_submit_solution(api: Api, app: FastAPI) -> None:
    course_id = api.create_course()
    api.enroll(course_id)
    assignment_id = api.create_assignment(course_id)
    response = api.submit(assignment_id)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "SUBMITTED"
    assert body["attempt"] == 1
    assert body["student_id"] == str(api.student.id)
    assert body["review_id"] is None
    assert outbox_payloads(app) == [
        {
            "submission_id": body["id"],
            "repository_url": "https://github.com/student/course-services",
        }
    ]


def test_list_submissions_by_role(api: Api) -> None:
    course_id, assignment_id, mine = api.setup_submission()
    api.enroll(course_id, api.other_student)
    other = api.submit(assignment_id, api.other_student).json()["id"]

    def ids(user: User, query: str = "") -> set[str]:
        response = api.get(f"{SUBMISSIONS}{query}", user)
        return {item["id"] for item in response.json()["data"]}

    assert ids(api.student) == {mine}
    assert ids(api.student, f"?student_id={api.other_student.id}") == {mine}
    assert ids(api.professor) == {mine, other}
    assert ids(api.other_professor) == set()
    assert ids(api.admin, f"?student_id={api.other_student.id}") == {other}
    assert ids(api.admin, "?status=COMPLETED") == set()
    assert ids(api.admin, f"?assignment_id={assignment_id}") == {mine, other}
