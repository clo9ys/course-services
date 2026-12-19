import logging
import time
from collections.abc import Callable

from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.infrastructure.rate_limit import RateLimitResult, build_result

logger = logging.getLogger(__name__)


class RedisRateLimiter:
    def __init__(self, client: Redis, clock: Callable[[], float] = time.time) -> None:
        self._client = client
        self._clock = clock

    async def hit(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        now = self._clock()
        redis_key = f"rate:{key}:{int(now // window_seconds)}"
        try:
            async with self._client.pipeline(transaction=True) as pipe:
                pipe.incr(redis_key)
                pipe.expire(redis_key, window_seconds)
                count, _ = await pipe.execute()
        except RedisError as exc:
            logger.warning("Rate limiter is unavailable: %s", exc)
            count = 0
        return build_result(int(count), limit, window_seconds, now)
