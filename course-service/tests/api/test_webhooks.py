from datetime import datetime
from typing import Any
from uuid import uuid4

from tests.helpers import Api, assert_error


def event(submission_id: str, **changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "event_id": str(uuid4()),
        "external_id": submission_id,
        "result": "passed",
        "report_url": "https://ci.example.com/reports/1",
        "artifacts": [
            {"name": "pytest.xml", "url": "https://ci.example.com/a/pytest.xml"},
            {"name": "ruff.txt", "url": "https://ci.example.com/a/ruff.txt"},
        ],
    }
    payload.update(changes)
    return payload


def test_check_result_is_applied(api: Api) -> None:
    _, _, submission_id = api.setup_submission()
    response = api.webhook(event(submission_id))
    assert response.status_code == 200
    assert response.json() == {"status": "processed"}

    submission = api.get(f"/api/v1/submissions/{submission_id}", api.student).json()
    assert submission["status"] == "COMPLETED"
    assert submission["artifacts_url"] == "https://ci.example.com/reports/1"
    artifacts = api.get(f"/api/v1/submissions/{submission_id}/artifacts", api.student)
    assert [a["name"] for a in artifacts.json()["data"]] == ["pytest.xml", "ruff.txt"]


def test_check_error_marks_submission_failed(api: Api) -> None:
    _, _, submission_id = api.setup_submission()
    api.webhook(event(submission_id, result="error", artifacts=[]))
    submission = api.get(f"/api/v1/submissions/{submission_id}", api.student).json()
    assert submission["status"] == "FAILED"


def test_duplicate_event_is_ignored(api: Api) -> None:
    _, _, submission_id = api.setup_submission()
    payload = event(submission_id)
    assert api.webhook(payload).json() == {"status": "processed"}
    assert api.webhook(payload).json() == {"status": "duplicate"}
    artifacts = api.get(f"/api/v1/submissions/{submission_id}/artifacts", api.student)
    assert len(artifacts.json()["data"]) == 2


def test_second_result_for_checked_submission(api: Api) -> None:
    _, _, submission_id = api.setup_submission()
    api.webhook(event(submission_id))
    response = api.webhook(event(submission_id))
    assert_error(response, 409, "SUBMISSION_ALREADY_CHECKED")


def test_wrong_signature(api: Api) -> None:
    _, _, submission_id = api.setup_submission()
    response = api.webhook(event(submission_id), secret="attacker-secret")
    assert_error(response, 401, "WEBHOOK_SIGNATURE_INVALID")


def test_missing_signature(api: Api) -> None:
    response = api.client.post("/api/v1/webhooks/code-coordinator", json={})
    assert_error(response, 401, "WEBHOOK_SIGNATURE_MISSING")


def test_replayed_old_event(api: Api) -> None:
    _, _, submission_id = api.setup_submission()
    old = int(datetime.now().timestamp()) - 3600
    response = api.webhook(event(submission_id), timestamp=old)
    assert_error(response, 401, "WEBHOOK_TIMESTAMP_EXPIRED")


def test_signature_is_checked_before_validation(api: Api) -> None:
    response = api.webhook({"garbage": True}, secret="attacker-secret")
    assert_error(response, 401, "WEBHOOK_SIGNATURE_INVALID")
    assert_error(api.webhook({"garbage": True}), 422, "VALIDATION_ERROR")


def test_unknown_submission(api: Api) -> None:
    response = api.webhook(event(str(uuid4())))
    assert_error(response, 404, "SUBMISSION_NOT_FOUND")
