"""HS256 JWT creation and strict verification for EnterpriseOS access tokens."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from jwt import PyJWTError

from app.core.config import Settings, get_settings
from app.core.ids import uuid7
from app.services.exceptions import AuthenticationError

_ALLOWED_ALGORITHM = "HS256"
_CLOCK_SKEW_LEEWAY_SECONDS = 10
_REQUIRED_CLAIMS = ["sub", "sid", "jti", "typ", "iat", "exp", "iss", "aud"]


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Validated claims extracted from an EnterpriseOS access JWT."""

    user_id: uuid.UUID
    session_id: uuid.UUID
    jti: uuid.UUID
    issued_at: datetime
    expires_at: datetime
    issuer: str
    audience: str


def create_access_token(
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> str:
    """Sign an HS256 access JWT with required claims and bounded lifetime."""
    cfg = settings or get_settings()
    if cfg.jwt_algorithm != _ALLOWED_ALGORITHM:
        raise ValueError("Unsupported JWT signing algorithm.")

    issued_at = (now or datetime.now(UTC)).astimezone(UTC)
    expires_at = issued_at + timedelta(minutes=cfg.access_token_expire_minutes)
    payload: dict[str, object] = {
        "sub": str(user_id),
        "sid": str(session_id),
        "jti": str(uuid7()),
        "typ": "access",
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": cfg.jwt_issuer,
        "aud": cfg.jwt_audience,
    }
    return jwt.encode(
        payload,
        cfg.jwt_secret_key.get_secret_value(),
        algorithm=_ALLOWED_ALGORITHM,
    )


def decode_access_token(
    token: str,
    *,
    settings: Settings | None = None,
) -> AccessTokenClaims:
    """Verify an HS256 access JWT and validate all required claims."""
    if not token or not isinstance(token, str):
        raise AuthenticationError("Invalid or missing access token.")

    cfg = settings or get_settings()
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != _ALLOWED_ALGORITHM:
            raise AuthenticationError("Invalid access token algorithm.")

        payload = jwt.decode(
            token,
            cfg.jwt_secret_key.get_secret_value(),
            algorithms=[_ALLOWED_ALGORITHM],
            issuer=cfg.jwt_issuer,
            audience=cfg.jwt_audience,
            leeway=_CLOCK_SKEW_LEEWAY_SECONDS,
            options={
                "require": _REQUIRED_CLAIMS,
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except AuthenticationError:
        raise
    except PyJWTError as exc:
        raise AuthenticationError("Invalid or expired access token.") from exc

    if payload.get("typ") != "access":
        raise AuthenticationError("Invalid access token type.")

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
        jti = uuid.UUID(str(payload["jti"]))
        issued_at = datetime.fromtimestamp(int(payload["iat"]), tz=UTC)
        expires_at = datetime.fromtimestamp(int(payload["exp"]), tz=UTC)
    except (KeyError, TypeError, ValueError) as exc:
        raise AuthenticationError("Invalid access token claims.") from exc

    return AccessTokenClaims(
        user_id=user_id,
        session_id=session_id,
        jti=jti,
        issued_at=issued_at,
        expires_at=expires_at,
        issuer=str(payload["iss"]),
        audience=str(payload["aud"]),
    )
