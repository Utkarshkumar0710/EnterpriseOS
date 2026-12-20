"""Phase 10.3 regression tests for Admin modules, department CRUD, audit, and OPA timeout."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.main import create_app
from app.models.audit import AuditLog
from app.models.identity import Role, User, UserDepartment, UserRole, UserSession
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ROLE_MANAGER
from app.security.jwt import create_access_token
from app.security.passwords import hash_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def _run_alembic(mig_url: str, *args: str) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    python_exe = backend_dir / ".venv" / "Scripts" / "python.exe"
    env = os.environ.copy()
    env["MIGRATION_DATABASE_URL"] = mig_url
    proc = subprocess.run(  # noqa: S603
        [str(python_exe), "-m", "alembic", *args],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Alembic failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}")


@pytest.fixture
async def admin_db_session() -> AsyncIterator[AsyncSession]:
    """Create an isolated disposable PostgreSQL database migrated to head."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_10_3_{uuid.uuid4().hex[:8]}"

    admin_engine = create_db_engine(
        base_mig.set(database="postgres").render_as_string(hide_password=False)
    )
    async with admin_engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    await admin_engine.dispose()

    mig_url = base_mig.set(database=db_name).render_as_string(hide_password=False)
    rt_url = base_rt.set(database=db_name).render_as_string(hide_password=False)
    _run_alembic(mig_url, "upgrade", "head")

    engine = create_db_engine(rt_url)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
        await engine.dispose()
        drop_engine = create_db_engine(
            base_mig.set(database="postgres").render_as_string(hide_password=False)
        )
        async with drop_engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db AND pid <> pg_backend_pid()"
                ),
                {"db": db_name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        await drop_engine.dispose()


async def _seed_user_token(
    session: AsyncSession, *, role_name: str, email: str, emp_code: str
) -> tuple[User, str]:
    role = Role(id=uuid7(), name=role_name, description=role_name)
    session.add(role)
    user = User(
        id=uuid7(),
        employee_code=emp_code,
        email=email,
        password_hash=hash_password("Str0ng!Pass123"),
        full_name=f"Test {role_name}",
        is_active=True,
        must_change_password=False,
    )
    session.add(user)
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id, is_primary=True))
    sess_id = uuid7()
    session.add(
        UserSession(
            id=sess_id,
            user_id=user.id,
            refresh_token_hash=hash_refresh_token(generate_refresh_token()),
            family_id=uuid7(),
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
    )
    await session.commit()
    token = create_access_token(
        user_id=user.id,
        session_id=sess_id,
        settings=get_settings(),
    )
    return user, token


def test_opa_timeout_ms_configurable_bounds() -> None:
    """OPA timeout accepts 2500-3000ms for Windows Docker and rejects invalid bounds."""
    s_win = Settings(opa_timeout_ms=2500)
    assert s_win.opa_timeout_ms == 2500
    s_max = Settings(opa_timeout_ms=3000)
    assert s_max.opa_timeout_ms == 3000
    with pytest.raises(PydanticValidationError):
        Settings(opa_timeout_ms=50)
    with pytest.raises(PydanticValidationError):
        Settings(opa_timeout_ms=20000)


@pytest.mark.asyncio
async def test_phase_10_3_admin_endpoints_rbac_and_features(admin_db_session: AsyncSession) -> None:
    """Verify Admin-only RBAC, dept CRUD + conflict guard, audit redaction, and safe settings."""
    admin_user, admin_tok = await _seed_user_token(
        admin_db_session, role_name=ROLE_ADMIN, email="adm@test.local", emp_code="EMP-9001"
    )
    _, mgr_tok = await _seed_user_token(
        admin_db_session, role_name=ROLE_MANAGER, email="mgr@test.local", emp_code="EMP-9002"
    )
    emp_user, emp_tok = await _seed_user_token(
        admin_db_session, role_name=ROLE_EMPLOYEE, email="emp@test.local", emp_code="EMP-9003"
    )

    # Seed sensitive audit log entry to test redaction
    admin_db_session.add(
        AuditLog(
            actor_type="user",
            actor_user_id=admin_user.id,
            action="test.sensitive_redaction",
            category="security",
            outcome="success",
            details={
                "safe_key": "ok",
                "password": "plain-password-leak",
                "nested": {"access_token": "secret-jwt", "note": "keep"},
            },
        )
    )
    await admin_db_session.commit()

    app = create_app()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        yield admin_db_session

    app.dependency_overrides[get_db_session] = _override_db
    adm_h = {"Authorization": f"Bearer {admin_tok}"}
    mgr_h = {"Authorization": f"Bearer {mgr_tok}"}
    emp_h = {"Authorization": f"Bearer {emp_tok}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Unauthenticated 401 & Non-Admin 403
        for path in (
            "/api/v1/admin/agents",
            "/api/v1/admin/workflows",
            "/api/v1/admin/audit-logs",
            "/api/v1/admin/settings",
        ):
            assert (await client.get(path)).status_code == 401
            assert (await client.get(path, headers=emp_h)).status_code == 403
            assert (await client.get(path, headers=mgr_h)).status_code == 403

        # 2. Departments CRUD + employee assignment delete guard
        r_dep = await client.post(
            "/api/v1/departments",
            headers=adm_h,
            json={"name": "Security Engineering", "code": "SEC"},
        )
        assert r_dep.status_code == 201
        dep_id = r_dep.json()["id"]
        assert (
            await client.post(
                "/api/v1/departments",
                headers=emp_h,
                json={"name": "Blocked", "code": "BLK"},
            )
        ).status_code == 403

        # Assign employee to dept and verify delete returns 409
        admin_db_session.add(
            UserDepartment(
                id=uuid7(),
                user_id=emp_user.id,
                department_id=uuid.UUID(dep_id),
                is_primary=True,
            )
        )
        await admin_db_session.commit()
        assert (
            await client.delete(f"/api/v1/departments/{dep_id}", headers=adm_h)
        ).status_code == 409

        # Create empty dept and delete cleanly
        r_empty = await client.post(
            "/api/v1/departments",
            headers=adm_h,
            json={"name": "Temp Dept", "code": "TMP"},
        )
        assert r_empty.status_code == 201
        empty_id = r_empty.json()["id"]
        assert (
            await client.delete(f"/api/v1/departments/{empty_id}", headers=adm_h)
        ).status_code == 204

        # 3. Agents & Workflows
        r_agents = await client.get("/api/v1/admin/agents", headers=adm_h)
        assert r_agents.status_code == 200
        assert len(r_agents.json()["agents"]) == 3
        r_wfs = await client.get("/api/v1/admin/workflows", headers=adm_h)
        assert r_wfs.status_code == 200

        # 4. Audit logs & sensitive redaction + immutability
        r_aud = await client.get(
            "/api/v1/admin/audit-logs?action=sensitive_redaction", headers=adm_h
        )
        assert r_aud.status_code == 200
        item = r_aud.json()["items"][0]
        assert item["details"]["safe_key"] == "ok"
        assert item["details"]["password"] == "[REDACTED]"  # noqa: S105
        assert item["details"]["nested"]["access_token"] == "[REDACTED]"  # noqa: S105
        assert item["details"]["nested"]["note"] == "keep"
        assert (
            await client.post("/api/v1/admin/audit-logs", headers=adm_h, json={})
        ).status_code == 405

        # 5. Settings (no secrets, worker locked, allowlist enforced)
        r_set = await client.get("/api/v1/admin/settings", headers=adm_h)
        assert r_set.status_code == 200
        assert r_set.json()["provisioning_worker_enabled"] is False
        assert r_set.json()["opa_fail_closed"] is True
        assert (
            await client.put(
                "/api/v1/admin/settings/provisioning_worker_enabled",
                headers=adm_h,
                json={"value": {"enabled": True}},
            )
        ).status_code == 422
        assert (
            await client.put(
                "/api/v1/admin/settings/organization.display_name",
                headers=adm_h,
                json={"value": {"label": "EnterpriseOS QA"}},
            )
        ).status_code == 200
