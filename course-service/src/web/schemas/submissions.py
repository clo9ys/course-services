from datetime import datetime
from uuid import UUID

from pydantic import HttpUrl

from src.domain.enums import SubmissionStatus
from src.web.schemas.base import BaseSchemaModel, InputModel, Pagination


class SubmissionCreate(InputModel):
    assignment_id: UUID
    repository_url: HttpUrl


class Submission(BaseSchemaModel):
    id: UUID
    assignment_id: UUID
    student_id: UUID
    attempt: int
    repository_url: str
    status: SubmissionStatus
    artifacts_url: str | None
    review_id: UUID | None
    submitted_at: datetime
    created_at: datetime
    updated_at: datetime


class Submissions(BaseSchemaModel):
    data: list[Submission]
    pagination: Pagination


class Artifact(BaseSchemaModel):
    id: UUID
    name: str
    url: str
    created_at: datetime


class Artifacts(BaseSchemaModel):
    submission_id: UUID
    data: list[Artifact]
