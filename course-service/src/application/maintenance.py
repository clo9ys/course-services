from datetime import timedelta

from src.application.ports import Clock, UnitOfWork
from src.domain.enums import SubmissionStatus
from src.domain.models import utcnow


class MaintenanceService:
    def __init__(self, uow: UnitOfWork, clock: Clock = utcnow) -> None:
        self._uow = uow
        self._clock = clock

    async def fail_stuck_checks(self, timeout: timedelta, limit: int = 100) -> int:
        now = self._clock()
        async with self._uow as uow:
            stuck = await uow.submissions.get_stuck(now - timeout, limit)
            for submission in stuck:
                submission.finish_check(SubmissionStatus.FAILED, None, now)
                await uow.submissions.update(submission)
        return len(stuck)

    async def cleanup(self, retention: timedelta) -> int:
        before = self._clock() - retention
        async with self._uow as uow:
            messages = await uow.outbox.delete_processed(before)
            events = await uow.inbox.delete_received(before)
        return messages + events
