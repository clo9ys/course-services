from datetime import date, datetime
from uuid import UUID

from pydantic import Field, HttpUrl

from src.web.schemas.base import BaseSchemaModel, InputModel, Pagination, PatchModel


class AssignmentCreate(InputModel):
    course_id: UUID
    title: str = Field(min_length=3, max_length=255, examples=["Лабораторная работа 1"])
    description: str = Field(default="", max_length=4096)
    attempts_limit: int = Field(default=3, ge=3, le=10)
    date_start: date
    date_end: date
    materials_url: HttpUrl | None = None


class AssignmentUpdate(PatchModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=4096)
    attempts_limit: int | None = Field(default=None, ge=3, le=10)
    date_start: date | None = None
    date_end: date | None = None
    materials_url: HttpUrl | None = None


class Assignment(BaseSchemaModel):
    id: UUID
    course_id: UUID
    title: str
    description: str
    attempts_limit: int
    date_start: date
    date_end: date
    materials_url: str | None
    created_at: datetime
    updated_at: datetime


class Assignments(BaseSchemaModel):
    data: list[Assignment]
    pagination: Pagination
