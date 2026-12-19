from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, selectinload
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.orm.interfaces import ORMOption
from sqlalchemy.sql.functions import count

from src.application.messages import OutboxMessage
from src.application.queries import (
    AssignmentFilter,
    CourseFilter,
    Page,
    PageQuery,
    SubmissionFilter,
)
from src.domain.enums import CourseStatus, SubmissionStatus
from src.domain.errors import ConflictError, NotFoundError
from src.domain.models import (
    Artifact,
    Assignment,
    Course,
    Review,
    Student,
    Submission,
)
from src.infrastructure.db.base import Base
from src.infrastructure.db.models import (
    ArtifactModel,
    AssignmentModel,
    CourseModel,
    EnrollmentModel,
    InboxEventModel,
    OutboxMessageModel,
    ReviewModel,
    StudentModel,
    SubmissionModel,
)

SortColumns = dict[str, InstrumentedAttribute[Any]]


async def _flush(session: AsyncSession, conflict_code: str, message: str) -> None:
    try:
        await session.flush()
    except StaleDataError as exc:
        raise ConflictError(
            "VERSION_CONFLICT", "Данные изменились параллельно, повторите запрос"
        ) from exc
    except IntegrityError as exc:
        raise ConflictError(conflict_code, message) from exc


async def _paginate[M: Base](
    session: AsyncSession,
    statement: Select[M],
    query: PageQuery,
    sort_columns: SortColumns,
    tiebreaker: InstrumentedAttribute[Any],
) -> tuple[list[M], int]:
    counter = select(count()).select_from(statement.order_by(None).subquery())
    total = await session.scalar(counter) or 0
    column = sort_columns[query.sort_by]
    order = column.desc() if query.descending else column.asc()
    rows = await session.scalars(
        statement.order_by(order, tiebreaker).offset(query.offset).limit(query.limit)
    )
    return list(rows), total


class SqlRepository[M: Base]:
    model: type[M]

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._rows: dict[Any, M] = {}

    def _track(self, key: Any, row: M) -> M:
        self._rows[key] = row
        return row

    async def _load(self, key: Any, options: list[ORMOption] | None = None) -> M | None:
        row = self._rows.get(key)
        if row is None:
            row = await self._session.get(self.model, key, options=options)
            if row is not None:
                self._track(key, row)
        return row


def _to_student(row: StudentModel) -> Student:
    return Student(
        id=row.id,
        full_name=row.full_name,
        email=row.email,
        created_at=row.created_at,
    )


class SqlStudentRepository(SqlRepository[StudentModel]):
    model = StudentModel
    _sort_columns: SortColumns = {
        "created_at": StudentModel.created_at,
        "full_name": StudentModel.full_name,
        "email": StudentModel.email,
    }

    async def add(self, student: Student) -> None:
        row = StudentModel(
            id=student.id,
            full_name=student.full_name,
            email=student.email,
            created_at=student.created_at,
        )
        self._session.add(self._track(student.id, row))
        await _flush(
            self._session,
            "STUDENT_EMAIL_TAKEN",
            "Студент с такой почтой уже существует",
        )

    async def get(self, student_id: UUID) -> Student | None:
        row = await self._load(student_id)
        return None if row is None else _to_student(row)

    async def email_exists(self, email: str) -> bool:
        statement = select(StudentModel.id).where(StudentModel.email == email)
        return await self._session.scalar(statement) is not None

    async def get_page(self, query: PageQuery) -> Page[Student]:
        rows, total = await _paginate(
            self._session,
            select(StudentModel),
            query,
            self._sort_columns,
            StudentModel.id,
        )
        return Page(
            items=[_to_student(row) for row in rows],
            total=total,
            offset=query.offset,
            limit=query.limit,
        )


def _to_course(row: CourseModel) -> Course:
    return Course(
        id=row.id,
        title=row.title,
        description=row.description,
        teacher_id=row.teacher_id,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _fill_course(row: CourseModel, course: Course) -> None:
    row.title = course.title
    row.description = course.description
    row.teacher_id = course.teacher_id
    row.status = course.status
    row.updated_at = course.updated_at


def _course_conditions(filter_: CourseFilter) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if filter_.teacher_id is not None:
        conditions.append(CourseModel.teacher_id == filter_.teacher_id)
    if filter_.status is not None:
        conditions.append(CourseModel.status == filter_.status)
    if filter_.ids is not None:
        conditions.append(CourseModel.id.in_(filter_.ids))
    if filter_.exclude_draft:
        conditions.append(CourseModel.status != CourseStatus.DRAFT)
    return conditions


class SqlCourseRepository(SqlRepository[CourseModel]):
    model = CourseModel
    _sort_columns: SortColumns = {
        "created_at": CourseModel.created_at,
        "updated_at": CourseModel.updated_at,
        "title": CourseModel.title,
    }

    async def add(self, course: Course) -> None:
        row = self._track(
            course.id, CourseModel(id=course.id, created_at=course.created_at)
        )
        _fill_course(row, course)
        self._session.add(row)
        await _flush(self._session, "COURSE_EXISTS", "Курс уже существует")

    async def get(self, course_id: UUID) -> Course | None:
        row = await self._load(course_id)
        if row is None:
            return None
        return _to_course(row)

    async def get_page(self, filter_: CourseFilter, query: PageQuery) -> Page[Course]:
        statement = select(CourseModel).where(*_course_conditions(filter_))
        rows, total = await _paginate(
            self._session, statement, query, self._sort_columns, CourseModel.id
        )
        return Page(
            items=[_to_course(self._track(row.id, row)) for row in rows],
            total=total,
            offset=query.offset,
            limit=query.limit,
        )

    async def get_ids(self, filter_: CourseFilter) -> frozenset[UUID]:
        statement = select(CourseModel.id).where(*_course_conditions(filter_))
        return frozenset(await self._session.scalars(statement))

    async def update(self, course: Course) -> None:
        row = await self._load(course.id)
        if row is None:
            raise NotFoundError("COURSE_NOT_FOUND", "Курс не существует")
        _fill_course(row, course)
        await _flush(self._session, "COURSE_CONFLICT", "Курс не удалось сохранить")

    async def delete(self, course_id: UUID) -> bool:
        row = await self._load(course_id)
        if row is None:
            return False
        await self._session.delete(row)
        await _flush(self._session, "COURSE_CONFLICT", "Курс не удалось удалить")
        return True


class SqlEnrollmentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, course_id: UUID, student_id: UUID) -> None:
        self._session.add(EnrollmentModel(course_id=course_id, student_id=student_id))
        await _flush(
            self._session,
            "STUDENT_ALREADY_ENROLLED",
            "Студент уже записан на этот курс",
        )

    async def exists(self, course_id: UUID, student_id: UUID) -> bool:
        row = await self._session.get(EnrollmentModel, (course_id, student_id))
        return row is not None

    async def delete(self, course_id: UUID, student_id: UUID) -> bool:
        row = await self._session.get(EnrollmentModel, (course_id, student_id))
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.flush()
        return True

    async def get_student_ids(self, course_id: UUID) -> list[UUID]:
        statement = (
            select(EnrollmentModel.student_id)
            .where(EnrollmentModel.course_id == course_id)
            .order_by(EnrollmentModel.created_at, EnrollmentModel.student_id)
        )
        return list(await self._session.scalars(statement))

    async def get_course_ids(self, student_id: UUID) -> frozenset[UUID]:
        statement = select(EnrollmentModel.course_id).where(
            EnrollmentModel.student_id == student_id
        )
        return frozenset(await self._session.scalars(statement))


def _to_assignment(row: AssignmentModel) -> Assignment:
    return Assignment(
        id=row.id,
        course_id=row.course_id,
        title=row.title,
        description=row.description,
        attempts_limit=row.attempts_limit,
        date_start=row.date_start,
        date_end=row.date_end,
        materials_url=row.materials_url,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _fill_assignment(row: AssignmentModel, assignment: Assignment) -> None:
    row.course_id = assignment.course_id
    row.title = assignment.title
    row.description = assignment.description
    row.attempts_limit = assignment.attempts_limit
    row.date_start = assignment.date_start
    row.date_end = assignment.date_end
    row.materials_url = assignment.materials_url
    row.updated_at = assignment.updated_at


class SqlAssignmentRepository(SqlRepository[AssignmentModel]):
    model = AssignmentModel
    _sort_columns: SortColumns = {
        "created_at": AssignmentModel.created_at,
        "date_start": AssignmentModel.date_start,
        "date_end": AssignmentModel.date_end,
        "title": AssignmentModel.title,
    }

    async def add(self, assignment: Assignment) -> None:
        row = self._track(
            assignment.id,
            AssignmentModel(id=assignment.id, created_at=assignment.created_at),
        )
        _fill_assignment(row, assignment)
        self._session.add(row)
        await _flush(
            self._session, "ASSIGNMENT_INVALID", "Задание нарушает ограничения"
        )

    async def get(self, assignment_id: UUID) -> Assignment | None:
        row = await self._load(assignment_id)
        if row is None:
            return None
        return _to_assignment(row)

    async def get_page(
        self, filter_: AssignmentFilter, query: PageQuery
    ) -> Page[Assignment]:
        statement = select(AssignmentModel)
        if filter_.course_id is not None:
            statement = statement.where(AssignmentModel.course_id == filter_.course_id)
        if filter_.course_ids is not None:
            statement = statement.where(
                AssignmentModel.course_id.in_(filter_.course_ids)
            )
        rows, total = await _paginate(
            self._session, statement, query, self._sort_columns, AssignmentModel.id
        )
        return Page(
            items=[_to_assignment(self._track(row.id, row)) for row in rows],
            total=total,
            offset=query.offset,
            limit=query.limit,
        )

    async def update(self, assignment: Assignment) -> None:
        row = await self._load(assignment.id)
        if row is None:
            raise NotFoundError("ASSIGNMENT_NOT_FOUND", "Задание не существует")
        _fill_assignment(row, assignment)
        await _flush(
            self._session, "ASSIGNMENT_INVALID", "Задание нарушает ограничения"
        )

    async def delete(self, assignment_id: UUID) -> bool:
        row = await self._load(assignment_id)
        if row is None:
            return False
        await self._session.delete(row)
        await _flush(self._session, "ASSIGNMENT_CONFLICT", "Задание не удалось удалить")
        return True


def _to_submission(row: SubmissionModel) -> Submission:
    return Submission(
        id=row.id,
        assignment_id=row.assignment_id,
        student_id=row.student_id,
        attempt=row.attempt,
        repository_url=row.repository_url,
        status=row.status,
        artifacts_url=row.artifacts_url,
        review_id=row.review.id if row.review is not None else None,
        submitted_at=row.submitted_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SqlSubmissionRepository(SqlRepository[SubmissionModel]):
    model = SubmissionModel
    _sort_columns: SortColumns = {
        "submitted_at": SubmissionModel.submitted_at,
        "status": SubmissionModel.status,
        "created_at": SubmissionModel.created_at,
    }

    async def add(self, submission: Submission) -> None:
        row = SubmissionModel(
            id=submission.id,
            assignment_id=submission.assignment_id,
            student_id=submission.student_id,
            attempt=submission.attempt,
            repository_url=submission.repository_url,
            status=submission.status,
            artifacts_url=submission.artifacts_url,
            submitted_at=submission.submitted_at,
            created_at=submission.created_at,
            updated_at=submission.updated_at,
            review=None,
        )
        self._track(row.id, row)
        self._session.add(row)
        await _flush(
            self._session,
            "SUBMISSION_ATTEMPTS_EXCEEDED",
            "Попытка с таким номером уже отправлена",
        )

    async def get(self, submission_id: UUID) -> Submission | None:
        row = await self._load(
            submission_id, options=[selectinload(SubmissionModel.review)]
        )
        if row is None:
            return None
        return _to_submission(row)

    async def get_page(
        self, filter_: SubmissionFilter, query: PageQuery
    ) -> Page[Submission]:
        statement = select(SubmissionModel).options(
            selectinload(SubmissionModel.review)
        )
        if filter_.assignment_id is not None:
            statement = statement.where(
                SubmissionModel.assignment_id == filter_.assignment_id
            )
        if filter_.student_id is not None:
            statement = statement.where(
                SubmissionModel.student_id == filter_.student_id
            )
        if filter_.status is not None:
            statement = statement.where(SubmissionModel.status == filter_.status)
        if filter_.course_ids is not None:
            statement = statement.join(AssignmentModel).where(
                AssignmentModel.course_id.in_(filter_.course_ids)
            )
        rows, total = await _paginate(
            self._session, statement, query, self._sort_columns, SubmissionModel.id
        )
        return Page(
            items=[_to_submission(self._track(row.id, row)) for row in rows],
            total=total,
            offset=query.offset,
            limit=query.limit,
        )

    async def count_attempts(self, assignment_id: UUID, student_id: UUID) -> int:
        statement = select(count()).where(
            SubmissionModel.assignment_id == assignment_id,
            SubmissionModel.student_id == student_id,
        )
        return await self._session.scalar(statement) or 0

    async def get_stuck(self, before: datetime, limit: int) -> list[Submission]:
        statement = (
            select(SubmissionModel)
            .options(selectinload(SubmissionModel.review))
            .where(
                SubmissionModel.status == SubmissionStatus.PROCESSING,
                SubmissionModel.updated_at < before,
            )
            .order_by(SubmissionModel.updated_at)
            .limit(limit)
        )
        rows = await self._session.scalars(statement)
        return [_to_submission(self._track(row.id, row)) for row in rows]

    async def update(self, submission: Submission) -> None:
        row = await self._load(submission.id)
        if row is None:
            raise NotFoundError("SUBMISSION_NOT_FOUND", "Сдача не существует")
        row.status = submission.status
        row.artifacts_url = submission.artifacts_url
        row.updated_at = submission.updated_at
        await _flush(self._session, "SUBMISSION_CONFLICT", "Сдачу не удалось сохранить")


def _to_artifact(row: ArtifactModel) -> Artifact:
    return Artifact(
        id=row.id,
        submission_id=row.submission_id,
        name=row.name,
        url=row.url,
        created_at=row.created_at,
    )


class SqlArtifactRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_many(self, artifacts: list[Artifact]) -> None:
        self._session.add_all(
            ArtifactModel(
                id=artifact.id,
                submission_id=artifact.submission_id,
                name=artifact.name,
                url=artifact.url,
                created_at=artifact.created_at,
            )
            for artifact in artifacts
        )
        await _flush(self._session, "ARTIFACT_CONFLICT", "Артефакты не сохранены")

    async def get_for_submission(self, submission_id: UUID) -> list[Artifact]:
        statement = (
            select(ArtifactModel)
            .where(ArtifactModel.submission_id == submission_id)
            .order_by(ArtifactModel.created_at, ArtifactModel.name)
        )
        return [_to_artifact(row) for row in await self._session.scalars(statement)]


def _to_review(row: ReviewModel) -> Review:
    return Review(
        id=row.id,
        submission_id=row.submission_id,
        type=row.type,
        mark=row.mark,
        status=row.status,
        feedback=row.feedback,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SqlReviewRepository(SqlRepository[ReviewModel]):
    model = ReviewModel

    async def add(self, review: Review) -> None:
        row = ReviewModel(
            id=review.id,
            submission_id=review.submission_id,
            type=review.type,
            mark=review.mark,
            status=review.status,
            feedback=review.feedback,
            created_at=review.created_at,
            updated_at=review.updated_at,
        )
        self._session.add(self._track(row.id, row))
        await _flush(
            self._session,
            "REVIEW_ALREADY_EXISTS",
            "Сдача уже проверена, используйте PATCH",
        )

    async def get_by_submission(self, submission_id: UUID) -> Review | None:
        statement = select(ReviewModel).where(
            ReviewModel.submission_id == submission_id
        )
        row = await self._session.scalar(statement)
        if row is None:
            return None
        return _to_review(self._track(row.id, row))

    async def update(self, review: Review) -> None:
        row = await self._load(review.id)
        if row is None:
            raise NotFoundError("REVIEW_NOT_FOUND", "Сдача ещё не проверена")
        row.mark = review.mark
        row.status = review.status
        row.feedback = review.feedback
        row.updated_at = review.updated_at
        await _flush(self._session, "REVIEW_CONFLICT", "Оценку не удалось сохранить")


def _to_message(row: OutboxMessageModel) -> OutboxMessage:
    return OutboxMessage(
        id=row.id,
        topic=row.topic,
        payload=dict(row.payload),
        attempts=row.attempts,
        next_attempt_at=row.next_attempt_at,
        processed_at=row.processed_at,
        last_error=row.last_error,
        created_at=row.created_at,
    )


class SqlOutboxRepository(SqlRepository[OutboxMessageModel]):
    model = OutboxMessageModel

    async def add(self, message: OutboxMessage) -> None:
        self._session.add(
            OutboxMessageModel(
                id=message.id,
                topic=message.topic,
                payload=message.payload,
                attempts=message.attempts,
                next_attempt_at=message.next_attempt_at,
                processed_at=message.processed_at,
                last_error=message.last_error,
                created_at=message.created_at,
            )
        )
        await _flush(self._session, "OUTBOX_CONFLICT", "Событие не сохранено")

    async def claim_due(
        self, moment: datetime, limit: int, lease_until: datetime
    ) -> list[OutboxMessage]:
        statement = (
            select(OutboxMessageModel)
            .where(
                OutboxMessageModel.processed_at.is_(None),
                OutboxMessageModel.next_attempt_at <= moment,
            )
            .order_by(OutboxMessageModel.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        rows = list(await self._session.scalars(statement))
        for row in rows:
            row.next_attempt_at = lease_until
        await self._session.flush()
        return [_to_message(row) for row in rows]

    async def get(self, message_id: UUID) -> OutboxMessage | None:
        row = await self._load(message_id)
        if row is None:
            return None
        return _to_message(row)

    async def update(self, message: OutboxMessage) -> None:
        row = await self._load(message.id)
        if row is None:
            raise NotFoundError("OUTBOX_MESSAGE_NOT_FOUND", "Событие не найдено")
        row.attempts = message.attempts
        row.next_attempt_at = message.next_attempt_at
        row.processed_at = message.processed_at
        row.last_error = message.last_error
        await self._session.flush()

    async def delete_processed(self, before: datetime) -> int:
        statement = (
            delete(OutboxMessageModel)
            .where(OutboxMessageModel.processed_at < before)
            .returning(OutboxMessageModel.id)
        )
        return len(list(await self._session.scalars(statement)))


class SqlInboxRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def exists(self, event_id: str) -> bool:
        return await self._session.get(InboxEventModel, event_id) is not None

    async def add(self, event_id: str, source: str) -> None:
        self._session.add(InboxEventModel(event_id=event_id, source=source))
        await _flush(self._session, "EVENT_ALREADY_PROCESSED", "Событие уже обработано")

    async def delete_received(self, before: datetime) -> int:
        statement = (
            delete(InboxEventModel)
            .where(InboxEventModel.received_at < before)
            .returning(InboxEventModel.event_id)
        )
        return len(list(await self._session.scalars(statement)))
