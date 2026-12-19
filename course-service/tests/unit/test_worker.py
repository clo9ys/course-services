from collections.abc import AsyncGenerator
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from httpx2 import AsyncClient
from taskiq import AsyncBroker
from taskiq.schedule_sources import LabelScheduleSource

from src.application.maintenance import MaintenanceService
from src.application.messages import SUBMISSION_CREATED, OutboxMessage
from src.application.outbox import OutboxProcessor
from src.application.submissions import SubmissionService
from src.core.config import Settings, WorkerSettings
from src.domain.enums import SubmissionStatus
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.uow import SqlAlchemyUnitOfWork
from src.worker.broker import create_broker
from src.worker.resources import WorkerResources
from tests.conftest import build_settings, create_schema
from tests.unit.fakes import MOSCOW, FakeGateway, World


class BrokenResources(WorkerResources):
    calls = 0

    def outbox(self) -> OutboxProcessor:
        type(self).calls += 1
        raise RuntimeError("database is down")


async def run(broker: AsyncBroker, name: str) -> object:
    task = broker.find_task(name)
    assert task is not None
    result = await (await task.kiq()).wait_result(timeout=5)
    result.raise_for_error()
    return result.return_value


@pytest.fixture
async def settings(tmp_path: Path) -> Settings:
    settings = build_settings(tmp_path)
    await create_schema(settings.db.url)
    worker = WorkerSettings(retry_count=3, retry_delay_seconds=0)
    return settings.model_copy(update={"worker": worker})


def broker_with(settings: Settings, gateway: FakeGateway) -> AsyncBroker:
    return create_broker(
        settings,
        lambda s: WorkerResources(s, DatabaseManager(s.db.url), AsyncClient(), gateway),
    )


@pytest.fixture
async def pending(settings: Settings) -> AsyncGenerator[DatabaseManager]:
    db = DatabaseManager(settings.db.url)
    async with SqlAlchemyUnitOfWork(db.session_factory) as uow:
        payload = {"submission_id": str(uuid4()), "repository_url": "https://git/x"}
        await uow.outbox.add(OutboxMessage(topic=SUBMISSION_CREATED, payload=payload))
    yield db
    await db.dispose()


async def test_outbox_task_delivers_once(
    settings: Settings, pending: DatabaseManager
) -> None:
    gateway = FakeGateway()
    broker = broker_with(settings, gateway)
    await broker.startup()
    assert await run(broker, "deliver_outbox") == 1
    assert await run(broker, "deliver_outbox") == 0
    assert len(gateway.requests) == 1
    assert await run(broker, "fail_stuck_checks") == 0
    assert await run(broker, "cleanup_journals") == 0
    await broker.shutdown()


async def test_tasks_have_schedule(settings: Settings) -> None:
    source = LabelScheduleSource(broker_with(settings, FakeGateway()))
    await source.startup()
    schedules = {s.task_name: s for s in await source.get_schedules()}
    assert set(schedules) == {
        "deliver_outbox",
        "fail_stuck_checks",
        "cleanup_journals",
    }
    assert schedules["cleanup_journals"].cron == "0 3 * * *"


async def test_failing_task_is_retried_limited_times(settings: Settings) -> None:
    BrokenResources.calls = 0
    broker = create_broker(
        settings,
        lambda s: BrokenResources(
            s, DatabaseManager(s.db.url), AsyncClient(), FakeGateway()
        ),
    )
    await broker.startup()
    with pytest.raises(RuntimeError):
        await run(broker, "deliver_outbox")
    assert BrokenResources.calls == 3
    await broker.shutdown()


async def test_claimed_message_is_hidden_until_lease_expires() -> None:
    world = World()
    async with world.uow() as uow:
        await uow.outbox.add(
            OutboxMessage(topic="t", payload={}, next_attempt_at=world.clock())
        )
    lease = world.clock() + timedelta(seconds=60)
    async with world.uow() as uow:
        assert len(await uow.outbox.claim_due(world.clock(), 10, lease)) == 1
    async with world.uow() as uow:
        assert await uow.outbox.claim_due(world.clock(), 10, lease) == []
        assert len(await uow.outbox.claim_due(lease, 10, lease)) == 1


async def test_stuck_check_is_failed_and_journals_are_cleaned() -> None:
    world = World()
    assignment = await world.assignment(await world.course())
    submissions = SubmissionService(world.uow(), MOSCOW, world.clock)
    submission = await submissions.create(world.student, assignment.id, "https://git/x")
    async with world.uow() as uow:
        stored = await uow.submissions.get(submission.id)
        assert stored is not None
        stored.start_check(world.clock())
        await uow.submissions.update(stored)
    message = next(iter(world.storage.state.outbox.values()))
    message.processed_at = world.clock()

    service = MaintenanceService(world.uow(), world.clock)
    assert await service.fail_stuck_checks(timedelta(minutes=15)) == 0
    world.clock.shift(minutes=16)
    assert await service.fail_stuck_checks(timedelta(minutes=15)) == 1
    failed = await submissions.get(world.student, submission.id)
    assert failed.status is SubmissionStatus.FAILED
    assert await service.cleanup(timedelta(days=30)) == 0
    world.clock.shift(days=31)
    assert await service.cleanup(timedelta(days=30)) == 1
