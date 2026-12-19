"""Tests for Phase 2.3.3.3 — Redis rate limiting, trusted proxy IPs, and CORS."""

import asyncio
from collections.abc import AsyncIterator

import pytest
import redis.asyncio as aioredis
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.core.redis import create_redis_client, get_redis_client
from app.main import create_app
from app.security.client_ip import resolve_client_ip
from app.security.rate_limit import (
    check_rate_limit,
    hash_rate_limit_identifier,
)
from app.services.exceptions import RateLimitError, ServiceUnavailableError
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def test_trusted_proxy_ip_resolution() -> None:
    """Verify direct peer, trusted proxy, untrusted header, and malformed IP handling."""
    # Direct peer when no trusted proxies configured
    assert (
        resolve_client_ip(
            "198.51.100.10",
            x_forwarded_for="203.0.113.5",
            x_real_ip="203.0.113.6",
            trusted_proxy_cidrs=[],
        )
        == "198.51.100.10"
    )

    # Untrusted peer cannot spoof X-Forwarded-For or X-Real-IP
    assert (
        resolve_client_ip(
            "198.51.100.20",
            x_forwarded_for="203.0.113.99",
            trusted_proxy_cidrs=["10.0.0.0/8"],
        )
        == "198.51.100.20"
    )

    # Trusted proxy resolves right-most untrusted X-Forwarded-For hop
    assert (
        resolve_client_ip(
            "10.0.0.5",
            x_forwarded_for="203.0.113.42, 10.0.0.2",
            trusted_proxy_cidrs=["10.0.0.0/8"],
        )
        == "203.0.113.42"
    )

    # Trusted proxy falls back to X-Real-IP when X-Forwarded-For absent
    assert (
        resolve_client_ip(
            "10.0.0.5",
            x_real_ip="203.0.113.77",
            trusted_proxy_cidrs=["10.0.0.0/8"],
        )
        == "203.0.113.77"
    )

    # Malformed X-Forwarded-For safely falls back to peer IP
    assert (
        resolve_client_ip(
            "10.0.0.5",
            x_forwarded_for="not-an-ip, 203.0.113.42",
            trusted_proxy_cidrs=["10.0.0.0/8"],
        )
        == "10.0.0.5"
    )
    assert resolve_client_ip(None) == "unknown"


def test_cors_settings_reject_wildcard_and_invalid_cidrs() -> None:
    """Wildcard CORS origins and invalid proxy CIDRs are rejected at config time."""
    with pytest.raises(ValidationError, match="Wildcard"):
        Settings(_env_file=None, cors_allowed_origins=["*"])

    with pytest.raises(ValidationError, match="Wildcard"):
        Settings(_env_file=None, cors_allowed_origins=["https://*.example.com"])

    with pytest.raises(ValidationError, match="trusted proxy"):
        Settings(_env_file=None, trusted_proxy_cidrs=["999.999.999.999/24"])

    defaults = Settings(_env_file=None)
    assert defaults.cors_allowed_origins == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


async def test_cors_allowed_disallowed_and_preflight() -> None:
    """Verify CORS allows configured origins, omits disallowed, and handles OPTIONS."""
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        allowed = await client.get(
            "/api/v1/health/live", headers={"Origin": "http://localhost:5173"}
        )
        assert allowed.status_code == 200
        assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert allowed.headers.get("access-control-allow-credentials") is None

        disallowed = await client.get(
            "/api/v1/health/live", headers={"Origin": "https://evil.example.com"}
        )
        assert disallowed.status_code == 200
        assert "access-control-allow-origin" not in disallowed.headers

        preflight = await client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization, Content-Type",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"


async def test_rate_limiter_fail_closed_on_redis_errors() -> None:
    """Connection errors, timeouts, and unexpected Redis responses raise 503."""

    class _ConnFailRedis:
        async def eval(
            self, _script: str, _numkeys: int, *_args: str | int
        ) -> object:
            raise RedisConnectionError("Redis down")

    class _TimeoutRedis:
        async def eval(
            self, _script: str, _numkeys: int, *_args: str | int
        ) -> object:
            await asyncio.sleep(0.2)
            return [1, 1, 0]

    class _BadShapeRedis:
        async def eval(
            self, _script: str, _numkeys: int, *_args: str | int
        ) -> object:
            return "unexpected"

    for fake in (_ConnFailRedis(), _TimeoutRedis(), _BadShapeRedis()):
        with pytest.raises(ServiceUnavailableError):
            await check_rate_limit(
                fake,
                key="rl:test:fail",
                limit=5,
                window_seconds=60,
                timeout_seconds=0.05,
            )


async def test_live_redis_sliding_window_concurrency_and_email_hash() -> None:
    """Verify atomic Redis Lua limiting under concurrency and hashed email keys."""
    settings = get_settings()
    redis_client = create_redis_client(settings)
    suffix = uuid7().hex[-8:]
    raw_email = f"  RateLimit.{suffix}@EnterpriseOS.local "
    email_hash = hash_rate_limit_identifier(raw_email)
    assert raw_email.strip().lower() not in email_hash
    assert email_hash == hash_rate_limit_identifier(f"ratelimit.{suffix}@enterpriseos.local")

    test_key = f"rl:test:concurrent:{email_hash}"
    try:
        await redis_client.ping()

        async def _attempt() -> str:
            try:
                await check_rate_limit(
                    redis_client,
                    key=test_key,
                    limit=5,
                    window_seconds=60,
                    timeout_seconds=3.0,
                )
                return "allowed"
            except RateLimitError as exc:
                assert exc.retry_after_seconds >= 1
                return "limited"

        outcomes = await asyncio.gather(*[_attempt() for _ in range(8)])
        assert outcomes.count("allowed") == 5
        assert outcomes.count("limited") == 3

        # Verify key exists in Redis without raw email
        raw_keys = [
            k.decode("utf-8") if isinstance(k, bytes) else str(k)
            for k in await redis_client.keys(f"*{suffix}*")
        ]
        assert raw_keys == []
    finally:
        await redis_client.delete(test_key)
        await redis_client.aclose()


@pytest.fixture
async def rate_limit_api_env() -> AsyncIterator[dict[str, object]]:
    """Provide an isolated FastAPI app backed by live Redis + DB for endpoint rate-limit tests."""
    settings = get_settings()
    engine = create_db_engine(settings.database_url_value)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    redis_client: aioredis.Redis = create_redis_client(settings)
    app = create_app()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_redis_client] = lambda: redis_client

    try:
        yield {"app": app, "redis": redis_client}
    finally:
        await redis_client.aclose()
        await engine.dispose()


async def test_login_and_refresh_endpoint_rate_limits_and_503(
    rate_limit_api_env: dict[str, object],
) -> None:
    """Verify /auth/login (5/email, 10/IP), /auth/refresh (20/IP), Retry-After, and 503."""
    app = rate_limit_api_env["app"]
    redis_client: aioredis.Redis = rate_limit_api_env["redis"]  # type: ignore[assignment]
    suffix = uuid7().hex[-8:]
    email = f"rluser.{suffix}@enterpriseos.local"
    email_hash = hash_rate_limit_identifier(email)
    keys_to_clean = [
        f"rl:auth:login:email:{email_hash}",
        "rl:auth:login:ip:127.0.0.1",
        "rl:auth:refresh:ip:127.0.0.1",
    ]
    await redis_client.delete(*keys_to_clean)

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
        ) as client:
            # 5 login attempts per email allowed (401 invalid credentials), 6th -> 429
            for _ in range(5):
                resp = await client.post(
                    "/api/v1/auth/login",
                    json={"email": email, "password": "Wrong-Password-2026!"},
                )
                assert resp.status_code == 401

            blocked_email = await client.post(
                "/api/v1/auth/login",
                json={"email": email.upper(), "password": "Wrong-Password-2026!"},
            )
            assert blocked_email.status_code == 429
            assert int(blocked_email.headers["retry-after"]) >= 1

            # 4 more attempts with a second email reach 10/10 on IP (6 from email1 + 4 from email2)
            email2 = f"rluser2.{suffix}@enterpriseos.local"
            keys_to_clean.append(f"rl:auth:login:email:{hash_rate_limit_identifier(email2)}")
            for _ in range(4):
                resp2 = await client.post(
                    "/api/v1/auth/login",
                    json={"email": email2, "password": "Wrong-Password-2026!"},
                )
                assert resp2.status_code == 401

            blocked_ip = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": f"rluser3.{suffix}@enterpriseos.local",
                    "password": "Wrong-Password-2026!",
                },
            )
            assert blocked_ip.status_code == 429
            assert int(blocked_ip.headers["retry-after"]) >= 1

            # 20 refresh attempts per IP allowed (401 invalid token), 21st -> 429
            for _ in range(20):
                r_resp = await client.post(
                    "/api/v1/auth/refresh",
                    json={"refresh_token": "nonexistent-refresh-token"},
                )
                assert r_resp.status_code == 401

            blocked_refresh = await client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": "nonexistent-refresh-token"},
            )
            assert blocked_refresh.status_code == 429
            assert int(blocked_refresh.headers["retry-after"]) >= 1

            # Redis failure -> 503 fail closed
            class _BrokenRedis:
                async def eval(self, *_args: object) -> object:
                    raise RedisConnectionError("Simulated outage")

            app.dependency_overrides[get_redis_client] = lambda: _BrokenRedis()  # type: ignore[attr-defined]
            outage_login = await client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "Wrong-Password-2026!"},
            )
            assert outage_login.status_code == 503

            outage_refresh = await client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": "nonexistent-refresh-token"},
            )
            assert outage_refresh.status_code == 503
    finally:
        await redis_client.delete(*keys_to_clean)
