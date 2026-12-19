from src.infrastructure.idempotency import InMemoryIdempotencyStore, StoredResponse
from src.infrastructure.rate_limit import InMemoryRateLimiter


class ManualClock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


async def test_rate_limit_resets_in_next_window() -> None:
    clock = ManualClock(120)
    limiter = InMemoryRateLimiter(clock)
    results = [await limiter.hit("user", 2, 60) for _ in range(3)]
    assert [r.allowed for r in results] == [True, True, False]
    assert [r.remaining for r in results] == [1, 0, 0]
    clock.now = 179
    assert (await limiter.hit("user", 2, 60)).retry_after == 1
    clock.now = 180
    assert (await limiter.hit("user", 2, 60)).allowed


async def test_rate_limit_keys_are_independent() -> None:
    limiter = InMemoryRateLimiter(ManualClock(0))
    assert (await limiter.hit("first", 1, 60)).allowed
    assert (await limiter.hit("second", 1, 60)).allowed
    assert not (await limiter.hit("first", 1, 60)).allowed


async def test_idempotent_response_expires() -> None:
    clock = ManualClock(0)
    store = InMemoryIdempotencyStore(ttl_seconds=10, clock=clock)
    response = StoredResponse("fingerprint", 201, [], b"{}")
    await store.save("key", response)
    clock.now = 9
    assert await store.get("key") == response
    clock.now = 10
    assert await store.get("key") is None
