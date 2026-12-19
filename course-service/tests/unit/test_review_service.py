from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest

from src.application.principal import Principal
from src.application.reviews import NewReview, ReviewChanges, ReviewService
from src.application.submissions import SubmissionService
from src.domain.enums import ReviewStatus, ReviewType, Role
from src.domain.models import Submission
from tests.unit.fakes import MOSCOW, World, error_code

REVIEW = NewReview(mark=7, status=ReviewStatus.PASSED, feedback="Хорошо")


async def submission_after_deadline(world: World) -> Submission:
    assignment = await world.assignment(await world.course())
    service = SubmissionService(world.uow(), MOSCOW, world.clock)
    submission = await service.create(world.student, assignment.id, "https://git/x")
    world.clock.shift(days=10)
    return submission


async def test_professor_review_is_manual() -> None:
    world = World()
    submission = await submission_after_deadline(world)
    service = ReviewService(world.uow(), MOSCOW, world.clock)
    review = await service.create(world.professor, submission.id, REVIEW)
    assert review.type is ReviewType.MANUAL
    assert await service.get(world.student, submission.id) == review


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


async def test_foreign_professor_has_no_access() -> None:
    world = World()
    submission = await submission_after_deadline(world)
    stranger = Principal(uuid4(), Role.PROFESSOR)
    service = ReviewService(world.uow(), MOSCOW, world.clock)
    for operation in (
        service.get(stranger, submission.id),
        service.create(stranger, submission.id, REVIEW),
        service.update(stranger, submission.id, ReviewChanges(mark=1)),
    ):
        assert await error_code(operation) == "COURSE_ACCESS_FORBIDDEN"


async def test_missing_review() -> None:
    world = World()
    submission = await submission_after_deadline(world)
    service = ReviewService(world.uow(), MOSCOW, world.clock)
    get = service.get(world.student, submission.id)
    assert await error_code(get) == "REVIEW_NOT_FOUND"
    update = service.update(world.professor, submission.id, ReviewChanges(mark=1))
    assert await error_code(update) == "REVIEW_NOT_FOUND"


@pytest.mark.parametrize(
    ("field", "value"),
    [("mark", 0), ("status", ReviewStatus.FAILED), ("feedback", "")],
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
