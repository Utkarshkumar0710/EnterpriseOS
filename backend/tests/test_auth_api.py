"""Integration tests for Phase 2.3.3.1 — Backend Authentication APIs."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from app.api.dependencies import get_actor_context, get_authenticated_actor
from app.core.config import get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.core.redis import get_redis_client
from app.main import create_app
from app.models.identity import Role, User, UserRole
from app.repositories.session_repository import SessionRepository
from app.security.context import ROLE_EMPLOYEE, ActorContext
from app.security.jwt import decode_access_token
from app.security.passwords import hash_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from app.services.role_service import RoleService
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest.fixture
async def auth_api_env() -> AsyncIterator[dict[str, object]]:
    """Provision a test FastAPI app, DB session override, and active user."""
    settings = get_settings()
    engine = create_db_engine(settings.database_url_value)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    suffix = uuid7().hex[-8:]
    user_pw = "Enterprise-API-User-2026!"
    user_id = uuid7()

    async with factory() as session:
        await RoleService(session).ensure_initial_roles()
        emp_role = (
            await session.execute(select(Role).where(Role.name == ROLE_EMPLOYEE))
        ).scalar_one()
        user = User(
            id=user_id,
            employee_code=f"EMP-API-{suffix}",
            email=f"apiuser.{suffix}@enterpriseos.local",
            password_hash=hash_password(user_pw),
            full_name="API Auth User",
            is_active=True,
            must_change_password=True,
        )
        session.add(user)
        await session.flush()
        session.add(UserRole(user_id=user.id, role_id=emp_role.id, is_primary=True))
        await session.commit()

    app = create_app()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    class _AllowAllRedis:
        async def eval(self, *_args: object) -> list[int]:
            return [1, 1, 0]

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_redis_client] = lambda: _AllowAllRedis()

    try:
        yield {
            "app": app,
            "factory": factory,
            "user_id": user_id,
            "email": f"apiuser.{suffix}@enterpriseos.local",
            "password": user_pw,
        }
    finally:
        await engine.dispose()


async def test_login_success_invalid_and_payload_validation(
    auth_api_env: dict[str, object],
) -> None:
    """Verify /auth/login success, generic 401 failure, and 422 payload validation."""
    app = auth_api_env["app"]
    email: str = auth_api_env["email"]  # type: ignore[assignment]
    password: str = auth_api_env["password"]  # type: ignore[assignment]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # Extra field rejected (extra="forbid")
        bad_payload = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password, "role": "admin"},
        )
        assert bad_payload.status_code == 422

        # Wrong password -> generic 401
        wrong_pw = "Wrong-API-Password-2026!"
        bad_login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": wrong_pw},
        )
        assert bad_login.status_code == 401
        assert bad_login.json()["detail"] == "Invalid credentials."

        # Valid login -> 200 with sanitized user
        ok_login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert ok_login.status_code == 200
        body = ok_login.json()
        assert body["token_type"] == "bearer"  # noqa: S105
        assert body["expires_in"] == 900
        assert body["access_token"]
        assert body["refresh_token"]
        assert body["user"]["email"] == email
        assert "password_hash" not in body["user"]
        assert "refresh_token_hash" not in body["user"]


async def test_refresh_success_invalid_and_expired(
    auth_api_env: dict[str, object],
) -> None:
    """Verify /auth/refresh rotation, invalid token, and expired token rejection."""
    app = auth_api_env["app"]
    factory: async_sessionmaker[AsyncSession] = auth_api_env["factory"]  # type: ignore[assignment]
    user_id: uuid.UUID = auth_api_env["user_id"]  # type: ignore[assignment]
    email: str = auth_api_env["email"]  # type: ignore[assignment]
    password: str = auth_api_env["password"]  # type: ignore[assignment]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        login_resp = await client.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        )
        rt1 = login_resp.json()["refresh_token"]

        # Valid refresh rotates token
        ref_resp = await client.post(
            "/api/v1/auth/refresh", json={"refresh_token": rt1}
        )
        assert ref_resp.status_code == 200
        rt2 = ref_resp.json()["refresh_token"]
        assert rt2 != rt1

        # Replaying old token fails with 401
        replay_resp = await client.post(
            "/api/v1/auth/refresh", json={"refresh_token": rt1}
        )
        assert replay_resp.status_code == 401

        # Random unknown token fails with 401
        bad_rt = await client.post(
            "/api/v1/auth/refresh", json={"refresh_token": "unknown-refresh-token"}
        )
        assert bad_rt.status_code == 401

    # Expired refresh token fails with 401
    expired_raw = generate_refresh_token()
    async with factory() as session:
        await SessionRepository(session).create_session(
            user_id=user_id,
            refresh_token_hash=hash_refresh_token(expired_raw),
            family_id=uuid7(),
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        exp_resp = await client.post(
            "/api/v1/auth/refresh", json={"refresh_token": expired_raw}
        )
        assert exp_resp.status_code == 401


async def test_me_logout_logout_all_and_change_password(
    auth_api_env: dict[str, object],
) -> None:
    """Verify /auth/me, /auth/logout, /auth/logout-all, and /auth/change-password."""
    app = auth_api_env["app"]
    factory: async_sessionmaker[AsyncSession] = auth_api_env["factory"]  # type: ignore[assignment]
    user_id: uuid.UUID = auth_api_env["user_id"]  # type: ignore[assignment]
    email: str = auth_api_env["email"]  # type: ignore[assignment]
    password: str = auth_api_env["password"]  # type: ignore[assignment]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # Unauthenticated /me fails closed with 401
        app.dependency_overrides.pop(get_actor_context, None)  # type: ignore[attr-defined]
        app.dependency_overrides.pop(get_authenticated_actor, None)  # type: ignore[attr-defined]
        unauth_me = await client.get("/api/v1/auth/me")
        assert unauth_me.status_code == 401

        # Create two sessions via login
        l1 = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        l2 = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        sid1 = decode_access_token(l1.json()["access_token"]).session_id
        sid2 = decode_access_token(l2.json()["access_token"]).session_id

        actor = ActorContext(
            user_id=user_id,
            role_names=frozenset({ROLE_EMPLOYEE}),
            session_id=sid1,
        )
        app.dependency_overrides[get_actor_context] = lambda: actor  # type: ignore[attr-defined]
        app.dependency_overrides[get_authenticated_actor] = lambda: actor  # type: ignore[attr-defined]

        # GET /auth/me
        me_resp = await client.get("/api/v1/auth/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["email"] == email
        assert "password_hash" not in me_resp.json()

        # Short password rejected by schema (422)
        short_pw = "too-short"
        bad_cp = await client.post(
            "/api/v1/auth/change-password",
            json={"current_password": password, "new_password": short_pw},
        )
        assert bad_cp.status_code == 422

        # Wrong current password rejected (401)
        wrong_cur = "Wrong-Current-Pass-2026!"
        new_pw = "Updated-Strong-Pass-2026!"
        fail_cp = await client.post(
            "/api/v1/auth/change-password",
            json={"current_password": wrong_cur, "new_password": new_pw},
        )
        assert fail_cp.status_code == 401

        # Successful password change keeps sid1 and revokes sid2
        ok_cp = await client.post(
            "/api/v1/auth/change-password",
            json={"current_password": password, "new_password": new_pw},
        )
        assert ok_cp.status_code == 200

        async with factory() as session:
            repo = SessionRepository(session)
            assert await repo.get_active_by_id(sid1) is not None
            assert await repo.get_active_by_id(sid2) is None

        # Logout revokes current session sid1
        out_resp = await client.post("/api/v1/auth/logout")
        assert out_resp.status_code == 200
        async with factory() as session:
            assert await SessionRepository(session).get_active_by_id(sid1) is None

        # Login again with new password, then logout-all
        l3 = await client.post("/api/v1/auth/login", json={"email": email, "password": new_pw})
        assert l3.status_code == 200
        out_all = await client.post("/api/v1/auth/logout-all")
        assert out_all.status_code == 200
        assert out_all.json()["revoked_sessions"] >= 1
