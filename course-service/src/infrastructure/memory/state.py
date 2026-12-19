from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from src.application.messages import OutboxMessage
from src.domain.models import Artifact, Assignment, Course, Review, Submission


@dataclass
class InMemoryState:
    courses: dict[UUID, Course] = field(default_factory=dict)
    enrollments: set[tuple[UUID, UUID]] = field(default_factory=set)
    assignments: dict[UUID, Assignment] = field(default_factory=dict)
    submissions: dict[UUID, Submission] = field(default_factory=dict)
    artifacts: dict[UUID, Artifact] = field(default_factory=dict)
    reviews: dict[UUID, Review] = field(default_factory=dict)
    outbox: dict[UUID, OutboxMessage] = field(default_factory=dict)
    inbox: dict[str, tuple[str, datetime]] = field(default_factory=dict)
