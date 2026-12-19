from uuid import uuid4

import pytest

from src.application.access import (
    ensure_can_view_course,
    ensure_can_view_submission,
    ensure_teacher,
    visible_course_ids,
)
from src.application.principal import Principal
from src.domain.enums import CourseStatus, Role
from src.domain.errors import AccessDeniedError
from src.domain.models import Submission
from tests.unit.fakes import World, error_code


def actor(world: World, name: str) -> Principal:
    return {
        "admin": world.admin,
        "teacher": world.professor,
        "student": world.student,
        "other professor": Principal(uuid4(), Role.PROFESSOR),
        "other student": Principal(uuid4(), Role.STUDENT),
    }[name]


@pytest.mark.parametrize(
    ("who", "status", "code"),
    [
        ("admin", CourseStatus.DRAFT, None),
        ("teacher", CourseStatus.DRAFT, None),
        ("other professor", CourseStatus.ACTIVE, "COURSE_ACCESS_FORBIDDEN"),
        ("student", CourseStatus.DRAFT, "COURSE_ACCESS_FORBIDDEN"),
        ("student", CourseStatus.ACTIVE, None),
        ("student", CourseStatus.CLOSED, None),
        ("other student", CourseStatus.ACTIVE, "COURSE_NOT_ENROLLED"),
        ("other student", CourseStatus.DRAFT, "COURSE_NOT_ENROLLED"),
    ],
)
async def test_course_visibility(
    who: str, status: CourseStatus, code: str | None
) -> None:
    world = World()
    course = await world.course(status)
    async with world.uow() as uow:
        check = ensure_can_view_course(uow, actor(world, who), course)
        assert await error_code(check) == code


@pytest.mark.parametrize(
    ("who", "code"),
    [
        ("admin", None),
        ("teacher", None),
        ("student", None),
        ("other professor", "COURSE_ACCESS_FORBIDDEN"),
        ("other student", "SUBMISSION_ACCESS_FORBIDDEN"),
    ],
)
async def test_submission_visibility(who: str, code: str | None) -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    submission = Submission(
        assignment_id=assignment.id,
        student_id=world.student.user_id,
        attempt=1,
        repository_url="https://git/x",
    )
    async with world.uow() as uow:
        check = ensure_can_view_submission(uow, actor(world, who), submission)
        assert await error_code(check) == code


@pytest.mark.parametrize("who", ["student", "other student", "other professor"])
async def test_only_course_teacher_manages_course(who: str) -> None:
    world = World()
    course = await world.course()
    with pytest.raises(AccessDeniedError):
        ensure_teacher(actor(world, who), course)


async def test_student_with_teacher_id_is_not_a_teacher() -> None:
    world = World()
    course = await world.course()
    with pytest.raises(AccessDeniedError):
        ensure_teacher(Principal(course.teacher_id, Role.STUDENT), course)


async def test_visible_courses_by_role() -> None:
    world = World()
    active = await world.course()
    draft = await world.course(CourseStatus.DRAFT)
    async with world.uow() as uow:
        assert await visible_course_ids(uow, world.admin) is None
        assert await visible_course_ids(uow, world.professor) == frozenset(
            {active.id, draft.id}
        )
        assert await visible_course_ids(uow, world.student) == frozenset({active.id})
        stranger = actor(world, "other student")
        assert await visible_course_ids(uow, stranger) == frozenset()
