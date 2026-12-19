from datetime import datetime
from uuid import UUID

from src.application.messages import OutboxMessage
from src.application.queries import (
    AssignmentFilter,
    CourseFilter,
    Page,
    PageQuery,
    SubmissionFilter,
)
from src.domain.enums import CourseStatus, SubmissionStatus
from src.domain.models import (
    Artifact,
    Assignment,
    Course,
    Review,
    Student,
    Submission,
    utcnow,
)
from src.infrastructure.memory.pagination import paginate
from src.infrastructure.memory.state import InMemoryState


class InMemoryStudentRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def add(self, student: Student) -> None:
        self._state.students[student.id] = student

    async def get(self, student_id: UUID) -> Student | None:
        return self._state.students.get(student_id)

    async def email_exists(self, email: str) -> bool:
        return any(s.email == email for s in self._state.students.values())

    async def get_page(self, query: PageQuery) -> Page[Student]:
        return paginate(self._state.students.values(), query)


def _course_matches(course: Course, filter_: CourseFilter) -> bool:
    return (
        (filter_.teacher_id is None or course.teacher_id == filter_.teacher_id)
        and (filter_.status is None or course.status == filter_.status)
        and (filter_.ids is None or course.id in filter_.ids)
        and not (filter_.exclude_draft and course.status is CourseStatus.DRAFT)
    )


class InMemoryCourseRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def add(self, course: Course) -> None:
        self._state.courses[course.id] = course

    async def get(self, course_id: UUID) -> Course | None:
        return self._state.courses.get(course_id)

    async def get_page(self, filter_: CourseFilter, query: PageQuery) -> Page[Course]:
        courses = [
            c for c in self._state.courses.values() if _course_matches(c, filter_)
        ]
        return paginate(courses, query)

    async def get_ids(self, filter_: CourseFilter) -> frozenset[UUID]:
        return frozenset(
            c.id for c in self._state.courses.values() if _course_matches(c, filter_)
        )

    async def update(self, course: Course) -> None:
        self._state.courses[course.id] = course

    async def delete(self, course_id: UUID) -> bool:
        return self._state.courses.pop(course_id, None) is not None


class InMemoryEnrollmentRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def add(self, course_id: UUID, student_id: UUID) -> None:
        self._state.enrollments.add((course_id, student_id))

    async def exists(self, course_id: UUID, student_id: UUID) -> bool:
        return (course_id, student_id) in self._state.enrollments

    async def delete(self, course_id: UUID, student_id: UUID) -> bool:
        if (course_id, student_id) not in self._state.enrollments:
            return False
        self._state.enrollments.remove((course_id, student_id))
        return True

    async def get_student_ids(self, course_id: UUID) -> list[UUID]:
        return sorted(s for c, s in self._state.enrollments if c == course_id)

    async def get_course_ids(self, student_id: UUID) -> frozenset[UUID]:
        return frozenset(c for c, s in self._state.enrollments if s == student_id)


class InMemoryAssignmentRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def add(self, assignment: Assignment) -> None:
        self._state.assignments[assignment.id] = assignment

    async def get(self, assignment_id: UUID) -> Assignment | None:
        return self._state.assignments.get(assignment_id)

    async def get_page(
        self, filter_: AssignmentFilter, query: PageQuery
    ) -> Page[Assignment]:
        assignments = [
            a
            for a in self._state.assignments.values()
            if (filter_.course_id is None or a.course_id == filter_.course_id)
            and (filter_.course_ids is None or a.course_id in filter_.course_ids)
        ]
        return paginate(assignments, query)

    async def update(self, assignment: Assignment) -> None:
        self._state.assignments[assignment.id] = assignment

    async def delete(self, assignment_id: UUID) -> bool:
        return self._state.assignments.pop(assignment_id, None) is not None


class InMemorySubmissionRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def add(self, submission: Submission) -> None:
        self._state.submissions[submission.id] = submission

    async def get(self, submission_id: UUID) -> Submission | None:
        return self._state.submissions.get(submission_id)

    async def get_page(
        self, filter_: SubmissionFilter, query: PageQuery
    ) -> Page[Submission]:
        submissions = [
            s for s in self._state.submissions.values() if self._matches(s, filter_)
        ]
        return paginate(submissions, query)

    async def count_attempts(self, assignment_id: UUID, student_id: UUID) -> int:
        return sum(
            1
            for s in self._state.submissions.values()
            if s.assignment_id == assignment_id and s.student_id == student_id
        )

    async def get_stuck(self, before: datetime, limit: int) -> list[Submission]:
        stuck = [
            s
            for s in self._state.submissions.values()
            if s.status is SubmissionStatus.PROCESSING and s.updated_at < before
        ]
        return sorted(stuck, key=lambda s: s.updated_at)[:limit]

    async def update(self, submission: Submission) -> None:
        self._state.submissions[submission.id] = submission

    def _matches(self, submission: Submission, filter_: SubmissionFilter) -> bool:
        if filter_.course_ids is not None:
            assignment = self._state.assignments.get(submission.assignment_id)
            if assignment is None or assignment.course_id not in filter_.course_ids:
                return False
        return (
            (
                filter_.assignment_id is None
                or submission.assignment_id == filter_.assignment_id
            )
            and (
                filter_.student_id is None
                or submission.student_id == filter_.student_id
            )
            and (filter_.status is None or submission.status == filter_.status)
        )


class InMemoryArtifactRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def add_many(self, artifacts: list[Artifact]) -> None:
        for artifact in artifacts:
            self._state.artifacts[artifact.id] = artifact

    async def get_for_submission(self, submission_id: UUID) -> list[Artifact]:
        return sorted(
            (
                a
                for a in self._state.artifacts.values()
                if a.submission_id == submission_id
            ),
            key=lambda a: a.created_at,
        )


class InMemoryReviewRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def add(self, review: Review) -> None:
        self._state.reviews[review.id] = review

    async def get_by_submission(self, submission_id: UUID) -> Review | None:
        return next(
            (
                r
                for r in self._state.reviews.values()
                if r.submission_id == submission_id
            ),
            None,
        )

    async def update(self, review: Review) -> None:
        self._state.reviews[review.id] = review


class InMemoryOutboxRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def add(self, message: OutboxMessage) -> None:
        self._state.outbox[message.id] = message

    async def claim_due(
        self, moment: datetime, limit: int, lease_until: datetime
    ) -> list[OutboxMessage]:
        due = [
            m
            for m in self._state.outbox.values()
            if m.processed_at is None and m.next_attempt_at <= moment
        ]
        claimed = sorted(due, key=lambda m: m.created_at)[:limit]
        for message in claimed:
            message.next_attempt_at = lease_until
        return claimed

    async def get(self, message_id: UUID) -> OutboxMessage | None:
        return self._state.outbox.get(message_id)

    async def update(self, message: OutboxMessage) -> None:
        self._state.outbox[message.id] = message

    async def delete_processed(self, before: datetime) -> int:
        old = [
            m.id
            for m in self._state.outbox.values()
            if m.processed_at is not None and m.processed_at < before
        ]
        for message_id in old:
            del self._state.outbox[message_id]
        return len(old)


class InMemoryInboxRepository:
    def __init__(self, state: InMemoryState) -> None:
        self._state = state

    async def exists(self, event_id: str) -> bool:
        return event_id in self._state.inbox

    async def add(self, event_id: str, source: str) -> None:
        self._state.inbox[event_id] = (source, utcnow())

    async def delete_received(self, before: datetime) -> int:
        old = [
            event_id
            for event_id, (_, received_at) in self._state.inbox.items()
            if received_at < before
        ]
        for event_id in old:
            del self._state.inbox[event_id]
        return len(old)
