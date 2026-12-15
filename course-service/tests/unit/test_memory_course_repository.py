from uuid import UUID, uuid4

import pytest

from src.application.queries import CourseFilter, PageQuery
from src.domain.enums import CourseStatus
from src.domain.models import Course
from src.infrastructure.memory.repositories import InMemoryCourseRepository
from src.infrastructure.memory.state import InMemoryState


def make_course(
    teacher_id: UUID | None = None, status: CourseStatus = CourseStatus.DRAFT
) -> Course:
    return Course(
        title="Backend-разработка на Python",
        description="Курс по проектированию backend-сервисов",
        teacher_id=teacher_id or uuid4(),
        status=status,
    )


@pytest.fixture
def repo() -> InMemoryCourseRepository:
    return InMemoryCourseRepository(InMemoryState())


async def test_add_and_get(repo: InMemoryCourseRepository) -> None:
    course = make_course()
    await repo.add(course)
    assert await repo.get(course.id) == course


async def test_get_missing_returns_none(repo: InMemoryCourseRepository) -> None:
    assert await repo.get(uuid4()) is None


async def test_update(repo: InMemoryCourseRepository) -> None:
    course = make_course()
    await repo.add(course)
    course.status = CourseStatus.ACTIVE
    await repo.update(course)
    stored = await repo.get(course.id)
    assert stored is not None and stored.status is CourseStatus.ACTIVE


async def test_delete(repo: InMemoryCourseRepository) -> None:
    course = make_course()
    await repo.add(course)
    assert await repo.delete(course.id) is True
    assert await repo.get(course.id) is None
    assert await repo.delete(course.id) is False


async def test_page_without_filter_returns_all(repo: InMemoryCourseRepository) -> None:
    for _ in range(3):
        await repo.add(make_course())
    page = await repo.get_page(CourseFilter(), PageQuery())
    assert page.total == 3 and len(page.items) == 3


async def test_page_filters(repo: InMemoryCourseRepository) -> None:
    teacher = uuid4()
    mine_draft = make_course(teacher_id=teacher)
    mine_active = make_course(teacher_id=teacher, status=CourseStatus.ACTIVE)
    other_active = make_course(status=CourseStatus.ACTIVE)
    for course in (mine_draft, mine_active, other_active):
        await repo.add(course)

    async def ids(filter_: CourseFilter) -> set[UUID]:
        page = await repo.get_page(filter_, PageQuery())
        return {c.id for c in page.items}

    assert await ids(CourseFilter(teacher_id=teacher)) == {
        mine_draft.id,
        mine_active.id,
    }
    assert await ids(CourseFilter(status=CourseStatus.ACTIVE)) == {
        mine_active.id,
        other_active.id,
    }
    assert await ids(CourseFilter(ids=frozenset({mine_draft.id}))) == {mine_draft.id}
    assert await ids(CourseFilter(teacher_id=teacher, exclude_draft=True)) == {
        mine_active.id
    }


async def test_page_pagination(repo: InMemoryCourseRepository) -> None:
    for _ in range(25):
        await repo.add(make_course())
    page = await repo.get_page(CourseFilter(), PageQuery(offset=20, limit=10))
    assert page.total == 25 and len(page.items) == 5
