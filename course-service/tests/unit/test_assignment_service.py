from dataclasses import replace
from datetime import date
from typing import Any
from uuid import uuid4

import pytest

from src.application.assignments import (
    AssignmentChanges,
    AssignmentService,
    NewAssignment,
)
from src.application.principal import Principal
from src.domain.enums import Role
from src.domain.models import Course
from tests.unit.fakes import World, error_code


def new_assignment(course: Course, end: date = date(2026, 12, 20)) -> NewAssignment:
    return NewAssignment(
        course_id=course.id,
        title="Новая лаба",
        attempts_limit=5,
        date_start=date(2026, 12, 10),
        date_end=end,
    )


async def test_create_is_rejected() -> None:
    world = World()
    course = await world.course()
    stranger = Principal(uuid4(), Role.PROFESSOR)
    service = AssignmentService(world.uow(), world.clock)
    foreign = service.create(stranger, new_assignment(course))
    assert await error_code(foreign) == "COURSE_ACCESS_FORBIDDEN"
    by_student = service.create(world.student, new_assignment(course))
    assert await error_code(by_student) == "COURSE_ACCESS_FORBIDDEN"
    wrong_dates = new_assignment(course, end=date(2026, 12, 9))
    invalid = service.create(world.professor, wrong_dates)
    assert await error_code(invalid) == "ASSIGNMENT_DATES_INVALID"
    assert world.storage.state.assignments == {}


@pytest.mark.parametrize(
    ("field", "value"),
    [("title", "Другое название"), ("date_end", date(2026, 12, 31))],
)
async def test_update_changes_only_given_field(field: str, value: Any) -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    before = {**vars(assignment)}
    service = AssignmentService(world.uow(), world.clock)
    changes = replace(AssignmentChanges(), **{field: value})
    updated = await service.update(world.professor, assignment.id, changes)
    assert vars(updated) == before | {field: value, "updated_at": world.clock()}


async def test_invalid_update_is_rolled_back() -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    service = AssignmentService(world.uow(), world.clock)
    changes = AssignmentChanges(title="Не сохранится", date_end=date(2026, 11, 1))
    update = service.update(world.professor, assignment.id, changes)
    assert await error_code(update) == "ASSIGNMENT_DATES_INVALID"
    stored = world.storage.state.assignments[assignment.id]
    assert stored.title == assignment.title
    assert stored.date_end == assignment.date_end
