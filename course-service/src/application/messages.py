from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from src.domain.enums import SubmissionStatus
from src.domain.models import utcnow

SUBMISSION_CREATED = "submission.created"


@dataclass
class OutboxMessage:
    topic: str
    payload: dict[str, Any]
    id: UUID = field(default_factory=uuid4)
    attempts: int = 0
    next_attempt_at: datetime = field(default_factory=utcnow)
    processed_at: datetime | None = None
    last_error: str | None = None
    created_at: datetime = field(default_factory=utcnow)


@dataclass(frozen=True)
class CheckRequest:
    request_id: UUID
    submission_id: UUID
    repository_url: str


@dataclass(frozen=True)
class ReportedArtifact:
    name: str
    url: str


@dataclass(frozen=True)
class CheckReport:
    event_id: str
    submission_id: UUID
    status: SubmissionStatus
    artifacts_url: str | None
    artifacts: tuple[ReportedArtifact, ...]
