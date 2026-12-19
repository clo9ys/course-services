from tests.helpers import Api, assert_error


def students_url(course_id: str, student_id: object = None) -> str:
    url = f"/api/v1/courses/{course_id}/students"
    return url if student_id is None else f"{url}/{student_id}"


def test_unenroll(api: Api) -> None:
    course_id = api.create_course()
    api.enroll(course_id)
    url = students_url(course_id, api.student.id)
    assert api.delete(url, api.admin).status_code == 204
    assert api.get(students_url(course_id), api.admin).json()["students_ids"] == []
    assert_error(api.delete(url, api.admin), 404, "STUDENT_NOT_ENROLLED")
