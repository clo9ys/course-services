from collections.abc import Awaitable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from src.application.messages import CheckRequest
from src.application.ports import ExternalServiceError
from src.application.principal import Principal
from src.domain.enums import CourseStatus, Role
from src.domain.errors import DomainError
from src.domain.models import Assignment, Course
from src.infrastructure.memory.uow import InMemoryStorage, InMemoryUnitOfWork
from src.infrastructure.redis.cache import Identified

MOSCOW = ZoneInfo("Europe/Moscow")


class FixedClock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment

    def shift(self, **kwargs: float) -> None:
        self.moment += timedelta(**kwargs)


@dataclass
class FakeGateway:
    fail_with: str | None = None
    requests: list[CheckRequest] = field(default_factory=list)

    async def start_check(self, request: CheckRequest) -> None:
        self.requests.append(request)
        if self.fail_with is not None:
            raise ExternalServiceError("code-coordinator", self.fail_with)


@dataclass
class World:
    storage: InMemoryStorage = field(default_factory=InMemoryStorage)
    clock: FixedClock = field(
        default_factory=lambda: FixedClock(datetime(2026, 12, 10, 9, tzinfo=UTC))
    )
    admin: Principal = field(default_factory=lambda: Principal(uuid4(), Role.ADMIN))
    professor: Principal = field(
        default_factory=lambda: Principal(uuid4(), Role.PROFESSOR)
    )
    student: Principal = field(default_factory=lambda: Principal(uuid4(), Role.STUDENT))

    def uow(self) -> InMemoryUnitOfWork:
        return InMemoryUnitOfWork(self.storage)

    async def course(self, status: CourseStatus = CourseStatus.ACTIVE) -> Course:
        course = Course(
            title="Backend-разработка на Python",
            description="Курс по проектированию backend-сервисов",
            teacher_id=self.professor.user_id,
            status=status,
        )
        async with self.uow() as uow:
            await uow.courses.add(course)
            await uow.enrollments.add(course.id, self.student.user_id)
        return course

    async def assignment(
        self,
        course: Course,
        date_start: date = date(2026, 12, 1),
        date_end: date = date(2026, 12, 15),
        attempts_limit: int = 3,
    ) -> Assignment:
        assignment = Assignment(
            course_id=course.id,
            title="Лабораторная работа",
            attempts_limit=attempts_limit,
            date_start=date_start,
            date_end=date_end,
        )
        async with self.uow() as uow:
            await uow.assignments.add(assignment)
        return assignment


class MemoryCache[T: Identified]:
    def __init__(self) -> None:
        self.items: dict[UUID, T] = {}
        self.hits = 0

    async def get(self, entity_id: UUID) -> T | None:
        found = self.items.get(entity_id)
        self.hits += found is not None
        return deepcopy(found)

    async def put(self, entity: T) -> None:
        self.items[entity.id] = deepcopy(entity)

    async def evict(self, entity_id: UUID) -> None:
        self.items.pop(entity_id, None)


async def error_code(operation: Awaitable[object]) -> str | None:
    try:
        await operation
    except DomainError as exc:
        return exc.code
    return None
