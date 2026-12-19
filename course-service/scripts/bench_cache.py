import argparse
import asyncio
import os
import statistics
import time
from uuid import UUID, uuid4

from httpx2 import AsyncClient, Limits

from src.core.config import AuthSettings
from src.domain.enums import Role
from src.web.security import issue_token


def headers(user_id: UUID, role: Role) -> dict[str, str]:
    auth = AuthSettings(jwt_secret=os.environ["AUTH__JWT_SECRET"])
    token = issue_token(user_id, role, auth)
    return {"Authorization": f"Bearer {token}"}


async def measure(
    client: AsyncClient, url: str, auth: dict[str, str], requests: int, users: int
) -> str:
    durations: list[float] = []
    queue = iter(range(requests))

    async def user() -> None:
        for _ in queue:
            started = time.perf_counter()
            response = await client.get(url, headers=auth)
            response.raise_for_status()
            durations.append((time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    await asyncio.gather(*(user() for _ in range(users)))
    total = time.perf_counter() - started
    quantiles = statistics.quantiles(durations, n=100)
    return (
        f"p50={quantiles[49]:.1f}ms p95={quantiles[94]:.1f}ms "
        f"p99={quantiles[98]:.1f}ms rps={requests / total:.0f}"
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description="Сравнить чтение курса с кешем и без")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--requests", type=int, default=3000)
    parser.add_argument("--users", type=int, default=20)
    args = parser.parse_args()
    admin, student = headers(uuid4(), Role.ADMIN), uuid4()
    limits = Limits(max_connections=args.users)
    async with AsyncClient(base_url=args.url, limits=limits, timeout=10) as client:
        response = await client.post(
            "/api/v1/courses",
            headers=admin | {"Idempotency-Key": str(uuid4())},
            json={
                "title": "Backend-разработка на Python",
                "description": "Курс по проектированию и разработке backend-сервисов",
                "teacher_id": str(uuid4()),
                "status": "ACTIVE",
            },
        )
        url = f"/api/v1/courses/{response.raise_for_status().json()['id']}"
        enrolled = await client.post(
            f"{url}/students/{student}",
            headers=admin | {"Idempotency-Key": str(uuid4())},
        )
        enrolled.raise_for_status()
        await measure(client, url, admin, 200, args.users)
        for name, auth in (
            ("admin", admin),
            ("student", headers(student, Role.STUDENT)),
        ):
            print(name, await measure(client, url, auth, args.requests, args.users))


if __name__ == "__main__":
    asyncio.run(main())
