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


def test_get_course_access(api: Api) -> None:
    course_id = api.create_course()
    url = f"{COURSES}/{course_id}"
    assert api.get(url, api.admin).status_code == 200
    assert api.get(url, api.professor).status_code == 200
    assert_error(api.get(url, api.other_professor), 403, "COURSE_ACCESS_FORBIDDEN")
    assert_error(api.get(url, api.student), 403, "COURSE_NOT_ENROLLED")
    api.enroll(course_id)
    assert api.get(url, api.student).status_code == 200


def test_update_course_by_teacher(api: Api) -> None:
    course_id = api.create_course("DRAFT")
    response = api.patch(f"{COURSES}/{course_id}", api.professor, {"status": "ACTIVE"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ACTIVE"
    assert body["updated_at"] > body["created_at"]


def test_delete_course(api: Api) -> None:
    course_id = api.create_course()
    assignment_id = api.create_assignment(course_id)
    assert api.delete(f"{COURSES}/{course_id}", api.admin).status_code == 204
    assert_error(api.get(f"{COURSES}/{course_id}", api.admin), 404, "COURSE_NOT_FOUND")
    response = api.get(f"/api/v1/assignments/{assignment_id}", api.admin)
    assert_error(response, 404, "ASSIGNMENT_NOT_FOUND")
    response = api.delete(f"{COURSES}/{course_id}", api.admin)
    assert_error(response, 404, "COURSE_NOT_FOUND")
