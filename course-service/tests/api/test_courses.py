from uuid import uuid4

from tests.helpers import Api, User, assert_error

COURSES = "/api/v1/courses"


def course_body(api: Api, **changes: object) -> dict[str, object]:
    body: dict[str, object] = {
        "title": "Backend-разработка на Python",
        "description": "Курс по проектированию и разработке backend-сервисов",
        "teacher_id": str(api.professor.id),
    }
    body.update(changes)
    return body


def test_create_course(api: Api) -> None:
    response = api.post(COURSES, api.admin, course_body(api))
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "DRAFT"
    assert body["teacher_id"] == str(api.professor.id)
    assert body["created_at"] == body["updated_at"]


def test_create_course_requires_admin(api: Api) -> None:
    assert_error(
        api.post(COURSES, api.professor, course_body(api)), 403, "ACCESS_FORBIDDEN"
    )


def test_create_course_requires_idempotency_key(api: Api) -> None:
    response = api.post(COURSES, api.admin, course_body(api), key=False)
    assert_error(response, 422, "IDEMPOTENCY_KEY_MISSING")


def test_create_course_validation(api: Api) -> None:
    response = api.post(COURSES, api.admin, course_body(api, title="short"))
    assert_error(response, 422, "VALIDATION_ERROR")
    assert "title" in response.json()["message"]


def test_create_course_rejects_unknown_fields(api: Api) -> None:
    response = api.post(COURSES, api.admin, course_body(api, rating=5))
    assert_error(response, 422, "VALIDATION_ERROR")


def test_list_courses_by_role(api: Api) -> None:
    active = api.create_course("ACTIVE")
    draft = api.create_course("DRAFT")
    foreign = api.create_course("ACTIVE", teacher=api.other_professor)
    api.enroll(active)
    api.enroll(draft)

    def ids(user: User, query: str = "") -> set[str]:
        response = api.get(f"{COURSES}{query}", user)
        assert response.status_code == 200
        return {course["id"] for course in response.json()["data"]}

    assert ids(api.admin) == {active, draft, foreign}
    assert ids(api.professor) == {active, draft}
    assert ids(api.student) == {active}
    assert ids(api.other_student) == set()
    assert ids(api.admin, "?status=DRAFT") == {draft}


def test_list_courses_pagination_and_sort(api: Api) -> None:
    for _ in range(3):
        api.create_course()
    response = api.get(f"{COURSES}?limit=2&offset=1&sort=created_at:asc", api.admin)
    body = response.json()
    assert body["pagination"] == {"offset": 1, "limit": 2, "total": 3}
    assert len(body["data"]) == 2


def test_list_courses_rejects_bad_sort(api: Api) -> None:
    response = api.get(f"{COURSES}?sort=password:asc", api.admin)
    assert_error(response, 422, "VALIDATION_ERROR")


def test_get_course_access(api: Api) -> None:
    course_id = api.create_course()
    url = f"{COURSES}/{course_id}"
    assert api.get(url, api.admin).status_code == 200
    assert api.get(url, api.professor).status_code == 200
    assert_error(api.get(url, api.other_professor), 403, "COURSE_ACCESS_FORBIDDEN")
    assert_error(api.get(url, api.student), 403, "COURSE_NOT_ENROLLED")
    api.enroll(course_id)
    assert api.get(url, api.student).status_code == 200


def test_student_does_not_see_draft(api: Api) -> None:
    course_id = api.create_course("DRAFT")
    api.enroll(course_id)
    response = api.get(f"{COURSES}/{course_id}", api.student)
    assert_error(response, 403, "COURSE_ACCESS_FORBIDDEN")


def test_get_missing_course(api: Api) -> None:
    response = api.get(f"{COURSES}/{uuid4()}", api.admin)
    assert_error(response, 404, "COURSE_NOT_FOUND")


def test_get_course_with_bad_id(api: Api) -> None:
    assert_error(api.get(f"{COURSES}/42", api.admin), 422, "VALIDATION_ERROR")


def test_update_course_by_teacher(api: Api) -> None:
    course_id = api.create_course("DRAFT")
    response = api.patch(f"{COURSES}/{course_id}", api.professor, {"status": "ACTIVE"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ACTIVE"
    assert body["updated_at"] > body["created_at"]


def test_teacher_can_not_change_teacher(api: Api) -> None:
    course_id = api.create_course()
    response = api.patch(
        f"{COURSES}/{course_id}",
        api.professor,
        {"teacher_id": str(api.other_professor.id)},
    )
    assert_error(response, 403, "TEACHER_CHANGE_FORBIDDEN")


def test_admin_changes_teacher(api: Api) -> None:
    course_id = api.create_course()
    response = api.patch(
        f"{COURSES}/{course_id}", api.admin, {"teacher_id": str(api.other_professor.id)}
    )
    assert response.json()["teacher_id"] == str(api.other_professor.id)


def test_update_course_by_other_professor(api: Api) -> None:
    course_id = api.create_course()
    response = api.patch(
        f"{COURSES}/{course_id}", api.other_professor, {"status": "CLOSED"}
    )
    assert_error(response, 403, "COURSE_ACCESS_FORBIDDEN")


def test_update_course_requires_fields(api: Api) -> None:
    course_id = api.create_course()
    response = api.patch(f"{COURSES}/{course_id}", api.admin, {})
    assert_error(response, 422, "VALIDATION_ERROR")
    response = api.patch(f"{COURSES}/{course_id}", api.admin, {"title": None})
    assert_error(response, 422, "VALIDATION_ERROR")


def test_student_can_not_update(api: Api) -> None:
    course_id = api.create_course()
    response = api.patch(f"{COURSES}/{course_id}", api.student, {"status": "CLOSED"})
    assert_error(response, 403, "ACCESS_FORBIDDEN")


def test_delete_course(api: Api) -> None:
    course_id = api.create_course()
    assignment_id = api.create_assignment(course_id)
    assert api.delete(f"{COURSES}/{course_id}", api.admin).status_code == 204
    assert_error(api.get(f"{COURSES}/{course_id}", api.admin), 404, "COURSE_NOT_FOUND")
    response = api.get(f"/api/v1/assignments/{assignment_id}", api.admin)
    assert_error(response, 404, "ASSIGNMENT_NOT_FOUND")
    response = api.delete(f"{COURSES}/{course_id}", api.admin)
    assert_error(response, 404, "COURSE_NOT_FOUND")


def test_delete_course_requires_admin(api: Api) -> None:
    course_id = api.create_course()
    response = api.delete(f"{COURSES}/{course_id}", api.professor)
    assert_error(response, 403, "ACCESS_FORBIDDEN")
