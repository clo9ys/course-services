from uuid import uuid4

import pytest

from src.application.principal import Principal
from src.application.queries import PageQuery, SubmissionFilter
from src.application.submissions import SubmissionService
from src.domain.enums import CourseStatus, Role, SubmissionStatus
from src.domain.models import Submission
from tests.unit.fakes import MOSCOW, World, error_code


def make_service(world: World) -> SubmissionService:
    return SubmissionService(world.uow(), MOSCOW, world.clock)


async def add_submission(world: World, student: Principal) -> Submission:
    assignment = await world.assignment(await world.course())
    submission = Submission(
        assignment_id=assignment.id,
        student_id=student.user_id,
        attempt=1,
        repository_url="https://git/x",
    )
    async with world.uow() as uow:
        await uow.submissions.add(submission)
    return submission


@pytest.mark.parametrize("role", [Role.ADMIN, Role.PROFESSOR])
async def test_only_student_submits(role: Role) -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    create = make_service(world).create(
        Principal(uuid4(), role), assignment.id, "https://git/x"
    )
    assert await error_code(create) == "ACCESS_FORBIDDEN"


@pytest.mark.parametrize("status", [CourseStatus.DRAFT, CourseStatus.CLOSED])
async def test_inactive_course_does_not_accept_solutions(status: CourseStatus) -> None:
    world = World()
    assignment = await world.assignment(await world.course(status))
    create = make_service(world).create(world.student, assignment.id, "https://git/x")
    assert await error_code(create) == "ASSIGNMENT_CLOSED"


async def test_stranger_can_not_submit() -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    stranger = Principal(uuid4(), Role.STUDENT)
    create = make_service(world).create(stranger, assignment.id, "https://git/x")
    assert await error_code(create) == "COURSE_NOT_ENROLLED"


async def test_attempts_are_counted_per_assignment() -> None:
    world = World()
    course = await world.course()
    first, second = await world.assignment(course), await world.assignment(course)
    service = make_service(world)
    attempts = [
        (await service.create(world.student, target.id, "https://git/x")).attempt
        for target in (first, first, second)
    ]
    assert attempts == [1, 2, 1]


async def test_student_can_not_list_foreign_submissions() -> None:
    world = World()
    mine = await add_submission(world, world.student)
    other = Principal(uuid4(), Role.STUDENT)
    foreign = await add_submission(world, other)
    service = make_service(world)
    filter_ = SubmissionFilter(student_id=other.user_id)
    page = await service.list_submissions(world.student, filter_, PageQuery())
    assert [item.id for item in page.items] == [mine.id]
    page = await service.list_submissions(world.professor, filter_, PageQuery())
    assert [item.id for item in page.items] == [foreign.id]


async def test_professor_sees_only_own_courses() -> None:
    world = World()
    await add_submission(world, world.student)
    stranger = Principal(uuid4(), Role.PROFESSOR)
    page = await make_service(world).list_submissions(
        stranger, SubmissionFilter(), PageQuery()
    )
    assert page.total == 0


async def test_list_is_filtered_by_status() -> None:
    world = World()
    await add_submission(world, world.student)
    service = make_service(world)
    for status, total in (
        (SubmissionStatus.SUBMITTED, 1),
        (SubmissionStatus.COMPLETED, 0),
    ):
        filter_ = SubmissionFilter(status=status)
        page = await service.list_submissions(world.admin, filter_, PageQuery())
        assert page.total == total


async def test_artifacts_are_private() -> None:
    world = World()
    submission = await add_submission(world, world.student)
    service = make_service(world)
    assert await service.get_artifacts(world.student, submission.id) == []
    stranger = Principal(uuid4(), Role.STUDENT)
    foreign = service.get_artifacts(stranger, submission.id)
    assert await error_code(foreign) == "SUBMISSION_ACCESS_FORBIDDEN"
    missing = service.get_artifacts(world.admin, uuid4())
    assert await error_code(missing) == "SUBMISSION_NOT_FOUND"
