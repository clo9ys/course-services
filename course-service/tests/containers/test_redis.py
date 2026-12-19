import asyncio
from uuid import uuid4

from httpx2 import ASGITransport, AsyncClient
from redis.asyncio import Redis
from taskiq.api import run_receiver_task

from src.core.config import IdempotencySettings, RedisSettings, Settings
from src.domain.enums import Role
from src.domain.models import Course
from src.infrastructure.redis.cache import RedisEntityCache
from src.infrastructure.redis.client import build_redis
from src.infrastructure.redis.idempotency import RedisIdempotencyStore
from src.infrastructure.redis.rate_limit import RedisRateLimiter
from src.web.app import create_app
from src.web.routers import api_routers
from src.web.security import issue_token
from src.worker.broker import create_broker

COURSES = "/api/v1/courses"
DEAD_REDIS = RedisSettings(url="redis://127.0.0.1:1/0", timeout_seconds=0.1)


def make_course() -> Course:
    return Course(title="Backend", description="Курс", teacher_id=uuid4())


async def test_cache_roundtrip(redis: Redis) -> None:
    cache = RedisEntityCache(redis, Course, "course:v1", 60)
    course = make_course()
    assert await cache.get(course.id) is None
    await cache.put(course)
    assert await cache.get(course.id) == course
    assert 50 <= await redis.ttl(f"course:v1:{course.id}") <= 66
    await cache.evict(course.id)
    assert await cache.get(course.id) is None


async def test_cache_ignores_old_format(redis: Redis) -> None:
    cache = RedisEntityCache(redis, Course, "course:v1", 60)
    course = make_course()
    await redis.set(f"course:v1:{course.id}", b'{"name": "old"}')
    assert await cache.get(course.id) is None


async def test_rate_limit_is_shared_between_processes(redis: Redis) -> None:
    first = RedisRateLimiter(redis, clock=lambda: 1000.0)
    second = RedisRateLimiter(redis, clock=lambda: 1000.0)
    results = [
        await limiter.hit("api:user", limit=3, window_seconds=60)
        for limiter in (first, second, first, second)
    ]
    assert [r.allowed for r in results] == [True, True, True, False]
    next_window = RedisRateLimiter(redis, clock=lambda: 1080.0)
    assert (await next_window.hit("api:user", 3, 60)).allowed


async def test_idempotency_is_shared_between_processes(
    redis: Redis, settings: Settings
) -> None:
    apps = [create_app(settings, api_routers) for _ in range(2)]
    token = issue_token(uuid4(), Role.ADMIN, settings.auth)
    auth = {"Authorization": f"Bearer {token}"}
    headers = auth | {"Idempotency-Key": str(uuid4())}
    body = {
        "title": "Backend-разработка на Python",
        "description": "Курс по проектированию и разработке backend-сервисов",
        "teacher_id": str(uuid4()),
    }

    async def send(index: int) -> str:
        transport = ASGITransport(app=apps[index % 2])
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(COURSES, headers=headers, json=body)
            assert response.status_code == 201, response.text
            return str(response.json()["id"])

    assert len(set(await asyncio.gather(*(send(i) for i in range(6))))) == 1
    for app in apps:
        await app.state.db.dispose()
        await app.state.redis.aclose()


async def test_service_survives_redis_outage(settings: Settings) -> None:
    app = create_app(settings.model_copy(update={"redis": DEAD_REDIS}), api_routers)
    token = issue_token(uuid4(), Role.ADMIN, settings.auth)
    auth = {"Authorization": f"Bearer {token}"}
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get(COURSES, headers=auth)).status_code == 200
        response = await client.post(
            COURSES, headers=auth | {"Idempotency-Key": str(uuid4())}, json={}
        )
    assert response.status_code == 503
    assert response.json()["code"] == "IDEMPOTENCY_UNAVAILABLE"
    await app.state.db.dispose()


async def test_idempotency_lock_is_exclusive(redis: Redis) -> None:
    store = RedisIdempotencyStore(redis, IdempotencySettings())
    order: list[str] = []

    async def work(name: str) -> None:
        async with store.lock("key"):
            order.append(f"{name}:start")
            await asyncio.sleep(0.05)
            order.append(f"{name}:end")

    await asyncio.gather(work("a"), work("b"))
    assert order[0][0] == order[1][0] and order[2][0] == order[3][0]


async def test_task_goes_through_redis_stream(redis: Redis, settings: Settings) -> None:
    broker = create_broker(settings)
    await broker.startup()
    receiver = asyncio.create_task(run_receiver_task(broker, run_startup=True))
    await asyncio.sleep(0.5)
    task = broker.find_task("fail_stuck_checks")
    assert task is not None
    result = await (await task.kiq()).wait_result(timeout=15)
    assert result.is_err is False
    receiver.cancel()
    await asyncio.gather(receiver, return_exceptions=True)
    await broker.shutdown()


def test_redis_is_optional() -> None:
    assert build_redis(RedisSettings()) is None
