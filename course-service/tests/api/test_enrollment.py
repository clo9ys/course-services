from uuid import uuid4

from tests.helpers import Api, assert_error


def students_url(course_id: str, student_id: object = None) -> str:
    url = f"/api/v1/courses/{course_id}/students"
    return url if student_id is None else f"{url}/{student_id}"


def test_enroll_and_list(api: Api) -> None:
    course_id = api.create_course()
    response = api.post(students_url(course_id, api.student.id), api.admin)
    assert response.status_code == 201
    assert response.json() == {
        "course_id": course_id,
        "students_ids": [str(api.student.id)],
    }
    response = api.get(students_url(course_id), api.professor)
    assert response.json()["students_ids"] == [str(api.student.id)]


def test_enroll_twice(api: Api) -> None:
    course_id = api.create_course()
    api.enroll(course_id)
    response = api.post(students_url(course_id, api.student.id), api.admin)
    assert_error(response, 409, "STUDENT_ALREADY_ENROLLED")


def test_enroll_to_missing_course(api: Api) -> None:
    response = api.post(students_url(str(uuid4()), api.student.id), api.admin)
    assert_error(response, 404, "COURSE_NOT_FOUND")


def test_enroll_requires_admin(api: Api) -> None:
    course_id = api.create_course()
    response = api.post(students_url(course_id, api.student.id), api.professor)
    assert_error(response, 403, "ACCESS_FORBIDDEN")


def test_list_students_access(api: Api) -> None:
    course_id = api.create_course()
    assert_error(
        api.get(students_url(course_id), api.other_professor),
        403,
        "COURSE_ACCESS_FORBIDDEN",
    )
    assert_error(api.get(students_url(course_id), api.student), 403, "ACCESS_FORBIDDEN")


def test_unenroll(api: Api) -> None:
    course_id = api.create_course()
    api.enroll(course_id)
    url = students_url(course_id, api.student.id)
    assert api.delete(url, api.admin).status_code == 204
    assert api.get(students_url(course_id), api.admin).json()["students_ids"] == []
    assert_error(api.delete(url, api.admin), 404, "STUDENT_NOT_ENROLLED")
