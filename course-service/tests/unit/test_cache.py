import pytest

from src.application.assignments import AssignmentChanges, AssignmentService
from src.application.courses import CourseChanges, CourseService
from src.domain.enums import CourseStatus
from src.domain.errors import AccessDeniedError, NotFoundError
from src.domain.models import Assignment, Course
from tests.unit.fakes import MemoryCache, World


async def test_second_read_comes_from_cache() -> None:
    world = World()
    course = await world.course()
    cache = MemoryCache[Course]()
    service = CourseService(world.uow(), world.clock, cache)
    await service.get(world.admin, course.id)
    world.storage.state.courses.clear()
    assert (await service.get(world.admin, course.id)).id == course.id
    assert cache.hits == 1


async def test_update_evicts_course() -> None:
    world = World()
    course = await world.course()
    cache = MemoryCache[Course]()
    service = CourseService(world.uow(), world.clock, cache)
    await service.get(world.admin, course.id)
    changes = CourseChanges(status=CourseStatus.CLOSED)
    await service.update(world.professor, course.id, changes)
    assert cache.items == {}
    fresh = await service.get(world.admin, course.id)
    assert fresh.status is CourseStatus.CLOSED


async def test_failed_update_keeps_cache() -> None:
    world = World()
    course = await world.course()
    cache = MemoryCache[Course]()
    service = CourseService(world.uow(), world.clock, cache)
    await service.get(world.admin, course.id)
    with pytest.raises(AccessDeniedError):
        await service.update(world.student, course.id, CourseChanges(title="x"))
    assert course.id in cache.items


async def test_delete_evicts_course() -> None:
    world = World()
    course = await world.course()
    cache = MemoryCache[Course]()
    service = CourseService(world.uow(), world.clock, cache)
    await service.get(world.admin, course.id)
    await service.delete(world.admin, course.id)
    with pytest.raises(NotFoundError):
        await service.get(world.admin, course.id)


async def test_cached_course_still_requires_access() -> None:
    world = World()
    stranger = World().student
    course = await world.course()
    service = CourseService(world.uow(), world.clock, MemoryCache[Course]())
    await service.get(world.admin, course.id)
    with pytest.raises(AccessDeniedError):
        await service.get(stranger, course.id)


async def test_assignment_cache_is_evicted_on_update() -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    cache = MemoryCache[Assignment]()
    service = AssignmentService(world.uow(), world.clock, cache, MemoryCache[Course]())
    await service.get(world.student, assignment.id)
    await service.update(
        world.professor, assignment.id, AssignmentChanges(attempts_limit=7)
    )
    assert (await service.get(world.student, assignment.id)).attempts_limit == 7
