from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest

from src.application.courses import CourseChanges, CourseService
from src.domain.enums import CourseStatus
from tests.unit.fakes import World, error_code


@pytest.mark.parametrize(
    ("field", "value"),
    [("title", "Новое название курса"), ("status", CourseStatus.CLOSED)],
)
async def test_update_changes_only_given_field(field: str, value: Any) -> None:
    world = World()
    course = await world.course()
    before = {**vars(course)}
    service = CourseService(world.uow(), world.clock)
    changes = replace(CourseChanges(), **{field: value})
    updated = await service.update(world.professor, course.id, changes)
    assert vars(updated) == before | {field: value, "updated_at": world.clock()}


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
