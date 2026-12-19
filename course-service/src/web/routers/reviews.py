from fastapi import APIRouter, Depends, status

from src.application.reviews import NewReview, ReviewChanges
from src.web.deps import (
    CurrentUser,
    IdempotencyKey,
    ResourceId,
    ReviewServiceDep,
    StaffUser,
    rate_limit,
)
from src.web.errors import error_responses
from src.web.schemas.reviews import Review, ReviewCreate, ReviewUpdate

router = APIRouter(
    prefix="/api/v1/submissions",
    tags=["Reviews"],
    dependencies=[Depends(rate_limit("api"))],
)


@router.get(
    "/{id}/review",
    summary="Получить проверку сдачи",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def get_review(
    submission_id: ResourceId, principal: CurrentUser, service: ReviewServiceDep
) -> Review:
    return Review.model_validate(await service.get(principal, submission_id))


@router.post(
    "/{id}/review",
    status_code=status.HTTP_201_CREATED,
    summary="Выставить оценку",
    responses=error_responses(401, 403, 404, 409, 422, 429),
)
async def create_review(
    submission_id: ResourceId,
    principal: StaffUser,
    _: IdempotencyKey,
    body: ReviewCreate,
    service: ReviewServiceDep,
) -> Review:
    review = await service.create(
        principal,
        submission_id,
        NewReview(mark=body.mark, status=body.status, feedback=body.feedback),
    )
    return Review.model_validate(review)


@router.patch(
    "/{id}/review",
    summary="Изменить оценку",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def update_review(
    submission_id: ResourceId,
    principal: StaffUser,
    body: ReviewUpdate,
    service: ReviewServiceDep,
) -> Review:
    changes = ReviewChanges(mark=body.mark, status=body.status, feedback=body.feedback)
    return Review.model_validate(
        await service.update(principal, submission_id, changes)
    )
