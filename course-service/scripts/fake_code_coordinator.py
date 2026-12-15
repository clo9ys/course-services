import asyncio
import json
import logging
import random
import time
from typing import Annotated, Any
from uuid import uuid4

import httpx2 as httpx
from fastapi import BackgroundTasks, FastAPI, Header

from src.core.config import get_settings
from src.infrastructure.integrations.signing import sign

logger = logging.getLogger("uvicorn.error")
app = FastAPI(title="Fake code-coordinator")
accepted: dict[str, str] = {}


async def report(payload: dict[str, Any]) -> None:
    await asyncio.sleep(2)
    result = random.choice(["passed", "passed", "failed", "error"])
    event = {
        "event_id": str(uuid4()),
        "external_id": payload["external_id"],
        "result": result,
        "report_url": f"https://ci.example.com/reports/{payload['external_id']}",
        "artifacts": (
            []
            if result == "error"
            else [
                {"name": "pytest.xml", "url": "https://ci.example.com/pytest.xml"},
                {"name": "ruff.txt", "url": "https://ci.example.com/ruff.txt"},
            ]
        ),
    }
    body = json.dumps(event).encode()
    timestamp = str(int(time.time()))
    secret = get_settings().webhook.secret.get_secret_value()
    async with httpx.AsyncClient(timeout=5) as client:
        for attempt in range(1, 6):
            try:
                response = await client.post(
                    payload["callback_url"],
                    content=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-Signature": sign(secret, timestamp, body),
                        "X-Signature-Timestamp": timestamp,
                    },
                )
            except httpx.TransportError:
                logger.warning("Webhook attempt %d failed", attempt)
            else:
                logger.info("Webhook %s -> %d", result, response.status_code)
                if response.status_code < 500:
                    return
            await asyncio.sleep(attempt)


@app.post("/api/v1/checks", status_code=202)
async def start_check(
    payload: dict[str, Any],
    background: BackgroundTasks,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> dict[str, str]:
    if idempotency_key in accepted:
        return {"check_id": accepted[idempotency_key]}
    accepted[idempotency_key] = str(uuid4())
    background.add_task(report, payload)
    return {"check_id": accepted[idempotency_key]}
