from uuid import UUID
from zoneinfo import ZoneInfo

from src.application.access import (
    ensure_can_view_submission,
    ensure_role,
    get_assignment,
    get_course,
    get_submission,
    visible_course_ids,
)
from src.application.messages import SUBMISSION_CREATED, OutboxMessage
from src.application.ports import Clock, UnitOfWork
from src.application.principal import Principal
from src.application.queries import Page, PageQuery, SubmissionFilter
from src.domain.enums import CourseStatus, SubmissionStatus
from src.domain.errors import AccessDeniedError, ConflictError
from src.domain.models import Artifact, Submission, utcnow


class SubmissionService:
    def __init__(self, uow: UnitOfWork, tz: ZoneInfo, clock: Clock = utcnow) -> None:
        self._uow = uow
        self._tz = tz
        self._clock = clock

    async def list_submissions(
        self,
        principal: Principal,
        filter_: SubmissionFilter,
        query: PageQuery,
    ) -> Page[Submission]:
        async with self._uow as uow:
            if principal.is_student:
                filter_ = SubmissionFilter(
                    assignment_id=filter_.assignment_id,
                    student_id=principal.user_id,
                    status=filter_.status,
                )
            elif principal.is_professor:
                filter_ = SubmissionFilter(
                    assignment_id=filter_.assignment_id,
                    student_id=filter_.student_id,
                    status=filter_.status,
                    course_ids=await visible_course_ids(uow, principal),
                )
            return await uow.submissions.get_page(filter_, query)

    async def create(
        self, principal: Principal, assignment_id: UUID, repository_url: str
    ) -> Submission:
        ensure_role(principal.is_student)
        async with self._uow as uow:
            assignment = await get_assignment(uow, assignment_id)
            course = await get_course(uow, assignment.course_id)
            if not await uow.enrollments.exists(course.id, principal.user_id):
                raise AccessDeniedError(
                    "COURSE_NOT_ENROLLED", "Студент не записан на этот курс"
                )
            now = self._clock()
            if course.status is not CourseStatus.ACTIVE or not assignment.is_open(
                now, self._tz
            ):
                raise ConflictError(
                    "ASSIGNMENT_CLOSED", "Приём решений не начался или дедлайн прошёл"
                )
            used = await uow.submissions.count_attempts(
                assignment.id, principal.user_id
            )
            if used >= assignment.attempts_limit:
                raise ConflictError(
                    "SUBMISSION_ATTEMPTS_EXCEEDED",
                    "Превышено количество попыток отправки",
                )
            submission = Submission(
                assignment_id=assignment.id,
                student_id=principal.user_id,
                attempt=used + 1,
                repository_url=repository_url,
                status=SubmissionStatus.SUBMITTED,
                submitted_at=now,
                created_at=now,
                updated_at=now,
            )
            await uow.submissions.add(submission)
            await uow.outbox.add(
                OutboxMessage(
                    topic=SUBMISSION_CREATED,
                    payload={
                        "submission_id": str(submission.id),
                        "repository_url": repository_url,
                    },
                    next_attempt_at=now,
                    created_at=now,
                )
            )
        return submission

    async def get(self, principal: Principal, submission_id: UUID) -> Submission:
        async with self._uow as uow:
            submission = await get_submission(uow, submission_id)
            await ensure_can_view_submission(uow, principal, submission)
            return submission

    async def get_artifacts(
        self, principal: Principal, submission_id: UUID
    ) -> list[Artifact]:
        async with self._uow as uow:
            submission = await get_submission(uow, submission_id)
            await ensure_can_view_submission(uow, principal, submission)
            return await uow.artifacts.get_for_submission(submission_id)
