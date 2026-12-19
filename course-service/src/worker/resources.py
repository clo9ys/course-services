from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, cast

from httpx2 import AsyncClient
from taskiq import Context, TaskiqDepends

from src.application.maintenance import MaintenanceService
from src.application.outbox import OutboxPolicy, OutboxProcessor
from src.application.ports import CodeCheckerGateway
from src.core.config import Settings
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.uow import SqlAlchemyUnitOfWork
from src.infrastructure.integrations.code_coordinator import (
    build_code_coordinator,
    build_http_client,
)


@dataclass(frozen=True)
class WorkerResources:
    settings: Settings
    db: DatabaseManager
    http_client: AsyncClient
    gateway: CodeCheckerGateway

    def outbox(self) -> OutboxProcessor:
        outbox = self.settings.outbox
        return OutboxProcessor(
            SqlAlchemyUnitOfWork(self.db.session_factory),
            self.gateway,
            OutboxPolicy(
                batch_size=outbox.batch_size,
                max_attempts=outbox.max_attempts,
                retry_delay_seconds=outbox.retry_delay_seconds,
                lease_seconds=outbox.lease_seconds,
            ),
        )

    def maintenance(self) -> MaintenanceService:
        return MaintenanceService(SqlAlchemyUnitOfWork(self.db.session_factory))

    @property
    def check_timeout(self) -> timedelta:
        return timedelta(seconds=self.settings.worker.check_timeout_seconds)

    @property
    def retention(self) -> timedelta:
        return timedelta(days=self.settings.worker.retention_days)

    async def close(self) -> None:
        await self.http_client.aclose()
        await self.db.dispose()


def build_resources(settings: Settings) -> WorkerResources:
    client = build_http_client(settings.code_coordinator)
    return WorkerResources(
        settings=settings,
        db=DatabaseManager(settings.db.url),
        http_client=client,
        gateway=build_code_coordinator(settings.code_coordinator, client),
    )


def get_resources(context: Annotated[Context, TaskiqDepends()]) -> WorkerResources:
    return cast(WorkerResources, context.state.resources)


ResourcesDep = Annotated[WorkerResources, TaskiqDepends(get_resources)]
