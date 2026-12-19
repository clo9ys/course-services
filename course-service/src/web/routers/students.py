from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, status

from src.application.queries import PageQuery
from src.application.students import NewStudent
from src.domain.enums import Role
from src.web.deps import (
    AdminUser,
    IdempotencyKey,
    ResourceId,
    SettingsDep,
    StudentServiceDep,
    page_query,
    rate_limit,
)
from src.web.errors import error_responses
from src.web.schemas.base import page_payload
from src.web.schemas.students import AccessToken, Student, StudentCreate, Students
from src.web.security import issue_token

TOKEN_TTL = timedelta(hours=12)

router = APIRouter(
    prefix="/api/v1/students",
    tags=["Students"],
    dependencies=[Depends(rate_limit("api"))],
)

StudentsPage = Annotated[
    PageQuery,
    Depends(page_query(("created_at", "full_name", "email"), "created_at:desc")),
]


@router.get(
    "",
    summary="Получить список студентов",
    responses=error_responses(401, 403, 422, 429),
)
async def list_students(
    principal: AdminUser, service: StudentServiceDep, query: StudentsPage
) -> Students:
    page = await service.list_students(principal, query)
    return Students.model_validate(page_payload(page))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Добавить студента",
    responses=error_responses(401, 403, 409, 422, 429),
)
async def create_student(
    principal: AdminUser,
    _: IdempotencyKey,
    body: StudentCreate,
    service: StudentServiceDep,
) -> Student:
    student = await service.create(
        principal, NewStudent(full_name=body.full_name, email=body.email)
    )
    return Student.model_validate(student)


@router.post(
    "/{id}/token",
    summary="Выпустить токен студента",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def issue_student_token(
    student_id: ResourceId,
    principal: AdminUser,
    service: StudentServiceDep,
    settings: SettingsDep,
) -> AccessToken:
    student = await service.get(principal, student_id)
    token = issue_token(student.id, Role.STUDENT, settings.auth, TOKEN_TTL)
    return AccessToken(access_token=token, expires_in=int(TOKEN_TTL.total_seconds()))
