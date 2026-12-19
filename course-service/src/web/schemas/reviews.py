from datetime import datetime
from uuid import UUID

from pydantic import Field

from src.domain.enums import ReviewStatus, ReviewType
from src.web.schemas.base import BaseSchemaModel, InputModel, PatchModel


class ReviewCreate(InputModel):
    feedback: str = Field(default="", max_length=4096)
    mark: float = Field(ge=0, le=10)
    status: ReviewStatus


class ReviewUpdate(PatchModel):
    feedback: str | None = Field(default=None, max_length=4096)
    mark: float | None = Field(default=None, ge=0, le=10)
    status: ReviewStatus | None = None


class Review(BaseSchemaModel):
    id: UUID
    submission_id: UUID
    type: ReviewType
    feedback: str
    mark: float
    status: ReviewStatus
    created_at: datetime
    updated_at: datetime
