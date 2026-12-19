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
from src.application.queries import PageQuery
from src.domain.enums import CourseStatus, Role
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


async def test_teacher_creates_assignment() -> None:
    world = World()
    service = AssignmentService(world.uow(), world.clock)
    created = await service.create(
        world.professor, new_assignment(await world.course())
    )
    assert created.created_at == created.updated_at == world.clock()
    assert (await service.get(world.student, created.id)).title == "Новая лаба"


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
    [
        ("title", "Другое название"),
        ("description", "Другое описание"),
        ("attempts_limit", 10),
        ("date_start", date(2026, 12, 5)),
        ("date_end", date(2026, 12, 31)),
        ("materials_url", "https://example.com/lab.pdf"),
    ],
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


async def test_delete() -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    service = AssignmentService(world.uow(), world.clock)
    by_student = service.delete(world.student, assignment.id)
    assert await error_code(by_student) == "COURSE_ACCESS_FORBIDDEN"
    await service.delete(world.professor, assignment.id)
    missing = service.delete(world.professor, assignment.id)
    assert await error_code(missing) == "ASSIGNMENT_NOT_FOUND"


async def test_list_contains_only_visible_courses() -> None:
    world = World()
    active = await world.assignment(await world.course())
    draft = await world.assignment(await world.course(CourseStatus.DRAFT))
    service = AssignmentService(world.uow(), world.clock)

    async def ids(principal: Principal) -> set[object]:
        page = await service.list_assignments(principal, None, PageQuery())
        return {item.id for item in page.items}

    assert await ids(world.professor) == {active.id, draft.id}
    assert await ids(world.student) == {active.id}
    page = await service.list_assignments(world.student, draft.course_id, PageQuery())
    assert page.items == []
