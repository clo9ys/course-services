from datetime import UTC, date, datetime

import pytest

from src.application.courses import CourseChanges, CourseService, NewCourse
from src.application.queries import PageQuery, SubmissionFilter
from src.application.reviews import NewReview, ReviewService
from src.application.submissions import SubmissionService
from src.domain.enums import CourseStatus, ReviewStatus, SubmissionStatus
from src.domain.errors import AccessDeniedError, ConflictError
from src.domain.models import Assignment
from tests.unit.fakes import MOSCOW, World


async def test_course_is_created_as_draft() -> None:
    world = World()
    service = CourseService(world.uow(), world.clock)
    course = await service.create(
        world.admin,
        NewCourse(
            title="Backend-разработка на Python",
            description="Курс по проектированию backend-сервисов",
            teacher_id=world.professor.user_id,
        ),
    )
    assert course.status is CourseStatus.DRAFT
    assert course.created_at == course.updated_at == world.clock()


async def test_only_admin_creates_course() -> None:
    world = World()
    service = CourseService(world.uow(), world.clock)
    with pytest.raises(AccessDeniedError):
        await service.create(
            world.professor,
            NewCourse(title="t", description="d", teacher_id=world.professor.user_id),
        )


async def test_professor_can_not_reassign_course() -> None:
    world = World()
    course = await world.course()
    service = CourseService(world.uow(), world.clock)
    with pytest.raises(AccessDeniedError) as error:
        await service.update(
            world.professor, course.id, CourseChanges(teacher_id=world.admin.user_id)
        )
    assert error.value.code == "TEACHER_CHANGE_FORBIDDEN"


async def test_student_sees_only_published_enrolled_courses() -> None:
    world = World()
    active = await world.course()
    await world.course(CourseStatus.DRAFT)
    page = await CourseService(world.uow()).list_courses(
        world.student, None, PageQuery()
    )
    assert [c.id for c in page.items] == [active.id]


async def submit(world: World, assignment: Assignment) -> SubmissionStatus:
    service = SubmissionService(world.uow(), MOSCOW, world.clock)
    submission = await service.create(world.student, assignment.id, "https://git/x")
    return submission.status


async def test_submission_creates_outbox_message_in_same_transaction() -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    assert await submit(world, assignment) is SubmissionStatus.SUBMITTED
    async with world.uow() as uow:
        messages = await uow.outbox.get_due(world.clock(), 10)
        page = await uow.submissions.get_page(SubmissionFilter(), PageQuery())
    assert len(messages) == 1
    assert messages[0].payload["submission_id"] == str(page.items[0].id)


async def test_failed_submission_leaves_no_outbox_message() -> None:
    world = World()
    assignment = await world.assignment(await world.course(), attempts_limit=3)
    for _ in range(3):
        await submit(world, assignment)
    with pytest.raises(ConflictError):
        await submit(world, assignment)
    async with world.uow() as uow:
        assert len(await uow.outbox.get_due(world.clock(), 10)) == 3


@pytest.mark.parametrize(
    ("moment", "is_open"),
    [
        (datetime(2026, 12, 15, 20, 59, tzinfo=UTC), True),
        (datetime(2026, 12, 15, 21, 0, tzinfo=UTC), False),
        (datetime(2026, 11, 30, 21, 0, tzinfo=UTC), True),
        (datetime(2026, 11, 30, 20, 59, tzinfo=UTC), False),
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
