from collections.abc import Iterable
from typing import Any

from fastapi import APIRouter, FastAPI

from src.core.config import Settings
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.integrations.code_coordinator import (
    build_code_coordinator,
    build_http_client,
)
from src.web.errors import register_error_handlers
from src.web.middlewares import (
    IdempotencyMiddleware,
    IdempotencyStore,
    RequestContextMiddleware,
)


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
    app.add_middleware(
        IdempotencyMiddleware,
        store=IdempotencyStore(settings.idempotency.ttl_seconds),
    )
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    for router in routers:
        app.include_router(router)
    return app
