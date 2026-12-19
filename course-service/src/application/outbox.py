import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from src.application.messages import SUBMISSION_CREATED, CheckRequest, OutboxMessage
from src.application.ports import (
    Clock,
    CodeCheckerGateway,
    ExternalServiceError,
    UnitOfWork,
)
from src.domain.enums import SubmissionStatus
from src.domain.errors import ConflictError
from src.domain.models import utcnow

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OutboxPolicy:
    batch_size: int = 20
    max_attempts: int = 5
    retry_delay_seconds: float = 5.0
    lease_seconds: float = 60.0


class OutboxProcessor:
    def __init__(
        self,
        uow: UnitOfWork,
        gateway: CodeCheckerGateway,
        policy: OutboxPolicy,
        clock: Clock = utcnow,
    ) -> None:
        self._uow = uow
        self._gateway = gateway
        self._policy = policy
        self._clock = clock

    async def process_due(self) -> int:
        now = self._clock()
        lease_until = now + timedelta(seconds=self._policy.lease_seconds)
        async with self._uow as uow:
            messages = await uow.outbox.claim_due(
                now, self._policy.batch_size, lease_until
            )
        if not messages:
            return 0
        errors = await asyncio.gather(*(self._deliver(m) for m in messages))
        for message, error in zip(messages, errors, strict=True):
            try:
                await self._record(message.id, error)
            except ConflictError:
                logger.warning("Outbox message %s will be retried", message.id)
        return len(messages)

    async def _deliver(self, message: OutboxMessage) -> str | None:
        if message.topic != SUBMISSION_CREATED:
            return f"Unknown topic {message.topic}"
        request = CheckRequest(
            request_id=message.id,
            submission_id=UUID(message.payload["submission_id"]),
            repository_url=message.payload["repository_url"],
        )
        try:
            await self._gateway.start_check(request)
        except ExternalServiceError as exc:
            logger.warning("Check for %s not started: %s", request.submission_id, exc)
            return exc.reason
        return None

    async def _record(self, message_id: UUID, error: str | None) -> None:
        now = self._clock()
        async with self._uow as uow:
            message = await uow.outbox.get(message_id)
            if message is None or message.processed_at is not None:
                return
            submission = await uow.submissions.get(
                UUID(message.payload["submission_id"])
            )
            if error is None:
                message.processed_at = now
                if submission is not None and submission.start_check(now):
                    await uow.submissions.update(submission)
            else:
                message.attempts += 1
                message.last_error = error
                if message.attempts >= self._policy.max_attempts:
                    message.processed_at = now
                    if submission is not None and (
                        submission.status is SubmissionStatus.SUBMITTED
                    ):
                        submission.finish_check(SubmissionStatus.FAILED, None, now)
                        await uow.submissions.update(submission)
                else:
                    delay = self._policy.retry_delay_seconds * 2 ** (
                        message.attempts - 1
                    )
                    message.next_attempt_at = now + timedelta(seconds=delay)
            await uow.outbox.update(message)
