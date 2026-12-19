from typing import Literal
from uuid import UUID

from pydantic import Field

from src.application.messages import CheckReport, ReportedArtifact
from src.domain.enums import SubmissionStatus
from src.web.schemas.base import BaseSchemaModel


class CheckArtifact(BaseSchemaModel):
    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2048)


class CheckFinishedEvent(BaseSchemaModel):
    event_id: str = Field(min_length=1, max_length=100)
    external_id: UUID
    result: Literal["passed", "failed", "error"]
    report_url: str | None = Field(default=None, max_length=2048)
    artifacts: list[CheckArtifact] = Field(default_factory=list)

    def to_report(self) -> CheckReport:
        return CheckReport(
            event_id=self.event_id,
            submission_id=self.external_id,
            status=(
                SubmissionStatus.FAILED
                if self.result == "error"
                else SubmissionStatus.COMPLETED
            ),
            artifacts_url=self.report_url,
            artifacts=tuple(
                ReportedArtifact(name=a.name, url=a.url) for a in self.artifacts
            ),
        )


class WebhookAck(BaseSchemaModel):
    status: Literal["processed", "duplicate"]
