from datetime import datetime, timedelta
from uuid import UUID

import jwt

from src.application.principal import Principal
from src.core.config import AuthSettings
from src.domain.enums import Role
from src.domain.models import utcnow


class AuthenticationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def issue_token(
    user_id: UUID,
    role: Role,
    settings: AuthSettings,
    ttl: timedelta = timedelta(hours=12),
    now: datetime | None = None,
) -> str:
    issued_at = now or utcnow()
    claims = {
        "sub": str(user_id),
        "role": role.value,
        "iat": int(issued_at.timestamp()),
        "exp": int((issued_at + ttl).timestamp()),
    }
    return jwt.encode(
        claims, settings.jwt_secret.get_secret_value(), settings.jwt_algorithm
    )


def decode_token(token: str, settings: AuthSettings) -> Principal:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            leeway=settings.leeway_seconds,
            options={"require": ["sub", "role", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("TOKEN_EXPIRED", "Токен истёк") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("TOKEN_INVALID", "Токен недействителен") from exc
    try:
        return Principal(user_id=UUID(claims["sub"]), role=Role(claims["role"]))
    except (ValueError, TypeError) as exc:
        raise AuthenticationError("TOKEN_INVALID", "Токен недействителен") from exc
