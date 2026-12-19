import json
import logging
from base64 import b64decode, b64encode
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.core.config import IdempotencySettings
from src.infrastructure.idempotency import (
    IdempotencyUnavailableError,
    StoredResponse,
)

logger = logging.getLogger(__name__)


class RedisIdempotencyStore:
    def __init__(self, client: Redis, settings: IdempotencySettings) -> None:
        self._client = client
        self._settings = settings

    @asynccontextmanager
    async def lock(self, key: str) -> AsyncGenerator[None]:
        lock = self._client.lock(
            f"idempotency-lock:{key}",
            timeout=self._settings.lock_seconds,
            blocking_timeout=self._settings.wait_seconds,
        )
        try:
            acquired = await lock.acquire()
        except RedisError as exc:
            raise IdempotencyUnavailableError from exc
        if not acquired:
            raise IdempotencyUnavailableError
        try:
            yield
        finally:
            try:
                await lock.release()
            except RedisError as exc:
                logger.warning("Idempotency lock was not released: %s", exc)

    async def get(self, key: str) -> StoredResponse | None:
        try:
            raw = await self._client.get(f"idempotency:{key}")
        except RedisError as exc:
            raise IdempotencyUnavailableError from exc
        if raw is None:
            return None
        data = json.loads(raw)
        return StoredResponse(
            fingerprint=data["fingerprint"],
            status=data["status"],
            headers=[
                (k.encode("latin-1"), v.encode("latin-1")) for k, v in data["headers"]
            ],
            body=b64decode(data["body"]),
        )

    async def save(self, key: str, response: StoredResponse) -> None:
        payload = json.dumps(
            {
                "fingerprint": response.fingerprint,
                "status": response.status,
                "headers": [
                    (k.decode("latin-1"), v.decode("latin-1"))
                    for k, v in response.headers
                ],
                "body": b64encode(response.body).decode(),
            }
        )
        try:
            await self._client.set(
                f"idempotency:{key}", payload, ex=self._settings.ttl_seconds
            )
        except RedisError as exc:
            logger.warning("Idempotent response was not saved: %s", exc)
