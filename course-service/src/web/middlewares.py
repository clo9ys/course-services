import asyncio
import hashlib
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID, uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.context import request_id_var

REQUEST_ID_HEADER = "X-Request-ID"


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = self._incoming_id(scope) or str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                headers["X-Process-Time"] = f"{time.perf_counter() - started:.4f}"
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            request_id_var.reset(token)

    @staticmethod
    def _incoming_id(scope: Scope) -> str | None:
        value = Headers(scope=scope).get(REQUEST_ID_HEADER)
        if not value:
            return None
        try:
            return str(UUID(value))
        except ValueError:
            return None


@dataclass(frozen=True)
class StoredResponse:
    fingerprint: str
    status: int
    headers: list[tuple[bytes, bytes]]
    body: bytes
    expires_at: float


class IdempotencyStore:
    def __init__(
        self, ttl_seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._responses: dict[str, StoredResponse] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._waiters: dict[str, int] = {}

    @asynccontextmanager
    async def lock(self, key: str) -> AsyncGenerator[None]:
        lock = self._locks.setdefault(key, asyncio.Lock())
        self._waiters[key] = self._waiters.get(key, 0) + 1
        try:
            async with lock:
                yield
        finally:
            self._waiters[key] -= 1
            if self._waiters[key] == 0:
                del self._waiters[key]
                del self._locks[key]

    def get(self, key: str) -> StoredResponse | None:
        stored = self._responses.get(key)
        if stored is not None and stored.expires_at <= self._clock():
            del self._responses[key]
            return None
        return stored

    def save(
        self,
        key: str,
        fingerprint: str,
        status: int,
        headers: list[tuple[bytes, bytes]],
        body: bytes,
    ) -> None:
        self._responses[key] = StoredResponse(
            fingerprint=fingerprint,
            status=status,
            headers=headers,
            body=body,
            expires_at=self._clock() + self._ttl,
        )


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp, store: IdempotencyStore) -> None:
        self.app = app
        self._store = store

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        idempotency_key = headers.get("idempotency-key")
        if not idempotency_key:
            await self.app(scope, receive, send)
            return
        body = await self._read_body(receive)
        key = hashlib.sha256(
            "|".join(
                (headers.get("authorization", ""), scope["path"], idempotency_key)
            ).encode()
        ).hexdigest()
        fingerprint = hashlib.sha256(body).hexdigest()
        async with self._store.lock(key):
            stored = self._store.get(key)
            if stored is None:
                await self._execute(scope, receive, send, body, key, fingerprint)
            elif stored.fingerprint != fingerprint:
                await self._reject(scope, receive, send)
            else:
                await self._replay(stored, send)

    async def _execute(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        body: bytes,
        key: str,
        fingerprint: str,
    ) -> None:
        body_sent = False
        start: Message = {}
        chunks: list[bytes] = []

        async def replay_receive() -> Message:
            nonlocal body_sent
            if body_sent:
                return await receive()
            body_sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        async def capture_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                start.update(message)
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
            await send(message)

        await self.app(scope, replay_receive, capture_send)
        status = start.get("status", 500)
        if 200 <= status < 300:
            self._store.save(
                key,
                fingerprint,
                status,
                list(start.get("headers", [])),
                b"".join(chunks),
            )

    @staticmethod
    async def _replay(stored: StoredResponse, send: Send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": stored.status,
                "headers": [*stored.headers, (b"idempotent-replayed", b"true")],
            }
        )
        await send({"type": "http.response.body", "body": stored.body})

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=422,
            media_type="application/problem+json",
            content={
                "code": "IDEMPOTENCY_KEY_REUSED",
                "message": "Ключ уже использован с другим телом запроса",
                "status": 422,
                "path": scope["path"],
                "request_id": scope.get("state", {}).get("request_id", "-"),
            },
        )
        await response(scope, receive, send)

    @staticmethod
    async def _read_body(receive: Receive) -> bytes:
        chunks = []
        more_body = True
        while more_body:
            message = await receive()
            chunks.append(message.get("body", b""))
            more_body = message.get("more_body", False)
        return b"".join(chunks)
