from typing import Any
from uuid import uuid4

import pytest
from pydantic import BaseModel, ValidationError

from src.domain.enums import SubmissionStatus
from src.web.schemas.assignments import AssignmentCreate, AssignmentUpdate
from src.web.schemas.courses import CourseCreate, CourseUpdate
from src.web.schemas.reviews import ReviewCreate, ReviewUpdate
from src.web.schemas.students import StudentCreate
from src.web.schemas.webhooks import CheckFinishedEvent

COURSE = {"title": "t" * 15, "description": "d" * 32, "teacher_id": str(uuid4())}
ASSIGNMENT = {
    "course_id": str(uuid4()),
    "title": "Лаба",
    "date_start": "2026-12-01",
    "date_end": "2026-12-15",
}
REVIEW = {"mark": 5, "status": "PASSED"}


def is_valid(schema: type[BaseModel], data: dict[str, Any]) -> bool:
    try:
        schema.model_validate(data)
    except ValidationError:
        return False
    return True


@pytest.mark.parametrize(
    ("schema", "base", "field", "value", "valid"),
    [
        (CourseCreate, COURSE, "title", "t" * 14, False),
        (AssignmentCreate, ASSIGNMENT, "attempts_limit", 11, False),
        (ReviewCreate, REVIEW, "mark", 10.1, False),
    ],
)
def test_limits(
    schema: type[BaseModel],
    base: dict[str, Any],
    field: str,
    value: object,
    valid: bool,
) -> None:
    assert is_valid(schema, base)
    assert is_valid(schema, base | {field: value}) is valid


def test_patch_rejects_empty_null_and_unknown() -> None:
    for schema in (CourseUpdate, AssignmentUpdate, ReviewUpdate):
        field = next(iter(schema.model_fields))
        assert not is_valid(schema, {})
        assert not is_valid(schema, {field: None})
        assert not is_valid(schema, {"unknown": 1})


@pytest.mark.parametrize(
    ("result", "status"),
    [("failed", SubmissionStatus.COMPLETED), ("error", SubmissionStatus.FAILED)],
)
def test_coordinator_result_is_translated(
    result: str, status: SubmissionStatus
) -> None:
    event = CheckFinishedEvent.model_validate(
        {"event_id": "e-1", "external_id": str(uuid4()), "result": result}
    )
    report = event.to_report()
    assert report.status is status
    assert report.submission_id == event.external_id


@pytest.mark.parametrize("email", ["ivan", "ivan@example", "iv an@example.com"])
def test_student_email_format(email: str) -> None:
    with pytest.raises(ValidationError):
        StudentCreate(full_name="Иван Петров", email=email)
