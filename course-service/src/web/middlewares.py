import hashlib
import logging
import time
from uuid import UUID, uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.context import request_id_var
from src.infrastructure.idempotency import (
    IdempotencyStore,
    IdempotencyUnavailableError,
    StoredResponse,
)

REQUEST_ID_HEADER = "X-Request-ID"
HEALTH_PATH = "/service/"

logger = logging.getLogger(__name__)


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
        status = 500

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                headers["X-Process-Time"] = f"{time.perf_counter() - started:.4f}"
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            if scope["path"] != HEALTH_PATH:
                logger.info(
                    "%s %s -> %d (%.1f ms)",
                    scope["method"],
                    scope["path"],
                    status,
                    (time.perf_counter() - started) * 1000,
                )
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
        try:
            async with self._store.lock(key):
                stored = await self._store.get(key)
                if stored is None:
                    await self._execute(scope, receive, send, body, key, fingerprint)
                elif stored.fingerprint != fingerprint:
                    await self._reject(
                        scope,
                        receive,
                        send,
                        422,
                        "IDEMPOTENCY_KEY_REUSED",
                        "Ключ уже использован с другим телом запроса",
                    )
                else:
                    await self._replay(stored, send)
        except IdempotencyUnavailableError:
            await self._reject(
                scope,
                receive,
                send,
                503,
                "IDEMPOTENCY_UNAVAILABLE",
                "Не удалось проверить ключ идемпотентности, повторите запрос",
            )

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
            await self._store.save(
                key,
                StoredResponse(
                    fingerprint=fingerprint,
                    status=status,
                    headers=list(start.get("headers", [])),
                    body=b"".join(chunks),
                ),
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
    async def _reject(
        scope: Scope,
        receive: Receive,
        send: Send,
        status: int,
        code: str,
        message: str,
    ) -> None:
        response = JSONResponse(
            status_code=status,
            media_type="application/problem+json",
            headers={"Retry-After": "1"} if status == 503 else None,
            content={
                "code": code,
                "message": message,
                "status": status,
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
