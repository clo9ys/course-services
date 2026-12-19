from uuid import uuid4

from src.domain.enums import Role
from src.web.security import decode_token
from tests.helpers import Api, assert_error

STUDENTS = "/api/v1/students"
BODY = {"full_name": "Иван Петров", "email": "ivan.petrov@example.com"}


def test_new_student_enters_course_with_issued_token(api: Api) -> None:
    created = api.post(STUDENTS, api.admin, BODY)
    assert created.status_code == 201, created.text
    student = created.json()
    assert api.get(STUDENTS, api.admin).json()["data"] == [student]

    issued = api.post(f"{STUDENTS}/{student['id']}/token", api.admin, key=False)
    assert issued.status_code == 200, issued.text
    token = issued.json()["access_token"]
    principal = decode_token(token, api.settings.auth)
    assert (str(principal.user_id), principal.role) == (student["id"], Role.STUDENT)

    course_id = api.create_course()
    url = f"/api/v1/courses/{course_id}"
    headers = {"Authorization": f"Bearer {token}"}
    assert api.client.get(url, headers=headers).status_code == 403
    enrolled = api.post(f"{url}/students/{student['id']}", api.admin)
    assert enrolled.json()["students_ids"] == [student["id"]]
    assert api.client.get(url, headers=headers).status_code == 200


def test_student_errors(api: Api) -> None:
    assert api.post(STUDENTS, api.admin, BODY).status_code == 201
    repeated = api.post(STUDENTS, api.admin, BODY | {"email": BODY["email"].upper()})
    assert_error(repeated, 409, "STUDENT_EMAIL_TAKEN")
    missing = api.post(f"{STUDENTS}/{uuid4()}/token", api.admin)
    assert_error(missing, 404, "STUDENT_NOT_FOUND")
    assert_error(
        api.post(STUDENTS, api.admin, BODY, key=False), 422, "IDEMPOTENCY_KEY_MISSING"
    )
    for user in (api.professor, api.student):
        for response in (
            api.post(STUDENTS, user, BODY),
            api.get(STUDENTS, user),
            api.post(f"{STUDENTS}/{uuid4()}/token", user),
        ):
            assert_error(response, 403, "ACCESS_FORBIDDEN")
