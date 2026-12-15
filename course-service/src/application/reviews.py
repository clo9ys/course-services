from dataclasses import dataclass
from uuid import UUID
from zoneinfo import ZoneInfo

from src.application.access import (
    ensure_can_view_submission,
    ensure_teacher,
    get_submission,
)
from src.application.ports import Clock, UnitOfWork
from src.application.principal import Principal
from src.domain.enums import ReviewStatus, ReviewType
from src.domain.errors import ConflictError, NotFoundError
from src.domain.models import Review, utcnow


@dataclass(frozen=True)
class NewReview:
    mark: float
    status: ReviewStatus
    feedback: str = ""


@dataclass(frozen=True)
class ReviewChanges:
    mark: float | None = None
    status: ReviewStatus | None = None
    feedback: str | None = None


class ReviewService:
    def __init__(self, uow: UnitOfWork, tz: ZoneInfo, clock: Clock = utcnow) -> None:
        self._uow = uow
        self._tz = tz
        self._clock = clock

    async def get(self, principal: Principal, submission_id: UUID) -> Review:
        async with self._uow as uow:
            submission = await get_submission(uow, submission_id)
            await ensure_can_view_submission(uow, principal, submission)
            review = await uow.reviews.get_by_submission(submission_id)
            if review is None:
                raise NotFoundError("REVIEW_NOT_FOUND", "Сдача ещё не проверена")
            return review

    async def create(
        self, principal: Principal, submission_id: UUID, data: NewReview
    ) -> Review:
        async with self._uow as uow:
            submission = await get_submission(uow, submission_id)
            assignment, course = await ensure_can_view_submission(
                uow, principal, submission
            )
            ensure_teacher(principal, course)
            now = self._clock()
            if not assignment.deadline_passed(now, self._tz):
                raise ConflictError(
                    "REVIEW_BEFORE_DEADLINE",
                    "Оценку можно выставить только после дедлайна",
                )
            if await uow.reviews.get_by_submission(submission_id) is not None:
                raise ConflictError(
                    "REVIEW_ALREADY_EXISTS", "Сдача уже проверена, используйте PATCH"
                )
            review = Review(
                submission_id=submission_id,
                mark=data.mark,
                status=data.status,
                type=ReviewType.MANUAL,
                feedback=data.feedback,
                created_at=now,
                updated_at=now,
            )
            await uow.reviews.add(review)
            submission.review_id = review.id
            submission.updated_at = now
            await uow.submissions.update(submission)
        return review

    async def update(
        self, principal: Principal, submission_id: UUID, changes: ReviewChanges
    ) -> Review:
        async with self._uow as uow:
            submission = await get_submission(uow, submission_id)
            _, course = await ensure_can_view_submission(uow, principal, submission)
            ensure_teacher(principal, course)
            review = await uow.reviews.get_by_submission(submission_id)
            if review is None:
                raise NotFoundError("REVIEW_NOT_FOUND", "Сдача ещё не проверена")
            if changes.mark is not None:
                review.mark = changes.mark
            if changes.status is not None:
                review.status = changes.status
            if changes.feedback is not None:
                review.feedback = changes.feedback
            review.updated_at = self._clock()
            await uow.reviews.update(review)
            return review
