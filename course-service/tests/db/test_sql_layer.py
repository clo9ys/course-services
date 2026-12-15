from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import lazyload

from src.application.queries import PageQuery, SubmissionFilter
from src.domain.enums import CourseStatus, ReviewStatus
from src.domain.errors import ConflictError
from src.domain.models import Assignment, Course, Review, Submission
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.models import SubmissionModel
from src.infrastructure.db.uow import SqlAlchemyUnitOfWork
from tests.db.conftest import count_queries


async def seed(db: DatabaseManager, submissions: int) -> Assignment:
    course = Course(
        title="Backend-разработка на Python",
        description="Курс по проектированию backend-сервисов",
        teacher_id=uuid4(),
        status=CourseStatus.ACTIVE,
    )
    assignment = Assignment(
        course_id=course.id,
        title="Лабораторная работа",
        attempts_limit=10,
        date_start=date(2026, 12, 1),
        date_end=date(2026, 12, 15),
    )
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        await uow.courses.add(course)
        await uow.assignments.add(assignment)
        for attempt in range(1, submissions + 1):
            submission = Submission(
                assignment_id=assignment.id,
                student_id=uuid4(),
                attempt=attempt,
                repository_url="https://git/x",
            )
            await uow.submissions.add(submission)
            await uow.reviews.add(
                Review(submission_id=submission.id, mark=7, status=ReviewStatus.PASSED)
            )
    return assignment


async def test_n_plus_one_is_detected_with_lazy_loading(db: DatabaseManager) -> None:
    await seed(db, submissions=10)
    async with db.session_factory() as session:
        with count_queries(db.engine) as queries:
            statement = select(SubmissionModel).options(
                lazyload(SubmissionModel.review)
            )
            rows = list(await session.scalars(statement))
            for row in rows:
                await row.awaitable_attrs.review
    assert queries.count == 1 + 10


async def test_repository_loads_page_with_constant_queries(db: DatabaseManager) -> None:
    await seed(db, submissions=10)
    counts = []
    for limit in (1, 10):
        async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
            with count_queries(db.engine) as queries:
                page = await uow.submissions.get_page(
                    SubmissionFilter(), PageQuery(limit=limit)
                )
            assert all(item.review_id is not None for item in page.items)
            counts.append(queries.count)
    assert counts[0] == counts[1] == 3


async def test_relationship_is_never_loaded_implicitly(db: DatabaseManager) -> None:
    await seed(db, submissions=1)
    async with db.session_factory() as session:
        row = await session.scalar(select(SubmissionModel))
        assert row is not None
        assert "review" in inspect(row).unloaded
        with pytest.raises(InvalidRequestError):
            _ = row.review


async def test_parallel_update_raises_conflict(db: DatabaseManager) -> None:
    assignment = await seed(db, submissions=0)
    slow = SqlAlchemyUnitOfWork(db.session_factory)
    with pytest.raises(ConflictError) as error:
        async with slow:
            stale = await slow.assignments.get(assignment.id)
            assert stale is not None
            async with SqlAlchemyUnitOfWork(db.session_factory) as fast:
                fresh = await fast.assignments.get(assignment.id)
                assert fresh is not None
                fresh.title = "Правка первого преподавателя"
                await fast.assignments.update(fresh)
            stale.title = "Правка второго преподавателя"
            await slow.assignments.update(stale)
    assert error.value.code == "VERSION_CONFLICT"
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        stored = await uow.assignments.get(assignment.id)
    assert stored is not None and stored.title == "Правка первого преподавателя"


async def test_unique_attempt_is_protected_by_database(db: DatabaseManager) -> None:
    assignment = await seed(db, submissions=0)
    student = uuid4()
    with pytest.raises(ConflictError) as error:
        async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
            for _ in range(2):
                await uow.submissions.add(
                    Submission(
                        assignment_id=assignment.id,
                        student_id=student,
                        attempt=1,
                        repository_url="https://git/x",
                    )
                )
    assert error.value.code == "SUBMISSION_ATTEMPTS_EXCEEDED"
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        assert await uow.submissions.count_attempts(assignment.id, student) == 0


async def test_datetimes_are_returned_in_utc(db: DatabaseManager) -> None:
    moment = datetime(2026, 12, 16, 12, 30, tzinfo=UTC)
    course = Course(
        title="Backend-разработка на Python",
        description="Курс по проектированию backend-сервисов",
        teacher_id=uuid4(),
        created_at=moment,
        updated_at=moment,
    )
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        await uow.courses.add(course)
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        stored = await uow.courses.get(course.id)
    assert stored is not None
    assert stored.created_at == moment
    assert stored.created_at.tzinfo is not None


async def test_course_delete_cascades(db: DatabaseManager) -> None:
    assignment = await seed(db, submissions=2)
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        assert await uow.courses.delete(assignment.course_id)
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        page = await uow.submissions.get_page(SubmissionFilter(), PageQuery())
        assert await uow.assignments.get(assignment.id) is None
    assert page.total == 0
