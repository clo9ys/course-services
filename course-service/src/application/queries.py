from dataclasses import dataclass
from uuid import UUID

from src.domain.enums import CourseStatus, SubmissionStatus


@dataclass(frozen=True)
class PageQuery:
    offset: int = 0
    limit: int = 10
    sort_by: str = "created_at"
    descending: bool = True


@dataclass(frozen=True)
class Page[T]:
    items: list[T]
    total: int
    offset: int
    limit: int


@dataclass(frozen=True)
class CourseFilter:
    teacher_id: UUID | None = None
    status: CourseStatus | None = None
    ids: frozenset[UUID] | None = None
    exclude_draft: bool = False


@dataclass(frozen=True)
class AssignmentFilter:
    course_id: UUID | None = None
    course_ids: frozenset[UUID] | None = None


@dataclass(frozen=True)
class SubmissionFilter:
    assignment_id: UUID | None = None
    student_id: UUID | None = None
    status: SubmissionStatus | None = None
    course_ids: frozenset[UUID] | None = None
