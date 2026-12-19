import logging
import random
from typing import Protocol
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

TTL_JITTER = 0.1


class Identified(Protocol):
    id: UUID


class RedisEntityCache[T: Identified]:
    def __init__(
        self, client: Redis, entity: type[T], prefix: str, ttl_seconds: int
    ) -> None:
        self._client = client
        self._adapter: TypeAdapter[T] = TypeAdapter(entity)
        self._prefix = prefix
        self._ttl_ms = ttl_seconds * 1000

    async def get(self, entity_id: UUID) -> T | None:
        try:
            raw = await self._client.get(self._key(entity_id))
        except RedisError as exc:
            logger.warning("Cache read failed: %s", exc)
            return None
        if raw is None:
            return None
        try:
            return self._adapter.validate_json(raw)
        except ValidationError:
            logger.warning("Cached %s has an old format", self._key(entity_id))
            return None

    async def put(self, entity: T) -> None:
        ttl = int(self._ttl_ms * random.uniform(1 - TTL_JITTER, 1 + TTL_JITTER))
        try:
            await self._client.set(
                self._key(entity.id), self._adapter.dump_json(entity), px=ttl
            )
        except RedisError as exc:
            logger.warning("Cache write failed: %s", exc)

    async def evict(self, entity_id: UUID) -> None:
        try:
            await self._client.delete(self._key(entity_id))
        except RedisError as exc:
            logger.warning("Cache eviction failed: %s", exc)

    def _key(self, entity_id: UUID) -> str:
        return f"{self._prefix}:{entity_id}"
