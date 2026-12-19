import pytest

from src.application.courses import CourseChanges, CourseService
from src.domain.enums import CourseStatus
from src.domain.errors import AccessDeniedError
from src.domain.models import Course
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


async def test_cached_course_still_requires_access() -> None:
    world = World()
    stranger = World().student
    course = await world.course()
    service = CourseService(world.uow(), world.clock, MemoryCache[Course]())
    await service.get(world.admin, course.id)
    with pytest.raises(AccessDeniedError):
        await service.get(stranger, course.id)
