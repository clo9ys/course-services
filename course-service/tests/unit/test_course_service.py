from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest

from src.application.courses import CourseChanges, CourseService
from src.application.queries import PageQuery
from src.domain.enums import CourseStatus
from tests.unit.fakes import World, error_code


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "Новое название курса"),
        ("description", "Новое описание курса"),
        ("status", CourseStatus.CLOSED),
    ],
)
async def test_update_changes_only_given_field(field: str, value: Any) -> None:
    world = World()
    course = await world.course()
    before = {**vars(course)}
    service = CourseService(world.uow(), world.clock)
    changes = replace(CourseChanges(), **{field: value})
    updated = await service.update(world.professor, course.id, changes)
    assert vars(updated) == before | {field: value, "updated_at": world.clock()}


async def test_admin_reassigns_teacher() -> None:
    world = World()
    course = await world.course()
    teacher = uuid4()
    service = CourseService(world.uow(), world.clock)
    await service.update(world.admin, course.id, CourseChanges(teacher_id=teacher))
    update = service.update(world.professor, course.id, CourseChanges(title="x"))
    assert await error_code(update) == "COURSE_ACCESS_FORBIDDEN"


async def test_teacher_may_send_own_id() -> None:
    world = World()
    course = await world.course()
    changes = CourseChanges(teacher_id=world.professor.user_id)
    service = CourseService(world.uow(), world.clock)
    assert await error_code(service.update(world.professor, course.id, changes)) is None


async def test_missing_course() -> None:
    world = World()
    service = CourseService(world.uow(), world.clock)
    missing = uuid4()
    for operation in (
        service.get(world.admin, missing),
        service.update(world.admin, missing, CourseChanges(title="x")),
        service.delete(world.admin, missing),
        service.get_student_ids(world.admin, missing),
        service.enroll(world.admin, missing, uuid4()),
        service.unenroll(world.admin, missing, uuid4()),
    ):
        assert await error_code(operation) == "COURSE_NOT_FOUND"


async def test_only_admin_deletes_and_enrolls() -> None:
    world = World()
    course = await world.course()
    service = CourseService(world.uow(), world.clock)
    for operation in (
        service.delete(world.professor, course.id),
        service.enroll(world.professor, course.id, uuid4()),
        service.unenroll(world.professor, course.id, world.student.user_id),
        service.get_student_ids(world.student, course.id),
    ):
        assert await error_code(operation) == "ACCESS_FORBIDDEN"


async def test_enrollment_lifecycle() -> None:
    world = World()
    course = await world.course()
    student = world.student.user_id
    service = CourseService(world.uow(), world.clock)
    again = service.enroll(world.admin, course.id, student)
    assert await error_code(again) == "STUDENT_ALREADY_ENROLLED"
    await service.unenroll(world.admin, course.id, student)
    assert await service.get_student_ids(world.professor, course.id) == []
    repeat = service.unenroll(world.admin, course.id, student)
    assert await error_code(repeat) == "STUDENT_NOT_ENROLLED"
    assert await service.enroll(world.admin, course.id, student) == [student]


async def test_list_is_filtered_by_status() -> None:
    world = World()
    await world.course()
    draft = await world.course(CourseStatus.DRAFT)
    service = CourseService(world.uow(), world.clock)
    page = await service.list_courses(world.admin, CourseStatus.DRAFT, PageQuery())
    assert [course.id for course in page.items] == [draft.id]
