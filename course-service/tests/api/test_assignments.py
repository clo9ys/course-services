from datetime import timedelta
from uuid import uuid4

from tests.helpers import Api, User, assert_error, today

ASSIGNMENTS = "/api/v1/assignments"


def assignment_body(api: Api, course_id: str, **changes: object) -> dict[str, object]:
    now = today(api.settings)
    body: dict[str, object] = {
        "course_id": course_id,
        "title": "Лабораторная работа 1",
        "date_start": str(now),
        "date_end": str(now + timedelta(days=7)),
    }
    body.update(changes)
    return body


def test_create_assignment(api: Api) -> None:
    course_id = api.create_course()
    response = api.post(ASSIGNMENTS, api.professor, assignment_body(api, course_id))
    assert response.status_code == 201
    body = response.json()
    assert body["attempts_limit"] == 3
    assert body["description"] == ""
    assert body["materials_url"] is None


def test_create_assignment_in_foreign_course(api: Api) -> None:
    course_id = api.create_course()
    response = api.post(
        ASSIGNMENTS, api.other_professor, assignment_body(api, course_id)
    )
    assert_error(response, 403, "COURSE_ACCESS_FORBIDDEN")


def test_create_assignment_for_missing_course(api: Api) -> None:
    response = api.post(ASSIGNMENTS, api.admin, assignment_body(api, str(uuid4())))
    assert_error(response, 404, "COURSE_NOT_FOUND")


def test_create_assignment_with_wrong_dates(api: Api) -> None:
    course_id = api.create_course()
    now = today(api.settings)
    body = assignment_body(
        api, course_id, date_start=str(now), date_end=str(now - timedelta(days=1))
    )
    response = api.post(ASSIGNMENTS, api.professor, body)
    assert_error(response, 422, "ASSIGNMENT_DATES_INVALID")


def test_create_assignment_attempts_limit_range(api: Api) -> None:
    course_id = api.create_course()
    for limit in (2, 11):
        body = assignment_body(api, course_id, attempts_limit=limit)
        response = api.post(ASSIGNMENTS, api.professor, body)
        assert_error(response, 422, "VALIDATION_ERROR")


def test_student_can_not_create(api: Api) -> None:
    course_id = api.create_course()
    response = api.post(ASSIGNMENTS, api.student, assignment_body(api, course_id))
    assert_error(response, 403, "ACCESS_FORBIDDEN")


def test_list_assignments_by_role(api: Api) -> None:
    mine = api.create_course()
    draft = api.create_course("DRAFT")
    foreign = api.create_course(teacher=api.other_professor)
    api.enroll(mine)
    api.enroll(draft)
    first = api.create_assignment(mine)
    hidden = api.create_assignment(draft)
    response = api.post(ASSIGNMENTS, api.other_professor, assignment_body(api, foreign))
    other = response.json()["id"]

    def ids(user: User, query: str = "") -> set[str]:
        response = api.get(f"{ASSIGNMENTS}{query}", user)
        return {item["id"] for item in response.json()["data"]}

    assert ids(api.admin) == {first, hidden, other}
    assert ids(api.professor) == {first, hidden}
    assert ids(api.student) == {first}
    assert ids(api.admin, f"?course_id={foreign}") == {other}


def test_get_assignment_access(api: Api) -> None:
    course_id = api.create_course()
    assignment_id = api.create_assignment(course_id)
    url = f"{ASSIGNMENTS}/{assignment_id}"
    assert api.get(url, api.professor).status_code == 200
    assert_error(api.get(url, api.student), 403, "COURSE_NOT_ENROLLED")
    api.enroll(course_id)
    assert api.get(url, api.student).json()["id"] == assignment_id
    assert_error(
        api.get(f"{ASSIGNMENTS}/{uuid4()}", api.admin), 404, "ASSIGNMENT_NOT_FOUND"
    )


def test_update_assignment(api: Api) -> None:
    course_id = api.create_course()
    assignment_id = api.create_assignment(course_id)
    url = f"{ASSIGNMENTS}/{assignment_id}"
    response = api.patch(url, api.professor, {"attempts_limit": 5})
    assert response.json()["attempts_limit"] == 5
    response = api.patch(
        url, api.professor, {"date_end": str(today(api.settings) - timedelta(days=5))}
    )
    assert_error(response, 422, "ASSIGNMENT_DATES_INVALID")
    assert api.get(url, api.professor).json()["attempts_limit"] == 5
    response = api.patch(url, api.other_professor, {"title": "Чужая правка"})
    assert_error(response, 403, "COURSE_ACCESS_FORBIDDEN")


def test_delete_assignment(api: Api) -> None:
    course_id = api.create_course()
    assignment_id = api.create_assignment(course_id)
    url = f"{ASSIGNMENTS}/{assignment_id}"
    assert_error(api.delete(url, api.other_professor), 403, "COURSE_ACCESS_FORBIDDEN")
    assert api.delete(url, api.professor).status_code == 204
    assert_error(api.get(url, api.professor), 404, "ASSIGNMENT_NOT_FOUND")
