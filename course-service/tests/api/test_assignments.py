from datetime import timedelta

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
