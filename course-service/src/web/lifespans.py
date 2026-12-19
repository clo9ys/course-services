import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import cast

from fastapi import FastAPI

from src.application.outbox import OutboxPolicy, OutboxProcessor
from src.core.config import Settings
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.uow import SqlAlchemyUnitOfWork

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan_service_router(app: FastAPI) -> AsyncGenerator[None]:
    logger.debug("Lifespan (service router) startup for %s", app.title)
    yield
    logger.debug("Lifespan (service router) shutdown")


async def run_outbox(app: FastAPI) -> None:
    settings = cast(Settings, app.state.settings)
    db = cast(DatabaseManager, app.state.db)
    processor = OutboxProcessor(
        SqlAlchemyUnitOfWork(db.session_factory),
        app.state.code_coordinator,
        OutboxPolicy(
            batch_size=settings.outbox.batch_size,
            max_attempts=settings.outbox.max_attempts,
            retry_delay_seconds=settings.outbox.retry_delay_seconds,
            lease_seconds=settings.outbox.lease_seconds,
        ),
    )
    while True:
        [outcome] = await asyncio.gather(
            processor.process_due(), return_exceptions=True
        )
        if isinstance(outcome, BaseException):
            logger.error("Outbox processing failed", exc_info=outcome)
        await asyncio.sleep(settings.outbox.poll_interval_seconds)


@asynccontextmanager
async def lifespan_app(app: FastAPI) -> AsyncGenerator[None]:
    logger.debug("Lifespan (app) startup")
    settings = cast(Settings, app.state.settings)
    outbox = asyncio.create_task(run_outbox(app)) if settings.outbox.enabled else None
    yield
    if outbox is not None:
        outbox.cancel()
        await asyncio.gather(outbox, return_exceptions=True)
    await app.state.http_client.aclose()
    if app.state.redis is not None:
        await app.state.redis.aclose()
    await app.state.db.dispose()
    logger.debug("Lifespan (app) shutdown")
