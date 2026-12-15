from tests.helpers import Api, assert_error


def review_url(submission_id: str) -> str:
    return f"/api/v1/submissions/{submission_id}/review"


REVIEW = {"mark": 8.5, "status": "PASSED", "feedback": "Хорошая структура проекта"}


def test_review_before_deadline(api: Api) -> None:
    _, _, submission_id = api.setup_submission()
    response = api.post(review_url(submission_id), api.professor, REVIEW)
    assert_error(response, 409, "REVIEW_BEFORE_DEADLINE")


def test_review_lifecycle(api: Api) -> None:
    _, assignment_id, submission_id = api.setup_submission()
    url = review_url(submission_id)
    assert_error(api.get(url, api.student), 404, "REVIEW_NOT_FOUND")
    api.close_assignment(assignment_id)

    response = api.post(url, api.professor, REVIEW)
    assert response.status_code == 201
    review = response.json()
    assert review["type"] == "MANUAL"
    assert review["mark"] == 8.5

    assert api.get(url, api.student).json()["id"] == review["id"]
    submission = api.get(f"/api/v1/submissions/{submission_id}", api.student).json()
    assert submission["review_id"] == review["id"]

    assert_error(api.post(url, api.professor, REVIEW), 409, "REVIEW_ALREADY_EXISTS")

    response = api.patch(url, api.professor, {"mark": 9})
    assert response.json()["mark"] == 9
    assert response.json()["feedback"] == REVIEW["feedback"]


def test_review_access(api: Api) -> None:
    _, assignment_id, submission_id = api.setup_submission()
    api.close_assignment(assignment_id)
    url = review_url(submission_id)
    assert_error(api.post(url, api.student, REVIEW), 403, "ACCESS_FORBIDDEN")
    assert_error(
        api.post(url, api.other_professor, REVIEW), 403, "COURSE_ACCESS_FORBIDDEN"
    )
    assert api.post(url, api.admin, REVIEW).status_code == 201
    assert_error(
        api.patch(url, api.other_professor, {"mark": 1}), 403, "COURSE_ACCESS_FORBIDDEN"
    )
    assert_error(api.get(url, api.other_student), 403, "SUBMISSION_ACCESS_FORBIDDEN")


def test_review_validation(api: Api) -> None:
    _, assignment_id, submission_id = api.setup_submission()
    api.close_assignment(assignment_id)
    url = review_url(submission_id)
    for body in ({"mark": 11, "status": "PASSED"}, {"mark": 5, "status": "MAYBE"}):
        assert_error(api.post(url, api.professor, body), 422, "VALIDATION_ERROR")
    assert_error(api.patch(url, api.professor, {"mark": 5}), 404, "REVIEW_NOT_FOUND")
