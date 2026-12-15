import functools
from typing import final

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseModel):
    title: str = "Course service"
    description: str = "Course service API"
    summary: str = "Courses, assignments, submissions and reviews"
    version: str = "1.0.0"
    debug: bool = False
    docs_url: str | None = "/docs"
    openapi_url: str | None = "/openapi.json"


class AuthSettings(BaseModel):
    jwt_secret: SecretStr
    jwt_algorithm: str = "HS256"
    leeway_seconds: int = 0


class DatabaseSettings(BaseModel):
    url: str = "sqlite+aiosqlite:///./course-service.db"


class RulesSettings(BaseModel):
    timezone: str = "Europe/Moscow"


class OutboxSettings(BaseModel):
    enabled: bool = True
    poll_interval_seconds: float = 1.0
    batch_size: int = 20
    max_attempts: int = 5
    retry_delay_seconds: float = 5.0


class CodeCoordinatorSettings(BaseModel):
    base_url: str = "http://127.0.0.1:8001"
    callback_url: str = "http://127.0.0.1:8888/api/v1/webhooks/code-coordinator"
    connect_timeout_seconds: float = 1.0
    timeout_seconds: float = 3.0
    retry_attempts: int = 3
    retry_backoff_seconds: float = 0.2
    retry_max_backoff_seconds: float = 2.0
    breaker_failure_threshold: int = 5
    breaker_reset_seconds: float = 30.0
    max_concurrency: int = 10
    max_queue_wait_seconds: float = 1.0


class WebhookSettings(BaseModel):
    secret: SecretStr
    tolerance_seconds: int = 300


class IdempotencySettings(BaseModel):
    ttl_seconds: int = 86400


@final
class Settings(BaseSettings):
    app: AppSettings
    auth: AuthSettings
    webhook: WebhookSettings
    db: DatabaseSettings = Field(default_factory=DatabaseSettings)
    rules: RulesSettings = Field(default_factory=RulesSettings)
    outbox: OutboxSettings = Field(default_factory=OutboxSettings)
    code_coordinator: CodeCoordinatorSettings = Field(
        default_factory=CodeCoordinatorSettings
    )
    idempotency: IdempotencySettings = Field(default_factory=IdempotencySettings)

    model_config = SettingsConfigDict(
        extra="ignore",
        env_file=".env",
        env_nested_delimiter="__",
        env_file_encoding="utf-8",
    )


@functools.lru_cache
def get_settings() -> Settings:
    return Settings()
