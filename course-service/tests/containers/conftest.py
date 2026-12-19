from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

import pytest
from alembic import command
from redis.asyncio import Redis
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from src.core.config import DatabaseSettings, RateLimitSettings, RedisSettings, Settings
from src.infrastructure.db.database import DatabaseManager
from tests.conftest import build_settings
from tests.db.test_migrations import alembic_config


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "tests/containers/" in item.path.as_posix():
            item.add_marker(pytest.mark.containers)


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    with PostgresContainer("postgres:19-alpine", driver="asyncpg") as container:
        url = container.get_connection_url()
        config = alembic_config(Path("unused"))
        config.set_main_option("sqlalchemy.url", url)
        command.upgrade(config, "head")
        command.check(config)
        yield url


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    with RedisContainer("redis:8-alpine") as container:
        host = container.get_container_host_ip()
        yield f"redis://{host}:{container.get_exposed_port(6379)}/0"


@pytest.fixture
def settings(tmp_path: Path, postgres_url: str, redis_url: str) -> Settings:
    return build_settings(tmp_path).model_copy(
        update={
            "db": DatabaseSettings(url=postgres_url),
            "redis": RedisSettings(url=redis_url),
            "rate_limit": RateLimitSettings(requests=1000, submissions=100),
        }
    )


@pytest.fixture
async def db(postgres_url: str) -> AsyncGenerator[DatabaseManager]:
    manager = DatabaseManager(postgres_url)
    yield manager
    await manager.dispose()


@pytest.fixture
async def redis(redis_url: str) -> AsyncGenerator[Redis]:
    client = Redis.from_url(redis_url)
    await client.flushdb()
    yield client
    await client.aclose()
