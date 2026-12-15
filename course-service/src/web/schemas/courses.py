from datetime import datetime
from uuid import UUID

from pydantic import Field

from src.domain.enums import CourseStatus
from src.web.schemas.base import BaseSchemaModel, InputModel, Pagination, PatchModel


class CourseCreate(InputModel):
    title: str = Field(
        min_length=15, max_length=255, examples=["Backend-разработка на Python"]
    )
    description: str = Field(
        min_length=32,
        max_length=4096,
        examples=["Курс по проектированию и разработке backend-сервисов на FastAPI."],
    )
    teacher_id: UUID
    status: CourseStatus = CourseStatus.DRAFT


class CourseUpdate(PatchModel):
    title: str | None = Field(default=None, min_length=15, max_length=255)
    description: str | None = Field(default=None, min_length=32, max_length=4096)
    teacher_id: UUID | None = None
    status: CourseStatus | None = None


class Course(BaseSchemaModel):
    id: UUID
    title: str
    description: str
    teacher_id: UUID
    status: CourseStatus
    created_at: datetime
    updated_at: datetime


class Courses(BaseSchemaModel):
    data: list[Course]
    pagination: Pagination


class CourseStudents(BaseSchemaModel):
    course_id: UUID
    students_ids: list[UUID]
