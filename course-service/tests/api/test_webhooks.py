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


def test_signature_is_checked_before_validation(api: Api) -> None:
    response = api.webhook({"garbage": True}, secret="attacker-secret")
    assert_error(response, 401, "WEBHOOK_SIGNATURE_INVALID")
    assert_error(api.webhook({"garbage": True}), 422, "VALIDATION_ERROR")
