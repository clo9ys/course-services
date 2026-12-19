from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.application.queries import PageQuery, SubmissionFilter
from src.domain.enums import SubmissionStatus
from src.web.deps import (
    CurrentUser,
    IdempotencyKey,
    ResourceId,
    StudentUser,
    SubmissionServiceDep,
    page_query,
    rate_limit,
)
from src.web.errors import error_responses
from src.web.schemas.base import page_payload
from src.web.schemas.submissions import (
    Artifact,
    Artifacts,
    Submission,
    SubmissionCreate,
    Submissions,
)

router = APIRouter(
    prefix="/api/v1/submissions",
    tags=["Submissions"],
    dependencies=[Depends(rate_limit("api"))],
)

SubmissionsPage = Annotated[
    PageQuery,
    Depends(page_query(("submitted_at", "status"), "submitted_at:desc")),
]


@router.get(
    "",
    summary="Получить список сдач",
    responses=error_responses(401, 422, 429),
)
async def list_submissions(
    principal: CurrentUser,
    service: SubmissionServiceDep,
    query: SubmissionsPage,
    assignment_id: Annotated[UUID | None, Query()] = None,
    student_id: Annotated[UUID | None, Query()] = None,
    submission_status: Annotated[SubmissionStatus | None, Query(alias="status")] = None,
) -> Submissions:
    filter_ = SubmissionFilter(
        assignment_id=assignment_id, student_id=student_id, status=submission_status
    )
    page = await service.list_submissions(principal, filter_, query)
    return Submissions.model_validate(page_payload(page))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Отправить решение на проверку",
    dependencies=[Depends(rate_limit("submissions"))],
    responses=error_responses(401, 403, 404, 409, 422, 429),
)
async def create_submission(
    principal: StudentUser,
    _: IdempotencyKey,
    body: SubmissionCreate,
    service: SubmissionServiceDep,
) -> Submission:
    submission = await service.create(
        principal, body.assignment_id, str(body.repository_url)
    )
    return Submission.model_validate(submission)


@router.get(
    "/{id}",
    summary="Получить сдачу",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def get_submission(
    submission_id: ResourceId, principal: CurrentUser, service: SubmissionServiceDep
) -> Submission:
    return Submission.model_validate(await service.get(principal, submission_id))


@router.get(
    "/{id}/artifacts",
    summary="Получить артефакты сдачи",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def get_artifacts(
    submission_id: ResourceId, principal: CurrentUser, service: SubmissionServiceDep
) -> Artifacts:
    artifacts = await service.get_artifacts(principal, submission_id)
    return Artifacts(
        submission_id=submission_id,
        data=[Artifact.model_validate(artifact) for artifact in artifacts],
    )
