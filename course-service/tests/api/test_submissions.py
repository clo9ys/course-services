import asyncio
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import select

from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.models import OutboxMessageModel
from tests.helpers import Api, User, assert_error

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


def test_submit_requires_student(api: Api) -> None:
    course_id = api.create_course()
    assignment_id = api.create_assignment(course_id)
    response = api.submit(assignment_id, api.professor)
    assert_error(response, 403, "ACCESS_FORBIDDEN")


def test_submit_without_enrollment(api: Api) -> None:
    assignment_id = api.create_assignment(api.create_course())
    assert_error(api.submit(assignment_id), 403, "COURSE_NOT_ENROLLED")


def test_submit_to_missing_assignment(api: Api) -> None:
    assert_error(api.submit(str(uuid4())), 404, "ASSIGNMENT_NOT_FOUND")


def test_submit_attempts_limit(api: Api) -> None:
    course_id = api.create_course()
    api.enroll(course_id)
    assignment_id = api.create_assignment(course_id, attempts_limit=3)
    attempts = [api.submit(assignment_id).json()["attempt"] for _ in range(3)]
    assert attempts == [1, 2, 3]
    assert_error(api.submit(assignment_id), 409, "SUBMISSION_ATTEMPTS_EXCEEDED")


def test_submit_outside_window(api: Api) -> None:
    course_id = api.create_course()
    api.enroll(course_id)
    future = api.create_assignment(course_id, start_shift=1, end_shift=3)
    past = api.create_assignment(course_id, start_shift=-3, end_shift=-1)
    assert_error(api.submit(future), 409, "ASSIGNMENT_CLOSED")
    assert_error(api.submit(past), 409, "ASSIGNMENT_CLOSED")


def test_submit_to_inactive_course(api: Api) -> None:
    course_id = api.create_course("CLOSED")
    api.enroll(course_id)
    assignment_id = api.create_assignment(course_id)
    assert_error(api.submit(assignment_id), 409, "ASSIGNMENT_CLOSED")


def test_submit_validation(api: Api) -> None:
    response = api.post(
        SUBMISSIONS,
        api.student,
        {"assignment_id": str(uuid4()), "repository_url": "not a url"},
    )
    assert_error(response, 422, "VALIDATION_ERROR")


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


def test_get_submission_access(api: Api) -> None:
    course_id, _, submission_id = api.setup_submission()
    api.enroll(course_id, api.other_student)
    url = f"{SUBMISSIONS}/{submission_id}"
    assert api.get(url, api.student).status_code == 200
    assert api.get(url, api.professor).status_code == 200
    assert_error(api.get(url, api.other_student), 403, "SUBMISSION_ACCESS_FORBIDDEN")
    assert_error(api.get(url, api.other_professor), 403, "COURSE_ACCESS_FORBIDDEN")
    assert_error(
        api.get(f"{SUBMISSIONS}/{uuid4()}", api.admin), 404, "SUBMISSION_NOT_FOUND"
    )


def test_artifacts_are_empty_before_check(api: Api) -> None:
    _, _, submission_id = api.setup_submission()
    response = api.get(f"{SUBMISSIONS}/{submission_id}/artifacts", api.student)
    assert response.json() == {"submission_id": submission_id, "data": []}
    response = api.get(f"{SUBMISSIONS}/{submission_id}/artifacts", api.other_student)
    assert_error(response, 403, "SUBMISSION_ACCESS_FORBIDDEN")
