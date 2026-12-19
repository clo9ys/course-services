from uuid import uuid4

from src.application.principal import Principal
from src.application.queries import PageQuery, SubmissionFilter
from src.application.submissions import SubmissionService
from src.domain.enums import CourseStatus, Role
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


async def test_inactive_course_does_not_accept_solutions() -> None:
    world = World()
    assignment = await world.assignment(await world.course(CourseStatus.CLOSED))
    create = make_service(world).create(world.student, assignment.id, "https://git/x")
    assert await error_code(create) == "ASSIGNMENT_CLOSED"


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
