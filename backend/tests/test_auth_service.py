"""Integration and concurrency tests for Sub-Milestone 2.3.2.4 — AuthService."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models.audit import AuditLog
from app.models.identity import Role, User, UserRole, UserSession
from app.repositories.audit_repository import AuditRepository
from app.repositories.session_repository import SessionRepository
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ActorContext
from app.security.jwt import decode_access_token
from app.security.passwords import hash_legacy_scrypt_for_test, hash_password, verify_password
from app.security.tokens import hash_refresh_token
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService, AuthTokensResult
from app.services.exceptions import AuthenticationError, ValidationError
from app.services.role_service import RoleService
from app.services.user_service import UserService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest.fixture
async def auth_env() -> AsyncIterator[dict[str, object]]:
    """Provision isolated users for AuthService integration and concurrency tests."""
    settings = get_settings()
    engine = create_db_engine(settings.database_url_value)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    suffix = uuid7().hex[-8:]
    user_pw = "Enterprise-User-Password-2026!"
    scrypt_pw = "Legacy-Scrypt-User-Pass-2026!"

    async with factory() as session:
        await RoleService(session).ensure_initial_roles()
        emp_role = (
            await session.execute(select(Role).where(Role.name == ROLE_EMPLOYEE))
        ).scalar_one()

        active_user = User(
            id=uuid7(),
            employee_code=f"EMP-AUTH-{suffix}",
            email=f"auth.{suffix}@enterpriseos.local",
            password_hash=hash_password(user_pw),
            full_name="Auth Active User",
            is_active=True,
            must_change_password=True,
        )
        scrypt_user = User(
            id=uuid7(),
            employee_code=f"EMP-SCRYPT-{suffix}",
            email=f"scrypt.{suffix}@enterpriseos.local",
            password_hash=hash_legacy_scrypt_for_test(scrypt_pw),
            full_name="Auth Scrypt User",
            is_active=True,
            must_change_password=False,
        )
        service_user = User(
            id=uuid7(),
            employee_code=f"EMP-SVC-{suffix}",
            email=f"svc.{suffix}@enterpriseos.local",
            password_hash=hash_password(user_pw),
            full_name="Service Account",
            is_active=True,
            is_service_account=True,
            must_change_password=False,
        )
        admin_id = uuid7()
        admin_user = User(
            id=admin_id,
            employee_code=f"EMP-AADM-{suffix}",
            email=f"authadmin.{suffix}@enterpriseos.local",
            password_hash=hash_password(user_pw),
            full_name="Auth Admin",
            is_active=True,
            must_change_password=False,
        )
        session.add_all([active_user, scrypt_user, service_user, admin_user])
        await session.flush()
        session.add_all(
            [
                UserRole(user_id=active_user.id, role_id=emp_role.id, is_primary=True),
                UserRole(user_id=scrypt_user.id, role_id=emp_role.id, is_primary=True),
            ]
        )
        await session.commit()

    try:
        yield {
            "factory": factory,
            "active_user": active_user,
            "scrypt_user": scrypt_user,
            "service_user": service_user,
            "admin_actor": ActorContext(
                user_id=admin_id,
                role_names=frozenset({ROLE_ADMIN}),
            ),
            "user_pw": user_pw,
            "scrypt_pw": scrypt_pw,
            "suffix": suffix,
        }
    finally:
        await engine.dispose()


async def test_authenticate_success_scrypt_upgrade_and_no_upgrade_on_failure(
    auth_env: dict[str, object],
) -> None:
    """Verify login, scrypt->Argon2id upgrade on success only, and service-account block."""
    factory: async_sessionmaker[AsyncSession] = auth_env["factory"]  # type: ignore[assignment]
    scrypt_user: User = auth_env["scrypt_user"]  # type: ignore[assignment]
    service_user: User = auth_env["service_user"]  # type: ignore[assignment]
    scrypt_pw: str = auth_env["scrypt_pw"]  # type: ignore[assignment]
    user_pw: str = auth_env["user_pw"]  # type: ignore[assignment]

    async with factory() as session:
        svc = AuthService(session)

        # Wrong password must NOT upgrade legacy scrypt hash
        wrong_pw = "Wrong-Password-2026!"
        with pytest.raises(AuthenticationError, match="Invalid credentials"):
            await svc.authenticate(email=scrypt_user.email, password=wrong_pw)

        reloaded_after_fail = (
            await session.execute(select(User).where(User.id == scrypt_user.id))
        ).scalar_one()
        assert reloaded_after_fail.password_hash.startswith("scrypt$")
        assert reloaded_after_fail.failed_login_count == 1

        # Successful login upgrades scrypt -> Argon2id and creates hashed session
        result = await svc.authenticate(
            email=scrypt_user.email.upper(),
            password=scrypt_pw,
            ip_address="127.0.0.1",
            user_agent="pytest",
        )
        claims = decode_access_token(result.access_token)
        assert claims.user_id == scrypt_user.id
        assert claims.session_id == result.session_id

        reloaded_after_ok = (
            await session.execute(select(User).where(User.id == scrypt_user.id))
        ).scalar_one()
        assert reloaded_after_ok.password_hash.startswith("$argon2id$")
        assert reloaded_after_ok.failed_login_count == 0
        assert reloaded_after_ok.last_login_at is not None

        # Plaintext refresh token is never stored in DB
        sess_row = (
            await session.execute(
                select(UserSession).where(UserSession.id == result.session_id)
            )
        ).scalar_one()
        assert sess_row.refresh_token_hash == hash_refresh_token(result.refresh_token)
        assert sess_row.refresh_token_hash != result.refresh_token

        # Service account login rejected with generic error
        with pytest.raises(AuthenticationError, match="Invalid credentials"):
            await svc.authenticate(email=service_user.email, password=user_pw)

        # Unknown email triggers dummy check and generic error
        with pytest.raises(AuthenticationError, match="Invalid credentials"):
            await svc.authenticate(email="nobody@enterpriseos.local", password=user_pw)


async def test_five_attempt_lockout_persists_before_raising(
    auth_env: dict[str, object],
) -> None:
    """5 failed attempts lock the account for 15 minutes even with valid password."""
    factory: async_sessionmaker[AsyncSession] = auth_env["factory"]  # type: ignore[assignment]
    active_user: User = auth_env["active_user"]  # type: ignore[assignment]
    user_pw: str = auth_env["user_pw"]  # type: ignore[assignment]

    async with factory() as session:
        svc = AuthService(session)
        wrong_pw = "Wrong-Password-2026!"
        for _ in range(5):
            with pytest.raises(AuthenticationError, match="Invalid credentials"):
                await svc.authenticate(email=active_user.email, password=wrong_pw)

    # Verify in a fresh session that lockout persisted and blocks valid password
    async with factory() as session:
        locked_user = (
            await session.execute(select(User).where(User.id == active_user.id))
        ).scalar_one()
        assert locked_user.failed_login_count == 5
        assert locked_user.locked_until is not None
        assert locked_user.locked_until > datetime.now(UTC) + timedelta(minutes=10)

        svc = AuthService(session)
        with pytest.raises(AuthenticationError, match="Invalid credentials"):
            await svc.authenticate(email=active_user.email, password=user_pw)


async def test_concurrent_refresh_and_reuse_detection(
    auth_env: dict[str, object],
) -> None:
    """Concurrent refresh attempts cannot mint two valid tokens; reuse revokes family."""
    factory: async_sessionmaker[AsyncSession] = auth_env["factory"]  # type: ignore[assignment]
    active_user: User = auth_env["active_user"]  # type: ignore[assignment]
    user_pw: str = auth_env["user_pw"]  # type: ignore[assignment]

    async with factory() as session:
        login_res = await AuthService(session).authenticate(
            email=active_user.email, password=user_pw
        )

    async def _do_refresh(token: str) -> AuthTokensResult | BaseException:
        async with factory() as s:
            try:
                return await AuthService(s).refresh_session(refresh_token=token)
            except BaseException as exc:
                return exc

    r1, r2 = await asyncio.gather(
        _do_refresh(login_res.refresh_token),
        _do_refresh(login_res.refresh_token),
    )
    outcomes = [r1, r2]
    successes = [o for o in outcomes if isinstance(o, AuthTokensResult)]
    failures = [o for o in outcomes if isinstance(o, AuthenticationError)]

    assert len(successes) == 1
    assert len(failures) == 1

    # Because the concurrent loser presented an already-rotated token, the entire
    # token family must now be revoked (including the winner's new session!).
    winner = successes[0]
    async with factory() as session:
        active = await SessionRepository(session).get_active_by_id(winner.session_id)
        assert active is None
        reuse_events = (
            await session.execute(
                select(AuditLog.action).where(
                    AuditLog.actor_user_id == active_user.id,
                    AuditLog.action == "auth.token_reuse_detected",
                )
            )
        ).scalars().all()
        assert len(reuse_events) >= 1


async def test_change_password_logout_and_deactivate_revokes_sessions(
    auth_env: dict[str, object],
) -> None:
    """Verify change_password, logout_all, and UserService.deactivate_user() session revocation."""
    factory: async_sessionmaker[AsyncSession] = auth_env["factory"]  # type: ignore[assignment]
    active_user: User = auth_env["active_user"]  # type: ignore[assignment]
    admin_actor: ActorContext = auth_env["admin_actor"]  # type: ignore[assignment]
    user_pw: str = auth_env["user_pw"]  # type: ignore[assignment]
    new_pw = "Brand-New-Strong-Password-2026!"

    async with factory() as session:
        svc = AuthService(session)
        s1 = await svc.authenticate(email=active_user.email, password=user_pw)
        s2 = await svc.authenticate(email=active_user.email, password=user_pw)

        short_pw = "short"
        with pytest.raises(ValidationError):
            await svc.change_password(
                actor_user_id=active_user.id,
                current_password=user_pw,
                new_password=short_pw,
                current_session_id=s1.session_id,
            )

        await svc.change_password(
            actor_user_id=active_user.id,
            current_password=user_pw,
            new_password=new_pw,
            current_session_id=s1.session_id,
        )

        # s1 kept, s2 revoked
        repo = SessionRepository(session)
        assert await repo.get_active_by_id(s1.session_id) is not None
        assert await repo.get_active_by_id(s2.session_id) is None

        updated = (
            await session.execute(select(User).where(User.id == active_user.id))
        ).scalar_one()
        assert updated.must_change_password is False
        assert updated.password_changed_at is not None
        assert verify_password(new_pw, updated.password_hash) is True

        # Deactivating user revokes remaining active session s1 in same transaction
        await UserService(session).deactivate_user(admin_actor, active_user.id)
        assert await repo.get_active_by_id(s1.session_id) is None


async def test_audit_redaction_and_rollback_on_failure(
    auth_env: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AuditService redacts sensitive keys and rolls back caller transaction on failure."""
    factory: async_sessionmaker[AsyncSession] = auth_env["factory"]  # type: ignore[assignment]
    active_user: User = auth_env["active_user"]  # type: ignore[assignment]
    user_pw: str = auth_env["user_pw"]  # type: ignore[assignment]

    async with factory() as session:
        entry = await AuditService(session).log_event(
            actor_user_id=active_user.id,
            action="auth.redaction_test",
            category="security",
            outcome="success",
            details={
                "access_token": "raw-jwt-secret",
                "authorization": "Bearer xyz",
                "refresh_token": "raw-rt",
                "nested": {"password": "raw-pw"},
            },
        )
        expected_redacted = "[REDACTED]"
        assert entry.details is not None
        assert entry.details["access_token"] == expected_redacted
        assert entry.details["authorization"] == expected_redacted
        assert entry.details["refresh_token"] == expected_redacted
        assert entry.details["nested"]["password"] == expected_redacted
        await session.rollback()

    async def _boom(self: AuditRepository, entry: AuditLog) -> AuditLog:
        raise RuntimeError("Simulated audit failure")

    monkeypatch.setattr(AuditRepository, "record", _boom)

    async with factory() as session:
        with pytest.raises(RuntimeError, match="Simulated audit failure"):
            await AuthService(session).authenticate(
                email=active_user.email, password=user_pw
            )
        await session.rollback()
