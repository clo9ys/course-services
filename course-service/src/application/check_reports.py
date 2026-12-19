from src.application.access import get_submission
from src.application.messages import CheckReport
from src.application.ports import Clock, UnitOfWork
from src.domain.models import Artifact, utcnow


class CheckReportService:
    def __init__(self, uow: UnitOfWork, clock: Clock = utcnow) -> None:
        self._uow = uow
        self._clock = clock

    async def apply(self, report: CheckReport, source: str) -> bool:
        async with self._uow as uow:
            if await uow.inbox.exists(report.event_id):
                return False
            submission = await get_submission(uow, report.submission_id)
            now = self._clock()
            submission.finish_check(report.status, report.artifacts_url, now)
            await uow.submissions.update(submission)
            await uow.artifacts.add_many(
                [
                    Artifact(
                        submission_id=submission.id,
                        name=artifact.name,
                        url=artifact.url,
                        created_at=now,
                    )
                    for artifact in report.artifacts
                ]
            )
            await uow.inbox.add(report.event_id, source)
        return True
