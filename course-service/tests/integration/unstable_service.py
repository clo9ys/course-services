import asyncio
import os
import random
import signal
import sys
import time

from fastapi import FastAPI, Query, Response
from fastapi.responses import StreamingResponse

app = FastAPI()


async def not_stable_stream(delay):
    yield b"1" * 1_000
    yield b"2" * 1_000
    await asyncio.sleep(delay)
    raise ConnectionResetError
    yield b"3" * 1_000
    yield b"4" * 1_000


@app.get("/")
async def _(
    status_code: int = Query(default=200),
    delay: int = Query(default=None),
    bet_on_fail: float = Query(default=None),
    broken_content: bool = Query(default=False),
    broken_stream: bool = Query(default=False),
    shutdown: bool = Query(default=False),
):
    """
    .../?status_code=500
    .../?delay=5
    .../?bet_on_fail=0.5
    .../?broken_content=true
    .../?broken_stream=true&delay=3
    .../?shutdown=true&delay=3
    """
    if delay:
        time.sleep(delay)
    if bet_on_fail:
        if random.random() < bet_on_fail:
            sys.exit()
    if broken_content:
        return Response(status_code=status_code, headers={"Content-Length": "1"})
    if broken_stream:
        return StreamingResponse(not_stable_stream(delay))
    if shutdown:
        await asyncio.sleep(delay)
        os.kill(os.getpid(), signal.SIGTERM)
    return Response(status_code=status_code)
