from tests.helpers import Api, assert_error


def review_url(submission_id: str) -> str:
    return f"/api/v1/submissions/{submission_id}/review"


REVIEW = {"mark": 8.5, "status": "PASSED", "feedback": "Хорошая структура проекта"}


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
