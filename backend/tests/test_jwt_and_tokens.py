"""Tests for Sub-Milestone 2.3.2.2 — HS256 JWT and opaque refresh token security."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from app.core.config import Settings
from app.core.ids import uuid7
from app.security.jwt import create_access_token, decode_access_token
from app.security.tokens import (
    constant_time_hash_equals,
    generate_refresh_token,
    hash_refresh_token,
)
from app.services.exceptions import AuthenticationError
from pydantic import SecretStr


def _test_settings() -> Settings:
    return Settings(
        _env_file=None,
        jwt_secret_key=SecretStr("unit-test-jwt-secret-key-at-least-32-chars"),
        jwt_issuer="enterpriseos",
        jwt_audience="enterpriseos-api",
        access_token_expire_minutes=15,
    )


def test_access_token_roundtrip_and_claims() -> None:
    """Valid HS256 access token encodes and decodes all required claims."""
    cfg = _test_settings()
    uid = uuid7()
    sid = uuid7()
    token = create_access_token(user_id=uid, session_id=sid, settings=cfg)

    claims = decode_access_token(token, settings=cfg)
    assert claims.user_id == uid
    assert claims.session_id == sid
    assert claims.issuer == "enterpriseos"
    assert claims.audience == "enterpriseos-api"
    assert claims.expires_at > claims.issued_at


def test_expired_and_tampered_tokens_rejected() -> None:
    """Expired tokens (beyond 10s leeway) and tampered signatures are rejected."""
    cfg = _test_settings()
    past = datetime.now(UTC) - timedelta(minutes=20)
    expired_token = create_access_token(
        user_id=uuid7(), session_id=uuid7(), settings=cfg, now=past
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(expired_token, settings=cfg)

    valid_token = create_access_token(user_id=uuid7(), session_id=uuid7(), settings=cfg)
    parts = valid_token.split(".")
    tampered = f"{parts[0]}.{parts[1]}.{'A' * len(parts[2])}"
    with pytest.raises(AuthenticationError):
        decode_access_token(tampered, settings=cfg)


def test_clock_skew_tolerance_within_10_seconds() -> None:
    """Tokens expired within the 10-second leeway remain accepted."""
    cfg = _test_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(uuid7()),
        "sid": str(uuid7()),
        "jti": str(uuid7()),
        "typ": "access",
        "iat": int((now - timedelta(minutes=15, seconds=5)).timestamp()),
        "exp": int((now - timedelta(seconds=5)).timestamp()),
        "iss": cfg.jwt_issuer,
        "aud": cfg.jwt_audience,
    }
    token = jwt.encode(payload, cfg.jwt_secret_key.get_secret_value(), algorithm="HS256")
    claims = decode_access_token(token, settings=cfg)
    assert claims.issuer == cfg.jwt_issuer


def test_alg_none_wrong_issuer_audience_typ_and_missing_claims_rejected() -> None:
    """Reject alg=none, wrong issuer/audience, wrong typ, missing claims, and bad UUIDs."""
    cfg = _test_settings()
    now = datetime.now(UTC)
    base_payload = {
        "sub": str(uuid7()),
        "sid": str(uuid7()),
        "jti": str(uuid7()),
        "typ": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=15)).timestamp()),
        "iss": cfg.jwt_issuer,
        "aud": cfg.jwt_audience,
    }

    # alg=none
    none_token = jwt.encode(base_payload, "", algorithm="none")
    with pytest.raises(AuthenticationError):
        decode_access_token(none_token, settings=cfg)

    # Wrong issuer
    bad_iss = jwt.encode(
        {**base_payload, "iss": "other-issuer"},
        cfg.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(bad_iss, settings=cfg)

    # Wrong audience
    bad_aud = jwt.encode(
        {**base_payload, "aud": "other-audience"},
        cfg.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(bad_aud, settings=cfg)

    # Wrong typ
    bad_typ = jwt.encode(
        {**base_payload, "typ": "refresh"},
        cfg.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(bad_typ, settings=cfg)

    # Missing sid claim
    missing_sid = dict(base_payload)
    missing_sid.pop("sid")
    no_sid_token = jwt.encode(
        missing_sid, cfg.jwt_secret_key.get_secret_value(), algorithm="HS256"
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(no_sid_token, settings=cfg)

    # Invalid UUID in sub
    bad_uuid = jwt.encode(
        {**base_payload, "sub": "not-a-uuid"},
        cfg.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(bad_uuid, settings=cfg)


def test_refresh_token_generation_and_sha256_hashing() -> None:
    """Opaque refresh tokens are high-entropy and hashed deterministically with SHA-256."""
    t1 = generate_refresh_token()
    t2 = generate_refresh_token()
    assert t1 != t2
    assert len(t1) >= 40

    h1 = hash_refresh_token(t1)
    h2 = hash_refresh_token(t1)
    assert len(h1) == 64
    assert t1 not in h1
    assert constant_time_hash_equals(h1, h2) is True
    assert constant_time_hash_equals(h1, hash_refresh_token(t2)) is False
