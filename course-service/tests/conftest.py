import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine

from src.core.config import (
    AppSettings,
    AuthSettings,
    DatabaseSettings,
    OutboxSettings,
    Settings,
    WebhookSettings,
)
from src.infrastructure.db.models import CourseModel
from src.web.app import create_app
from src.web.lifespans import lifespan_app
from src.web.routers import api_routers, service_router
from tests.helpers import Api


async def create_schema(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.begin() as connection:
        await connection.run_sync(CourseModel.metadata.create_all)
    await engine.dispose()


def build_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app=AppSettings(),
        auth=AuthSettings(jwt_secret="test-jwt-secret-with-enough-length"),
        webhook=WebhookSettings(secret="test-webhook-secret"),
        db=DatabaseSettings(url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"),
        outbox=OutboxSettings(enabled=False),
    )


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return build_settings(tmp_path)


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    asyncio.run(create_schema(settings.db.url))
    return create_app(settings, (service_router, *api_routers), lifespan=lifespan_app)


@pytest.fixture
def app_client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


@pytest.fixture
def api(app_client: TestClient, settings: Settings) -> Api:
    return Api(app_client, settings)
