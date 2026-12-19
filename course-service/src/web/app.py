from collections.abc import Iterable
from typing import Any

from fastapi import APIRouter, FastAPI

from src.application.cache import EntityCache, NoCache
from src.core.config import Settings
from src.domain.models import Assignment, Course
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.idempotency import InMemoryIdempotencyStore
from src.infrastructure.integrations.code_coordinator import (
    build_code_coordinator,
    build_http_client,
)
from src.infrastructure.rate_limit import InMemoryRateLimiter
from src.infrastructure.redis.cache import RedisEntityCache
from src.infrastructure.redis.client import build_redis
from src.infrastructure.redis.idempotency import RedisIdempotencyStore
from src.infrastructure.redis.rate_limit import RedisRateLimiter
from src.web.errors import register_error_handlers
from src.web.middlewares import IdempotencyMiddleware, RequestContextMiddleware


def create_app(
    settings: Settings, routers: Iterable[APIRouter], **params: Any
) -> FastAPI:
    app_params = {**settings.app.model_dump(), **params}
    app = FastAPI(**app_params)
    app.state.settings = settings
    app.state.db = DatabaseManager(settings.db.url)
    app.state.http_client = build_http_client(settings.code_coordinator)
    app.state.code_coordinator = build_code_coordinator(
        settings.code_coordinator, app.state.http_client
    )
    app.state.redis = redis = build_redis(settings.redis)
    course_cache: EntityCache[Course] = NoCache()
    assignment_cache: EntityCache[Assignment] = NoCache()
    if redis is not None and settings.cache.enabled:
        ttl = settings.cache.ttl_seconds
        course_cache = RedisEntityCache(redis, Course, "course:v1", ttl)
        assignment_cache = RedisEntityCache(redis, Assignment, "assignment:v1", ttl)
    app.state.course_cache = course_cache
    app.state.assignment_cache = assignment_cache
    app.state.rate_limiter = (
        RedisRateLimiter(redis) if redis is not None else InMemoryRateLimiter()
    )
    app.add_middleware(
        IdempotencyMiddleware,
        store=(
            RedisIdempotencyStore(redis, settings.idempotency)
            if redis is not None
            else InMemoryIdempotencyStore(settings.idempotency.ttl_seconds)
        ),
    )
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    for router in routers:
        app.include_router(router)
    return app
