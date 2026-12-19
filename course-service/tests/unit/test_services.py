from datetime import UTC, date, datetime

import pytest

from src.application.courses import CourseChanges, CourseService
from src.application.queries import PageQuery, SubmissionFilter
from src.application.reviews import NewReview, ReviewService
from src.application.submissions import SubmissionService
from src.domain.enums import ReviewStatus, SubmissionStatus
from src.domain.errors import AccessDeniedError, ConflictError
from src.domain.models import Assignment
from tests.unit.fakes import MOSCOW, World


async def test_professor_can_not_reassign_course() -> None:
    world = World()
    course = await world.course()
    service = CourseService(world.uow(), world.clock)
    with pytest.raises(AccessDeniedError) as error:
        await service.update(
            world.professor, course.id, CourseChanges(teacher_id=world.admin.user_id)
        )
    assert error.value.code == "TEACHER_CHANGE_FORBIDDEN"
    changes = CourseChanges(teacher_id=world.admin.user_id)
    updated = await service.update(world.admin, course.id, changes)
    assert updated.teacher_id == world.admin.user_id


async def submit(world: World, assignment: Assignment) -> SubmissionStatus:
    service = SubmissionService(world.uow(), MOSCOW, world.clock)
    submission = await service.create(world.student, assignment.id, "https://git/x")
    return submission.status


async def test_submission_creates_outbox_message_in_same_transaction() -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    assert await submit(world, assignment) is SubmissionStatus.SUBMITTED
    async with world.uow() as uow:
        page = await uow.submissions.get_page(SubmissionFilter(), PageQuery())
    messages = list(world.storage.state.outbox.values())
    assert len(messages) == 1
    assert messages[0].payload["submission_id"] == str(page.items[0].id)


async def test_failed_submission_leaves_no_outbox_message() -> None:
    world = World()
    assignment = await world.assignment(await world.course(), attempts_limit=3)
    for _ in range(3):
        await submit(world, assignment)
    with pytest.raises(ConflictError):
        await submit(world, assignment)
    assert len(world.storage.state.outbox) == 3


@pytest.mark.parametrize(
    ("moment", "is_open"),
    [
        (datetime(2026, 12, 15, 20, 59, tzinfo=UTC), True),
        (datetime(2026, 12, 15, 21, 0, tzinfo=UTC), False),
    ],
)
async def test_window_uses_moscow_time(moment: datetime, is_open: bool) -> None:
    world = World()
    world.clock.moment = moment
    assignment = await world.assignment(
        await world.course(), date(2026, 12, 1), date(2026, 12, 15)
    )
    if is_open:
        assert await submit(world, assignment) is SubmissionStatus.SUBMITTED
    else:
        with pytest.raises(ConflictError):
            await submit(world, assignment)


async def test_review_after_deadline() -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    service = SubmissionService(world.uow(), MOSCOW, world.clock)
    submission = await service.create(world.student, assignment.id, "https://git/x")
    reviews = ReviewService(world.uow(), MOSCOW, world.clock)
    data = NewReview(mark=9, status=ReviewStatus.PASSED)
    with pytest.raises(ConflictError):
        await reviews.create(world.professor, submission.id, data)
    world.clock.shift(days=6)
    review = await reviews.create(world.professor, submission.id, data)
    stored = await service.get(world.student, submission.id)
    assert stored.review_id == review.id
