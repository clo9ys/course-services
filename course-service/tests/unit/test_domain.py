from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from src.domain.enums import SubmissionStatus
from src.domain.errors import ConflictError, InvalidDataError
from src.domain.models import Assignment, Submission
from tests.unit.fakes import MOSCOW

NOW = datetime(2026, 12, 10, 9, tzinfo=UTC)
FINAL = (SubmissionStatus.COMPLETED, SubmissionStatus.FAILED)


def make_assignment(start: date, end: date) -> Assignment:
    return Assignment(
        course_id=uuid4(),
        title="Лаба",
        attempts_limit=3,
        date_start=start,
        date_end=end,
    )


def make_submission(status: SubmissionStatus) -> Submission:
    return Submission(
        assignment_id=uuid4(),
        student_id=uuid4(),
        attempt=1,
        repository_url="https://git/x",
        status=status,
    )


@pytest.mark.parametrize(
    ("moment", "passed"),
    [
        (datetime(2026, 12, 14, 12, tzinfo=UTC), False),
        (datetime(2026, 12, 15, 20, 59, tzinfo=UTC), False),
        (datetime(2026, 12, 15, 21, 0, tzinfo=UTC), True),
        (datetime(2026, 12, 16, 12, tzinfo=UTC), True),
    ],
)
def test_deadline_is_end_of_day_in_moscow(moment: datetime, passed: bool) -> None:
    assignment = make_assignment(date(2026, 12, 1), date(2026, 12, 15))
    assert assignment.deadline_passed(moment, MOSCOW) is passed


def test_assignment_may_last_one_day() -> None:
    assignment = make_assignment(date(2026, 12, 10), date(2026, 12, 10))
    assignment.check_dates()
    assert assignment.is_open(NOW, MOSCOW)


def test_deadline_before_start_is_rejected() -> None:
    with pytest.raises(InvalidDataError):
        make_assignment(date(2026, 12, 2), date(2026, 12, 1)).check_dates()


@pytest.mark.parametrize("status", list(SubmissionStatus))
def test_check_starts_only_from_submitted(status: SubmissionStatus) -> None:
    submission = make_submission(status)
    started = submission.start_check(NOW)
    assert started is (status is SubmissionStatus.SUBMITTED)
    assert submission.status is (SubmissionStatus.PROCESSING if started else status)


@pytest.mark.parametrize("result", FINAL)
@pytest.mark.parametrize(
    "status", [SubmissionStatus.SUBMITTED, SubmissionStatus.PROCESSING]
)
def test_unfinished_check_accepts_result(
    status: SubmissionStatus, result: SubmissionStatus
) -> None:
    submission = make_submission(status)
    submission.finish_check(result, "https://ci/report", NOW)
    assert submission.status is result
    assert submission.artifacts_url == "https://ci/report"
    assert submission.updated_at == NOW


@pytest.mark.parametrize("status", FINAL)
def test_finished_check_is_immutable(status: SubmissionStatus) -> None:
    submission = make_submission(status)
    with pytest.raises(ConflictError):
        submission.finish_check(SubmissionStatus.COMPLETED, "https://ci/new", NOW)
    assert submission.status is status
    assert submission.artifacts_url is None


@pytest.mark.parametrize(
    "result", [SubmissionStatus.SUBMITTED, SubmissionStatus.PROCESSING]
)
def test_check_can_not_finish_with_intermediate_status(
    result: SubmissionStatus,
) -> None:
    with pytest.raises(InvalidDataError):
        make_submission(SubmissionStatus.PROCESSING).finish_check(result, None, NOW)
