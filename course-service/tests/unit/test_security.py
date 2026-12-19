from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest

from src.core.config import AuthSettings
from src.domain.enums import Role
from src.infrastructure.integrations.signing import SignatureError, sign, verify
from src.web.security import AuthenticationError, decode_token, issue_token

SECRET = "s" * 64
SETTINGS = AuthSettings(jwt_secret=SECRET)
USER_ID = uuid4()
NOW = datetime(2026, 12, 16, tzinfo=UTC)
SENT_AT = str(int(NOW.timestamp()))


def encode(secret: str = SECRET, algorithm: str = "HS256", **changes: Any) -> str:
    claims = {"sub": str(USER_ID), "role": "student", "exp": 4102444800} | changes
    present = {key: value for key, value in claims.items() if value is not None}
    return jwt.encode(present, secret, algorithm)


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(encode(secret="x" * 64), id="other secret"),
        pytest.param(encode(secret="", algorithm="none"), id="no signature"),
        pytest.param(encode(algorithm="HS512"), id="other algorithm"),
    ],
)
def test_invalid_token(token: str) -> None:
    with pytest.raises(AuthenticationError) as error:
        decode_token(token, SETTINGS)
    assert error.value.code == "TOKEN_INVALID"


def test_expired_token() -> None:
    token = issue_token(USER_ID, Role.ADMIN, SETTINGS, ttl=timedelta(seconds=-1))
    with pytest.raises(AuthenticationError) as error:
        decode_token(token, SETTINGS)
    assert error.value.code == "TOKEN_EXPIRED"


def test_webhook_signature_is_valid_within_tolerance() -> None:
    signature = sign(SECRET, SENT_AT, b"{}")
    verify(SECRET, SENT_AT, signature, b"{}", NOW + timedelta(seconds=300), 300)


@pytest.mark.parametrize(
    ("timestamp", "signature", "shift", "code"),
    [
        (None, "sha256=x", 0, "WEBHOOK_SIGNATURE_MISSING"),
        (SENT_AT, "sha256=x", 0, "WEBHOOK_SIGNATURE_INVALID"),
        (SENT_AT, sign(SECRET, SENT_AT, b"{}"), 301, "WEBHOOK_TIMESTAMP_EXPIRED"),
    ],
)
def test_webhook_signature_is_rejected(
    timestamp: str | None, signature: str | None, shift: int, code: str
) -> None:
    moment = NOW + timedelta(seconds=shift)
    with pytest.raises(SignatureError) as error:
        verify(SECRET, timestamp, signature, b"{}", moment, 300)
    assert error.value.code == code
