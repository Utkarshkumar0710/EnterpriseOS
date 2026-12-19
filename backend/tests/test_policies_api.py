"""Isolated PostgreSQL API integration tests for /api/v1/policies."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.main import create_app
from app.models.identity import Role, User, UserRole, UserSession
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ROLE_MANAGER
from app.security.jwt import create_access_token
from app.security.passwords import hash_initial_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from httpx import ASGITransport, AsyncClient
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
        raise RuntimeError(
            f"Alembic {' '.join(args)} failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}"
        )


def _auth_header(user_id: uuid.UUID, session_id: uuid.UUID) -> dict[str, str]:
    token = create_access_token(
        user_id=user_id, session_id=session_id, settings=get_settings()
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def policies_api_env() -> AsyncIterator[dict[str, object]]:
    """Create isolated disposable PostgreSQL DB and FastAPI app for policies API tests."""
    base_settings = get_settings()
    base_mig = make_url(base_settings.migration_database_url_value)
    base_rt = make_url(base_settings.database_url_value)
    db_name = f"enterpriseos_test_4_3_pol_{uuid7().hex[-8:]}"

    maint_engine = create_db_engine(
        base_mig.set(database="postgres").render_as_string(hide_password=False)
    )
    async with maint_engine.connect() as conn:
        conn_ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn_ac.execute(text(f"CREATE DATABASE {db_name} OWNER enterpriseos_app"))
        await conn_ac.execute(
            text(f"GRANT CONNECT ON DATABASE {db_name} TO enterpriseos_runtime")
        )

    iso_mig_url = base_mig.set(database=db_name).render_as_string(hide_password=False)
    iso_rt_url = base_rt.set(database=db_name).render_as_string(hide_password=False)
    _run_alembic(iso_mig_url, "upgrade", "head")

    rt_engine = create_db_engine(iso_rt_url)
    factory = async_sessionmaker(
        bind=rt_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )

    async with factory() as seed:
        admin_role = Role(id=uuid7(), name=ROLE_ADMIN, description="Admin")
        mgr_role = Role(id=uuid7(), name=ROLE_MANAGER, description="Manager")
        emp_role = Role(id=uuid7(), name=ROLE_EMPLOYEE, description="Employee")

        admin = User(
            id=uuid7(),
            employee_code="EMP-PA01",
            email="polapi.admin@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Pol Admin",
            is_active=True,
            must_change_password=False,
        )
        emp = User(
            id=uuid7(),
            employee_code="EMP-PA02",
            email="polapi.emp@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Pol Employee",
            is_active=True,
            must_change_password=False,
        )
        mgr = User(
            id=uuid7(),
            employee_code="EMP-PA03",
            email="polapi.mgr@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Pol Manager",
            is_active=True,
            must_change_password=False,
        )
        temp_emp = User(
            id=uuid7(),
            employee_code="EMP-PA04",
            email="polapi.temp@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Pol Temp",
            is_active=True,
            must_change_password=True,
        )
        seed.add_all([admin_role, mgr_role, emp_role, admin, emp, mgr, temp_emp])
        await seed.flush()
        seed.add_all(
            [
                UserRole(user_id=admin.id, role_id=admin_role.id, is_primary=True),
                UserRole(user_id=emp.id, role_id=emp_role.id, is_primary=True),
                UserRole(user_id=mgr.id, role_id=mgr_role.id, is_primary=True),
                UserRole(user_id=temp_emp.id, role_id=emp_role.id, is_primary=True),
            ]
        )
        sessions: dict[str, uuid.UUID] = {}
        for key, u in [("admin", admin), ("emp", emp), ("mgr", mgr), ("temp", temp_emp)]:
            sid = uuid7()
            sessions[key] = sid
            seed.add(
                UserSession(
                    id=sid,
                    user_id=u.id,
                    family_id=uuid7(),
                    refresh_token_hash=hash_refresh_token(generate_refresh_token()),
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
        await seed.commit()

    app = create_app()

    async def override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = override_db

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            yield {
                "client": client,
                "admin": (admin.id, sessions["admin"]),
                "emp": (emp.id, sessions["emp"]),
                "mgr": (mgr.id, sessions["mgr"]),
                "temp": (temp_emp.id, sessions["temp"]),
            }
    finally:
        await rt_engine.dispose()
        async with maint_engine.connect() as conn:
            conn_ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn_ac.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": db_name},
            )
            await conn_ac.execute(text(f"DROP DATABASE IF EXISTS {db_name}"))
        await maint_engine.dispose()


@pytest.mark.asyncio
async def test_policies_api_auth_crud_versioning_and_pagination(
    policies_api_env: dict[str, object],
) -> None:
    """Verify /api/v1/policies RBAC, creation, versioning, filtering, and pagination."""
    client: AsyncClient = policies_api_env["client"]  # type: ignore[assignment]
    admin_hdr = _auth_header(*policies_api_env["admin"])  # type: ignore[misc]
    emp_hdr = _auth_header(*policies_api_env["emp"])  # type: ignore[misc]
    mgr_hdr = _auth_header(*policies_api_env["mgr"])  # type: ignore[misc]
    temp_hdr = _auth_header(*policies_api_env["temp"])  # type: ignore[misc]

    # Auth & forced-password-change gates
    assert (await client.get("/api/v1/policies")).status_code == 401
    assert (await client.get("/api/v1/policies", headers=temp_hdr)).status_code == 403

    # Employee & Manager cannot create policies
    for hdr in (emp_hdr, mgr_hdr):
        assert (
            await client.post(
                "/api/v1/policies",
                headers=hdr,
                json={
                    "code": "SEC-01",
                    "title": "Blocked",
                    "category": "security",
                    "body": "No",
                },
            )
        ).status_code == 403

    # Admin creates two policies
    p1 = await client.post(
        "/api/v1/policies",
        headers=admin_hdr,
        json={
            "code": "SEC-01",
            "title": "Password Standard",
            "category": "security",
            "body": "Use 12+ character passwords.",
        },
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    # Duplicate code returns 409
    assert (
        await client.post(
            "/api/v1/policies",
            headers=admin_hdr,
            json={
                "code": "SEC-01",
                "title": "Dup",
                "category": "security",
                "body": "Dup",
            },
        )
    ).status_code == 409

    p2 = await client.post(
        "/api/v1/policies",
        headers=admin_hdr,
        json={
            "code": "IT-01",
            "title": "Device Encryption",
            "category": "it",
            "body": "Full-disk encryption is mandatory.",
        },
    )
    assert p2.status_code == 201

    # Employee cannot PATCH policy; Admin updates body and increments version
    assert (
        await client.patch(
            f"/api/v1/policies/{p1_id}",
            headers=emp_hdr,
            json={"body": "Hacked"},
        )
    ).status_code == 403

    patched = await client.patch(
        f"/api/v1/policies/{p1_id}",
        headers=admin_hdr,
        json={"body": "Use 12+ character passwords with hardware MFA."},
    )
    assert patched.status_code == 200
    assert patched.json()["version"] == 2

    # Authenticated listing with pagination & category filter
    page1 = await client.get("/api/v1/policies?limit=1&offset=0", headers=emp_hdr)
    assert page1.status_code == 200
    assert page1.json()["total"] == 2
    assert len(page1.json()["items"]) == 1

    filtered = await client.get("/api/v1/policies?category=it", headers=mgr_hdr)
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["code"] == "IT-01"
