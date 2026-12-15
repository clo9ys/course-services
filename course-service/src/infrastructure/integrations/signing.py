import hashlib
import hmac
from datetime import datetime


class SignatureError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def sign(secret: str, timestamp: str, body: bytes) -> str:
    digest = hmac.new(
        secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    return f"sha256={digest}"


def verify(
    secret: str,
    timestamp: str | None,
    signature: str | None,
    body: bytes,
    now: datetime,
    tolerance_seconds: int,
) -> None:
    if not timestamp or not signature:
        raise SignatureError("WEBHOOK_SIGNATURE_MISSING", "Нет подписи вебхука")
    try:
        sent_at = int(timestamp)
    except ValueError as exc:
        raise SignatureError(
            "WEBHOOK_SIGNATURE_INVALID", "Подпись вебхука недействительна"
        ) from exc
    if abs(now.timestamp() - sent_at) > tolerance_seconds:
        raise SignatureError("WEBHOOK_TIMESTAMP_EXPIRED", "Вебхук устарел")
    if not hmac.compare_digest(sign(secret, timestamp, body), signature):
        raise SignatureError(
            "WEBHOOK_SIGNATURE_INVALID", "Подпись вебхука недействительна"
        )
