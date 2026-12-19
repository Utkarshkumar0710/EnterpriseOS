"""End-to-end JWT Bearer and ActorContext integration tests (Phase 2.3.3.2)."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import jwt as pyjwt
import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.core.redis import get_redis_client
from app.main import create_app
from app.models.identity import Department, Role, User, UserDepartment, UserRole
from app.repositories.session_repository import SessionRepository
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE
from app.security.jwt import create_access_token
from app.security.passwords import hash_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from app.services.role_service import RoleService
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest.fixture
async def jwt_actor_env() -> AsyncIterator[dict[str, object]]:
    """Provision admin, employee, forced-password-change, and other users with real DB rows."""
    settings = get_settings()
    engine = create_db_engine(settings.database_url_value)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    suffix = uuid7().hex[-8:]
    pw = "Jwt-Integration-Pass-2026!"

    async with factory() as session:
        await RoleService(session).ensure_initial_roles()
        emp_role = (
            await session.execute(select(Role).where(Role.name == ROLE_EMPLOYEE))
        ).scalar_one()
        admin_role = (
            await session.execute(select(Role).where(Role.name == ROLE_ADMIN))
        ).scalar_one()

        dept = Department(
            id=uuid7(),
            name=f"JWTDept-{suffix}",
            code=f"JWTD{suffix.upper()}",
            is_active=True,
        )
        session.add(dept)
        await session.flush()

        admin_user = User(
            id=uuid7(),
            employee_code=f"EMP-JADM-{suffix}",
            email=f"jadmin.{suffix}@enterpriseos.local",
            password_hash=hash_password(pw),
            full_name="JWT Admin",
            is_active=True,
            must_change_password=False,
        )
        emp_user = User(
            id=uuid7(),
            employee_code=f"EMP-JEMP-{suffix}",
            email=f"jemp.{suffix}@enterpriseos.local",
            password_hash=hash_password(pw),
            full_name="JWT Employee",
            is_active=True,
            must_change_password=False,
        )
        mcp_user = User(
            id=uuid7(),
            employee_code=f"EMP-JMCP-{suffix}",
            email=f"jmcp.{suffix}@enterpriseos.local",
            password_hash=hash_password(pw),
            full_name="JWT Must Change PW",
            is_active=True,
            must_change_password=True,
        )
        session.add_all([admin_user, emp_user, mcp_user])
        await session.flush()

        session.add_all(
            [
                UserRole(user_id=admin_user.id, role_id=admin_role.id, is_primary=True),
                UserRole(user_id=emp_user.id, role_id=emp_role.id, is_primary=True),
                UserRole(user_id=mcp_user.id, role_id=admin_role.id, is_primary=True),
                UserDepartment(
                    id=uuid7(), user_id=admin_user.id, department_id=dept.id, is_primary=True
                ),
                UserDepartment(
                    id=uuid7(), user_id=emp_user.id, department_id=dept.id, is_primary=True
                ),
                UserDepartment(
                    id=uuid7(), user_id=mcp_user.id, department_id=dept.id, is_primary=True
                ),
            ]
        )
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
            "dept": dept,
            "admin_user": admin_user,
            "emp_user": emp_user,
            "mcp_user": mcp_user,
            "password": pw,
        }
    finally:
        await engine.dispose()


async def test_jwt_header_and_token_validation_failures(
    jwt_actor_env: dict[str, object],
) -> None:
    """Reject missing, malformed, tampered, expired, wrong-iss/aud/typ, and bad-UUID JWTs."""
    app = jwt_actor_env["app"]
    admin_user: User = jwt_actor_env["admin_user"]  # type: ignore[assignment]
    cfg = get_settings()
    secret = cfg.jwt_secret_key.get_secret_value()
    now = datetime.now(UTC)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # 1. Missing Authorization header
        assert (await client.get("/api/v1/users")).status_code == 401
        assert (await client.get("/api/v1/auth/me")).status_code == 401

        # 2. Invalid Bearer format
        assert (
            await client.get("/api/v1/users", headers={"Authorization": "Basic abc"})
        ).status_code == 401
        assert (
            await client.get("/api/v1/users", headers={"Authorization": "Bearer"})
        ).status_code == 401

        # 3. Malformed JWT
        assert (
            await client.get("/api/v1/users", headers={"Authorization": "Bearer not.a.jwt"})
        ).status_code == 401

        # 4. Tampered JWT signature
        valid = create_access_token(user_id=admin_user.id, session_id=uuid7(), settings=cfg)
        parts = valid.split(".")
        tampered = f"{parts[0]}.{parts[1]}.{'A' * len(parts[2])}"
        assert (
            await client.get("/api/v1/users", headers={"Authorization": f"Bearer {tampered}"})
        ).status_code == 401

        # 5. Expired JWT
        expired = create_access_token(
            user_id=admin_user.id,
            session_id=uuid7(),
            settings=cfg,
            now=now - timedelta(minutes=20),
        )
        assert (
            await client.get("/api/v1/users", headers={"Authorization": f"Bearer {expired}"})
        ).status_code == 401

        base = {
            "sub": str(admin_user.id),
            "sid": str(uuid7()),
            "jti": str(uuid7()),
            "typ": "access",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "iss": cfg.jwt_issuer,
            "aud": cfg.jwt_audience,
        }

        # 6. Wrong issuer / audience
        for bad_claims in (
            {**base, "iss": "wrong-issuer"},
            {**base, "aud": "wrong-audience"},
            {**base, "typ": "refresh"},
            {**base, "sub": "not-a-uuid"},
            {**base, "sid": "not-a-uuid"},
        ):
            tok = pyjwt.encode(bad_claims, secret, algorithm="HS256")
            assert (
                await client.get("/api/v1/users", headers={"Authorization": f"Bearer {tok}"})
            ).status_code == 401


async def test_database_session_and_user_state_validation(
    jwt_actor_env: dict[str, object],
) -> None:
    """Verify nonexistent, revoked, expired, cross-user sessions, and inactive users return 401."""
    app = jwt_actor_env["app"]
    factory: async_sessionmaker[AsyncSession] = jwt_actor_env["factory"]  # type: ignore[assignment]
    admin_user: User = jwt_actor_env["admin_user"]  # type: ignore[assignment]
    emp_user: User = jwt_actor_env["emp_user"]  # type: ignore[assignment]
    password: str = jwt_actor_env["password"]  # type: ignore[assignment]
    cfg = get_settings()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # 9. Valid JWT with nonexistent session
        ghost_jwt = create_access_token(user_id=admin_user.id, session_id=uuid7(), settings=cfg)
        assert (
            await client.get("/api/v1/users", headers={"Authorization": f"Bearer {ghost_jwt}"})
        ).status_code == 401

        # Login as admin to get real active session + token
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": admin_user.email, "password": password},
        )
        assert login_resp.status_code == 200
        admin_token = login_resp.json()["access_token"]

        # Decode sid via /auth/me first to verify it works
        assert (
            await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_token}"})
        ).status_code == 200

        # 12. Session belonging to a different user (emp_user JWT referencing admin's session)
        claims = pyjwt.decode(
            admin_token,
            cfg.jwt_secret_key.get_secret_value(),
            algorithms=["HS256"],
            issuer=cfg.jwt_issuer,
            audience=cfg.jwt_audience,
        )
        admin_sid = uuid.UUID(claims["sid"])
        cross_user_jwt = create_access_token(
            user_id=emp_user.id, session_id=admin_sid, settings=cfg
        )
        assert (
            await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {cross_user_jwt}"}
            )
        ).status_code == 401

        # 10. Revoked session (via /auth/logout) immediately invalidates JWT
        assert (
            await client.post(
                "/api/v1/auth/logout", headers={"Authorization": f"Bearer {admin_token}"}
            )
        ).status_code == 200
        assert (
            await client.get("/api/v1/users", headers={"Authorization": f"Bearer {admin_token}"})
        ).status_code == 401

    # 11. Expired database session rejected even if JWT is fresh
    expired_sid = uuid7()
    async with factory() as session:
        await SessionRepository(session).create_session(
            session_id=expired_sid,
            user_id=admin_user.id,
            refresh_token_hash=hash_refresh_token(generate_refresh_token()),
            family_id=uuid7(),
            expires_at=datetime.now(UTC) - timedelta(seconds=5),
        )
        await session.commit()

    fresh_jwt_expired_db = create_access_token(
        user_id=admin_user.id, session_id=expired_sid, settings=cfg
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        assert (
            await client.get(
                "/api/v1/users", headers={"Authorization": f"Bearer {fresh_jwt_expired_db}"}
            )
        ).status_code == 401

    # 13. Inactive user rejected
    async with factory() as session:
        db_emp = (await session.execute(select(User).where(User.id == emp_user.id))).scalar_one()
        emp_sid = uuid7()
        await SessionRepository(session).create_session(
            session_id=emp_sid,
            user_id=emp_user.id,
            refresh_token_hash=hash_refresh_token(generate_refresh_token()),
            family_id=uuid7(),
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        db_emp.is_active = False
        await session.commit()

    inactive_jwt = create_access_token(user_id=emp_user.id, session_id=emp_sid, settings=cfg)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        assert (
            await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {inactive_jwt}"}
            )
        ).status_code == 401


async def test_db_roles_departments_forged_claims_and_forced_password_change(
    jwt_actor_env: dict[str, object],
) -> None:
    """Verify DB role/dept loading, forged-claim immunity, and must_change_password gating."""
    app = jwt_actor_env["app"]
    factory: async_sessionmaker[AsyncSession] = jwt_actor_env["factory"]  # type: ignore[assignment]
    admin_user: User = jwt_actor_env["admin_user"]  # type: ignore[assignment]
    emp_user: User = jwt_actor_env["emp_user"]  # type: ignore[assignment]
    mcp_user: User = jwt_actor_env["mcp_user"]  # type: ignore[assignment]
    dept: Department = jwt_actor_env["dept"]  # type: ignore[assignment]
    password: str = jwt_actor_env["password"]  # type: ignore[assignment]
    cfg = get_settings()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # 14-16. Valid authenticated admin loads roles & departments from PostgreSQL
        admin_login = await client.post(
            "/api/v1/auth/login", json={"email": admin_user.email, "password": password}
        )
        admin_tok = admin_login.json()["access_token"]
        users_resp = await client.get(
            "/api/v1/users",
            params={"department_id": str(dept.id)},
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert users_resp.status_code == 200
        assert users_resp.json()["total"] == 3

        # 17. Forged role claims in JWT are ignored; DB role (employee) is enforced -> 403
        emp_sid = uuid7()
        async with factory() as session:
            await SessionRepository(session).create_session(
                session_id=emp_sid,
                user_id=emp_user.id,
                refresh_token_hash=hash_refresh_token(generate_refresh_token()),
                family_id=uuid7(),
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )
            await session.commit()

        now = datetime.now(UTC)
        forged_jwt = pyjwt.encode(
            {
                "sub": str(emp_user.id),
                "sid": str(emp_sid),
                "jti": str(uuid7()),
                "typ": "access",
                "iat": int(now.timestamp()),
                "exp": int((now + timedelta(minutes=15)).timestamp()),
                "iss": cfg.jwt_issuer,
                "aud": cfg.jwt_audience,
                "roles": ["admin"],  # Forged untrusted claim
                "role": "admin",
            },
            cfg.jwt_secret_key.get_secret_value(),
            algorithm="HS256",
        )
        # Employee cannot list /api/v1/users even with forged admin claim
        forged_resp = await client.get(
            "/api/v1/users", headers={"Authorization": f"Bearer {forged_jwt}"}
        )
        assert forged_resp.status_code == 403

        # 18-19. Forced-password-change user: /auth/me allowed, /users blocked (403),
        # /auth/change-password allowed, then /users allowed afterward!
        mcp_login = await client.post(
            "/api/v1/auth/login", json={"email": mcp_user.email, "password": password}
        )
        mcp_tok = mcp_login.json()["access_token"]

        assert (
            await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {mcp_tok}"})
        ).status_code == 200
        assert (
            await client.get("/api/v1/users", headers={"Authorization": f"Bearer {mcp_tok}"})
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/auth/logout-all", headers={"Authorization": f"Bearer {mcp_tok}"}
            )
        ).status_code == 403

        new_pw = "Completed-Forced-Change-2026!"
        cp_resp = await client.post(
            "/api/v1/auth/change-password",
            json={"current_password": password, "new_password": new_pw},
            headers={"Authorization": f"Bearer {mcp_tok}"},
        )
        assert cp_resp.status_code == 200

        # Now normal endpoints succeed with the same active session token
        assert (
            await client.get("/api/v1/users", headers={"Authorization": f"Bearer {mcp_tok}"})
        ).status_code == 200

        # Permitted /auth/logout works
        assert (
            await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {mcp_tok}"})
        ).status_code == 200
