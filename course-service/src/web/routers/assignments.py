from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.application.assignments import AssignmentChanges, NewAssignment
from src.application.queries import PageQuery
from src.web.deps import (
    AssignmentServiceDep,
    CurrentUser,
    IdempotencyKey,
    ResourceId,
    StaffUser,
    page_query,
    rate_limit,
)
from src.web.errors import error_responses
from src.web.schemas.assignments import (
    Assignment,
    AssignmentCreate,
    Assignments,
    AssignmentUpdate,
)
from src.web.schemas.base import page_payload

router = APIRouter(
    prefix="/api/v1/assignments",
    tags=["Assignments"],
    dependencies=[Depends(rate_limit("api"))],
)

AssignmentsPage = Annotated[
    PageQuery,
    Depends(
        page_query(("created_at", "date_start", "date_end", "title"), "date_end:asc")
    ),
]


@router.get(
    "",
    summary="Получить список заданий",
    responses=error_responses(401, 422, 429),
)
async def list_assignments(
    principal: CurrentUser,
    service: AssignmentServiceDep,
    query: AssignmentsPage,
    course_id: Annotated[UUID | None, Query(description="Фильтр по курсу")] = None,
) -> Assignments:
    page = await service.list_assignments(principal, course_id, query)
    return Assignments.model_validate(page_payload(page))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Создать задание",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def create_assignment(
    principal: StaffUser,
    _: IdempotencyKey,
    body: AssignmentCreate,
    service: AssignmentServiceDep,
) -> Assignment:
    assignment = await service.create(
        principal,
        NewAssignment(
            course_id=body.course_id,
            title=body.title,
            attempts_limit=body.attempts_limit,
            date_start=body.date_start,
            date_end=body.date_end,
            description=body.description,
            materials_url=str(body.materials_url) if body.materials_url else None,
        ),
    )
    return Assignment.model_validate(assignment)


@router.get(
    "/{id}",
    summary="Получить задание",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def get_assignment(
    assignment_id: ResourceId, principal: CurrentUser, service: AssignmentServiceDep
) -> Assignment:
    return Assignment.model_validate(await service.get(principal, assignment_id))


@router.patch(
    "/{id}",
    summary="Частично обновить задание",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def update_assignment(
    assignment_id: ResourceId,
    principal: StaffUser,
    body: AssignmentUpdate,
    service: AssignmentServiceDep,
) -> Assignment:
    changes = AssignmentChanges(
        title=body.title,
        description=body.description,
        attempts_limit=body.attempts_limit,
        date_start=body.date_start,
        date_end=body.date_end,
        materials_url=str(body.materials_url) if body.materials_url else None,
    )
    assignment = await service.update(principal, assignment_id, changes)
    return Assignment.model_validate(assignment)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить задание",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def delete_assignment(
    assignment_id: ResourceId, principal: StaffUser, service: AssignmentServiceDep
) -> None:
    await service.delete(principal, assignment_id)
