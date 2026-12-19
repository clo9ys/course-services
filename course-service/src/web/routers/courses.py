from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.application.courses import CourseChanges, NewCourse
from src.application.queries import PageQuery
from src.domain.enums import CourseStatus
from src.web.deps import (
    AdminUser,
    CourseServiceDep,
    CurrentUser,
    IdempotencyKey,
    ResourceId,
    StaffUser,
    page_query,
    rate_limit,
)
from src.web.errors import error_responses
from src.web.schemas.base import page_payload
from src.web.schemas.courses import (
    Course,
    CourseCreate,
    Courses,
    CourseStudents,
    CourseUpdate,
)

router = APIRouter(
    prefix="/api/v1/courses",
    tags=["Courses"],
    dependencies=[Depends(rate_limit("api"))],
)
enrollment_router = APIRouter(
    prefix="/api/v1/courses",
    tags=["Enrollment"],
    dependencies=[Depends(rate_limit("api"))],
)

CoursesPage = Annotated[
    PageQuery,
    Depends(page_query(("created_at", "updated_at", "title"), "created_at:desc")),
]


@router.get(
    "",
    summary="Получить список доступных курсов",
    responses=error_responses(401, 422, 429),
)
async def list_courses(
    principal: CurrentUser,
    service: CourseServiceDep,
    query: CoursesPage,
    course_status: Annotated[CourseStatus | None, Query(alias="status")] = None,
) -> Courses:
    page = await service.list_courses(principal, course_status, query)
    return Courses.model_validate(page_payload(page))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Создать курс",
    responses=error_responses(401, 403, 422, 429),
)
async def create_course(
    principal: AdminUser,
    _: IdempotencyKey,
    body: CourseCreate,
    service: CourseServiceDep,
) -> Course:
    course = await service.create(
        principal,
        NewCourse(
            title=body.title,
            description=body.description,
            teacher_id=body.teacher_id,
            status=body.status,
        ),
    )
    return Course.model_validate(course)


@router.get(
    "/{id}",
    summary="Получить курс",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def get_course(
    course_id: ResourceId, principal: CurrentUser, service: CourseServiceDep
) -> Course:
    return Course.model_validate(await service.get(principal, course_id))


@router.patch(
    "/{id}",
    summary="Частично обновить курс",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def update_course(
    course_id: ResourceId,
    principal: StaffUser,
    body: CourseUpdate,
    service: CourseServiceDep,
) -> Course:
    changes = CourseChanges(
        title=body.title,
        description=body.description,
        teacher_id=body.teacher_id,
        status=body.status,
    )
    return Course.model_validate(await service.update(principal, course_id, changes))


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить курс",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def delete_course(
    course_id: ResourceId, principal: AdminUser, service: CourseServiceDep
) -> None:
    await service.delete(principal, course_id)


@enrollment_router.get(
    "/{course_id}/students",
    summary="Получить студентов курса",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def list_students(
    course_id: UUID, principal: StaffUser, service: CourseServiceDep
) -> CourseStudents:
    students = await service.get_student_ids(principal, course_id)
    return CourseStudents(course_id=course_id, students_ids=students)


@enrollment_router.post(
    "/{course_id}/students/{student_id}",
    status_code=status.HTTP_201_CREATED,
    summary="Записать студента на курс",
    responses=error_responses(401, 403, 404, 409, 422, 429),
)
async def enroll_student(
    course_id: UUID,
    student_id: UUID,
    principal: AdminUser,
    _: IdempotencyKey,
    service: CourseServiceDep,
) -> CourseStudents:
    students = await service.enroll(principal, course_id, student_id)
    return CourseStudents(course_id=course_id, students_ids=students)


@enrollment_router.delete(
    "/{course_id}/students/{student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Отчислить студента с курса",
    responses=error_responses(401, 403, 404, 422, 429),
)
async def unenroll_student(
    course_id: UUID,
    student_id: UUID,
    principal: AdminUser,
    service: CourseServiceDep,
) -> None:
    await service.unenroll(principal, course_id, student_id)
