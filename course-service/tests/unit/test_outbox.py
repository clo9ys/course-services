from datetime import timedelta
from uuid import uuid4

from src.application.check_reports import CheckReportService
from src.application.messages import CheckReport, ReportedArtifact
from src.application.outbox import OutboxPolicy, OutboxProcessor
from src.application.submissions import SubmissionService
from src.domain.enums import SubmissionStatus
from src.domain.models import Submission
from tests.unit.fakes import MOSCOW, FakeGateway, World


async def prepare(world: World) -> Submission:
    assignment = await world.assignment(await world.course())
    service = SubmissionService(world.uow(), MOSCOW, world.clock)
    return await service.create(world.student, assignment.id, "https://git/x")


async def status_of(world: World, submission: Submission) -> SubmissionStatus:
    async with world.uow() as uow:
        stored = await uow.submissions.get(submission.id)
    assert stored is not None
    return stored.status


async def test_delivered_message_starts_check() -> None:
    world = World()
    submission = await prepare(world)
    gateway = FakeGateway()
    processor = OutboxProcessor(world.uow(), gateway, OutboxPolicy(), world.clock)
    assert await processor.process_due() == 1
    assert gateway.requests[0].submission_id == submission.id
    assert await status_of(world, submission) is SubmissionStatus.PROCESSING
    assert await processor.process_due() == 0


async def test_failed_delivery_is_retried_with_backoff() -> None:
    world = World()
    submission = await prepare(world)
    gateway = FakeGateway(fail_with="timeout")
    policy = OutboxPolicy(max_attempts=3, retry_delay_seconds=10)
    processor = OutboxProcessor(world.uow(), gateway, policy, world.clock)
    await processor.process_due()
    async with world.uow() as uow:
        message = (await uow.outbox.get_due(world.clock() + timedelta(days=1), 1))[0]
    assert message.attempts == 1
    assert message.last_error == "timeout"
    assert message.next_attempt_at == world.clock() + timedelta(seconds=10)
    assert await processor.process_due() == 0
    world.clock.shift(seconds=10)
    await processor.process_due()
    world.clock.shift(seconds=20)
    await processor.process_due()
    assert len(gateway.requests) == 3
    assert await status_of(world, submission) is SubmissionStatus.FAILED


async def test_report_is_applied_once() -> None:
    world = World()
    submission = await prepare(world)
    report = CheckReport(
        event_id=str(uuid4()),
        submission_id=submission.id,
        status=SubmissionStatus.COMPLETED,
        artifacts_url="https://ci/report",
        artifacts=(ReportedArtifact("pytest.xml", "https://ci/pytest.xml"),),
    )
    service = CheckReportService(world.uow(), world.clock)
    assert await service.apply(report, "code-coordinator") is True
    assert await service.apply(report, "code-coordinator") is False
    async with world.uow() as uow:
        artifacts = await uow.artifacts.get_for_submission(submission.id)
    assert len(artifacts) == 1
    assert await status_of(world, submission) is SubmissionStatus.COMPLETED
