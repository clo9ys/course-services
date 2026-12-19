from tests.helpers import Api

COURSES = "/api/v1/courses"


def body(api: Api, title: str = "Backend-разработка на Python") -> dict[str, str]:
    return {
        "title": title,
        "description": "Курс по проектированию и разработке backend-сервисов",
        "teacher_id": str(api.professor.id),
    }


def test_repeated_request_returns_same_response(api: Api) -> None:
    headers = api.headers(api.admin)
    first = api.client.post(COURSES, headers=headers, json=body(api))
    second = api.client.post(COURSES, headers=headers, json=body(api))
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert second.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert api.get(COURSES, api.admin).json()["pagination"]["total"] == 1
