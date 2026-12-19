from dataclasses import replace
from typing import Any

import pytest

from src.application.reviews import NewReview, ReviewChanges, ReviewService
from src.application.submissions import SubmissionService
from src.domain.enums import ReviewStatus
from src.domain.models import Submission
from tests.unit.fakes import MOSCOW, World, error_code

REVIEW = NewReview(mark=7, status=ReviewStatus.PASSED, feedback="Хорошо")


async def submission_after_deadline(world: World) -> Submission:
    assignment = await world.assignment(await world.course())
    service = SubmissionService(world.uow(), MOSCOW, world.clock)
    submission = await service.create(world.student, assignment.id, "https://git/x")
    world.clock.shift(days=10)
    return submission


async def test_second_review_is_rejected() -> None:
    world = World()
    submission = await submission_after_deadline(world)
    service = ReviewService(world.uow(), MOSCOW, world.clock)
    await service.create(world.professor, submission.id, REVIEW)
    second = service.create(world.admin, submission.id, REVIEW)
    assert await error_code(second) == "REVIEW_ALREADY_EXISTS"


async def test_student_can_not_grade_own_work() -> None:
    world = World()
    submission = await submission_after_deadline(world)
    service = ReviewService(world.uow(), MOSCOW, world.clock)
    create = service.create(world.student, submission.id, REVIEW)
    assert await error_code(create) == "COURSE_ACCESS_FORBIDDEN"
    await service.create(world.professor, submission.id, REVIEW)
    update = service.update(world.student, submission.id, ReviewChanges(mark=10))
    assert await error_code(update) == "COURSE_ACCESS_FORBIDDEN"
    assert (await service.get(world.student, submission.id)).mark == 7


@pytest.mark.parametrize(
    ("field", "value"),
    [("mark", 0), ("feedback", "")],
)
async def test_update_changes_only_given_field(field: str, value: Any) -> None:
    world = World()
    submission = await submission_after_deadline(world)
    service = ReviewService(world.uow(), MOSCOW, world.clock)
    review = await service.create(world.professor, submission.id, REVIEW)
    before = {**vars(review)}
    world.clock.shift(hours=1)
    changes = replace(ReviewChanges(), **{field: value})
    updated = await service.update(world.professor, submission.id, changes)
    assert vars(updated) == before | {field: value, "updated_at": world.clock()}
