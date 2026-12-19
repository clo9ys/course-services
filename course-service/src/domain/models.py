from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from src.domain.enums import CourseStatus, ReviewStatus, ReviewType, SubmissionStatus
from src.domain.errors import ConflictError, InvalidDataError


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class Student:
    full_name: str
    email: str
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class Course:
    title: str
    description: str
    teacher_id: UUID
    status: CourseStatus = CourseStatus.DRAFT
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)


@dataclass
class Assignment:
    course_id: UUID
    title: str
    attempts_limit: int
    date_start: date
    date_end: date
    description: str = ""
    materials_url: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)

    def check_dates(self) -> None:
        if self.date_end < self.date_start:
            raise InvalidDataError(
                "ASSIGNMENT_DATES_INVALID", "Дедлайн не может быть раньше начала"
            )

    def is_open(self, moment: datetime, tz: ZoneInfo) -> bool:
        return self.date_start <= moment.astimezone(tz).date() <= self.date_end

    def deadline_passed(self, moment: datetime, tz: ZoneInfo) -> bool:
        return moment.astimezone(tz).date() > self.date_end


@dataclass
class Submission:
    assignment_id: UUID
    student_id: UUID
    attempt: int
    repository_url: str
    status: SubmissionStatus = SubmissionStatus.SUBMITTED
    artifacts_url: str | None = None
    review_id: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    submitted_at: datetime = field(default_factory=utcnow)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)

    def start_check(self, moment: datetime) -> bool:
        if self.status is not SubmissionStatus.SUBMITTED:
            return False
        self.status = SubmissionStatus.PROCESSING
        self.updated_at = moment
        return True

    def finish_check(
        self, status: SubmissionStatus, artifacts_url: str | None, moment: datetime
    ) -> None:
        if status not in (SubmissionStatus.COMPLETED, SubmissionStatus.FAILED):
            raise InvalidDataError(
                "CHECK_STATUS_INVALID",
                "Проверка завершается статусом COMPLETED или FAILED",
            )
        if self.status in (SubmissionStatus.COMPLETED, SubmissionStatus.FAILED):
            raise ConflictError(
                "SUBMISSION_ALREADY_CHECKED", "Проверка сдачи уже завершена"
            )
        self.status = status
        self.artifacts_url = artifacts_url
        self.updated_at = moment


@dataclass
class Artifact:
    submission_id: UUID
    name: str
    url: str
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class Review:
    submission_id: UUID
    mark: float
    status: ReviewStatus
    type: ReviewType = ReviewType.MANUAL
    feedback: str = ""
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)
