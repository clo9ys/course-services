from datetime import datetime
from uuid import UUID

from pydantic import Field

from src.web.schemas.base import BaseSchemaModel, InputModel, Pagination


class StudentCreate(InputModel):
    full_name: str = Field(min_length=3, max_length=255, examples=["Иван Петров"])
    email: str = Field(
        max_length=255,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        examples=["ivan.petrov@example.com"],
    )


class Student(BaseSchemaModel):
    id: UUID
    full_name: str
    email: str
    created_at: datetime


class Students(BaseSchemaModel):
    data: list[Student]
    pagination: Pagination


class AccessToken(BaseSchemaModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
