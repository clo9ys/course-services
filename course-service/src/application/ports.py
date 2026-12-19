from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from src.application.messages import CheckRequest, OutboxMessage
from src.application.queries import (
    AssignmentFilter,
    CourseFilter,
    Page,
    PageQuery,
    SubmissionFilter,
)
from src.domain.models import (
    Artifact,
    Assignment,
    Course,
    Review,
    Student,
    Submission,
)

Clock = Callable[[], datetime]


class StudentRepository(Protocol):
    async def add(self, student: Student) -> None: ...

    async def get(self, student_id: UUID) -> Student | None: ...

    async def email_exists(self, email: str) -> bool: ...

    async def get_page(self, query: PageQuery) -> Page[Student]: ...


class CourseRepository(Protocol):
    async def add(self, course: Course) -> None: ...

    async def get(self, course_id: UUID) -> Course | None: ...

    async def get_page(
        self, filter_: CourseFilter, query: PageQuery
    ) -> Page[Course]: ...

    async def get_ids(self, filter_: CourseFilter) -> frozenset[UUID]: ...

    async def update(self, course: Course) -> None: ...

    async def delete(self, course_id: UUID) -> bool: ...


class EnrollmentRepository(Protocol):
    async def add(self, course_id: UUID, student_id: UUID) -> None: ...

    async def exists(self, course_id: UUID, student_id: UUID) -> bool: ...

    async def delete(self, course_id: UUID, student_id: UUID) -> bool: ...

    async def get_student_ids(self, course_id: UUID) -> list[UUID]: ...

    async def get_course_ids(self, student_id: UUID) -> frozenset[UUID]: ...


class AssignmentRepository(Protocol):
    async def add(self, assignment: Assignment) -> None: ...

    async def get(self, assignment_id: UUID) -> Assignment | None: ...

    async def get_page(
        self, filter_: AssignmentFilter, query: PageQuery
    ) -> Page[Assignment]: ...

    async def update(self, assignment: Assignment) -> None: ...

    async def delete(self, assignment_id: UUID) -> bool: ...


class SubmissionRepository(Protocol):
    async def add(self, submission: Submission) -> None: ...

    async def get(self, submission_id: UUID) -> Submission | None: ...

    async def get_page(
        self, filter_: SubmissionFilter, query: PageQuery
    ) -> Page[Submission]: ...

    async def count_attempts(self, assignment_id: UUID, student_id: UUID) -> int: ...

    async def get_stuck(self, before: datetime, limit: int) -> list[Submission]: ...

    async def update(self, submission: Submission) -> None: ...


class ArtifactRepository(Protocol):
    async def add_many(self, artifacts: list[Artifact]) -> None: ...

    async def get_for_submission(self, submission_id: UUID) -> list[Artifact]: ...


class ReviewRepository(Protocol):
    async def add(self, review: Review) -> None: ...

    async def get_by_submission(self, submission_id: UUID) -> Review | None: ...

    async def update(self, review: Review) -> None: ...


class OutboxRepository(Protocol):
    async def add(self, message: OutboxMessage) -> None: ...

    async def claim_due(
        self, moment: datetime, limit: int, lease_until: datetime
    ) -> list[OutboxMessage]: ...

    async def get(self, message_id: UUID) -> OutboxMessage | None: ...

    async def update(self, message: OutboxMessage) -> None: ...

    async def delete_processed(self, before: datetime) -> int: ...


class InboxRepository(Protocol):
    async def exists(self, event_id: str) -> bool: ...

    async def add(self, event_id: str, source: str) -> None: ...

    async def delete_received(self, before: datetime) -> int: ...


class UnitOfWork(ABC):
    students: StudentRepository
    courses: CourseRepository
    enrollments: EnrollmentRepository
    assignments: AssignmentRepository
    submissions: SubmissionRepository
    artifacts: ArtifactRepository
    reviews: ReviewRepository
    outbox: OutboxRepository
    inbox: InboxRepository

    async def __aenter__(self) -> Self:
        await self._begin()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if exc_type is None:
            await self._commit()
        else:
            await self._rollback()

    @abstractmethod
    async def _begin(self) -> None: ...

    @abstractmethod
    async def _commit(self) -> None: ...

    @abstractmethod
    async def _rollback(self) -> None: ...


class ExternalServiceError(Exception):
    def __init__(self, service: str, reason: str) -> None:
        super().__init__(f"{service}: {reason}")
        self.service = service
        self.reason = reason


class CodeCheckerGateway(Protocol):
    async def start_check(self, request: CheckRequest) -> None: ...
