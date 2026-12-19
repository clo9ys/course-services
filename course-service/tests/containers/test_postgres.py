import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from src.application.messages import SUBMISSION_CREATED, OutboxMessage
from src.application.outbox import OutboxPolicy, OutboxProcessor
from src.application.principal import Principal
from src.application.queries import PageQuery, SubmissionFilter
from src.application.submissions import SubmissionService
from src.domain.enums import CourseStatus, Role
from src.domain.errors import ConflictError
from src.domain.models import Assignment, Course, Submission
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.uow import SqlAlchemyUnitOfWork
from tests.unit.fakes import MOSCOW, FakeGateway

MOMENT = datetime(2026, 12, 10, 9, tzinfo=UTC)


async def seed(db: DatabaseManager, student: Principal) -> Assignment:
    course = Course(
        title="Backend-разработка на Python",
        description="Курс по проектированию backend-сервисов",
        teacher_id=uuid4(),
        status=CourseStatus.ACTIVE,
    )
    assignment = Assignment(
        course_id=course.id,
        title="Лабораторная работа 8",
        attempts_limit=3,
        date_start=date(2026, 12, 1),
        date_end=date(2026, 12, 15),
    )
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        await uow.courses.add(course)
        await uow.enrollments.add(course.id, student.user_id)
        await uow.assignments.add(assignment)
    return assignment


async def test_parallel_submissions_never_exceed_limit(db: DatabaseManager) -> None:
    student = Principal(uuid4(), Role.STUDENT)
    assignment = await seed(db, student)

    async def submit() -> Submission:
        uow = SqlAlchemyUnitOfWork(db.session_factory)
        service = SubmissionService(uow, MOSCOW, lambda: MOMENT)
        return await service.create(student, assignment.id, "https://git/x")

    results = await asyncio.gather(
        *(submit() for _ in range(10)), return_exceptions=True
    )
    created = [r for r in results if isinstance(r, Submission)]
    failed = [r for r in results if not isinstance(r, Submission)]
    assert 1 <= len(created) <= 3
    assert len({s.attempt for s in created}) == len(created)
    assert all(isinstance(error, ConflictError) for error in failed)
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        page = await uow.submissions.get_page(
            SubmissionFilter(assignment_id=assignment.id), PageQuery()
        )
    assert page.total == len(created)


async def test_parallel_workers_deliver_each_message_once(db: DatabaseManager) -> None:
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        await uow.outbox.delete_processed(datetime.now(UTC) + timedelta(days=1))
        expected = set()
        for _ in range(20):
            message = OutboxMessage(
                topic=SUBMISSION_CREATED,
                payload={
                    "submission_id": str(uuid4()),
                    "repository_url": "https://git/x",
                },
            )
            expected.add(message.id)
            await uow.outbox.add(message)

    gateway = FakeGateway()
    workers = [
        OutboxProcessor(
            SqlAlchemyUnitOfWork(db.session_factory),
            gateway,
            OutboxPolicy(batch_size=50),
        )
        for _ in range(4)
    ]
    await asyncio.gather(*(worker.process_due() for worker in workers))
    delivered = [r.request_id for r in gateway.requests if r.request_id in expected]
    assert len(delivered) == 20
    assert set(delivered) == expected


async def test_optimistic_lock_on_postgres(db: DatabaseManager) -> None:
    assignment = await seed(db, Principal(uuid4(), Role.STUDENT))
    with pytest.raises(ConflictError) as error:
        async with SqlAlchemyUnitOfWork(db.session_factory) as slow:
            stale = await slow.assignments.get(assignment.id)
            assert stale is not None
            async with SqlAlchemyUnitOfWork(db.session_factory) as fast:
                fresh = await fast.assignments.get(assignment.id)
                assert fresh is not None
                fresh.title = "Первая правка"
                await fast.assignments.update(fresh)
            stale.title = "Вторая правка"
            await slow.assignments.update(stale)
    assert error.value.code == "VERSION_CONFLICT"
