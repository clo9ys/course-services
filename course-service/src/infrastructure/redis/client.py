from redis.asyncio import Redis

from src.core.config import RedisSettings


def build_redis(settings: RedisSettings) -> Redis | None:
    if not settings.url:
        return None
    return Redis.from_url(
        settings.url,
        socket_timeout=settings.timeout_seconds,
        socket_connect_timeout=settings.timeout_seconds,
    )
