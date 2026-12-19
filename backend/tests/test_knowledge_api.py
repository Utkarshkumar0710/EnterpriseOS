"""Isolated PostgreSQL API integration tests for /api/v1/knowledge/query."""

from __future__ import annotations

import json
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
from app.models import AuditLog
from app.models.identity import Department, Role, User, UserDepartment, UserRole, UserSession
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ROLE_MANAGER
from app.security.jwt import create_access_token
from app.security.passwords import hash_initial_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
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
async def kb_api_env(tmp_path: Path) -> AsyncIterator[dict[str, object]]:
    """Create isolated disposable PostgreSQL DB and FastAPI app for knowledge API tests."""
    base_settings = get_settings()
    base_mig = make_url(base_settings.migration_database_url_value)
    base_rt = make_url(base_settings.database_url_value)
    db_name = f"enterpriseos_test_4_3_kb_{uuid7().hex[-8:]}"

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
    test_settings = Settings(
        knowledge_storage_dir=tmp_path,
        rag_min_similarity_score=0.25,
    )

    async with factory() as seed:
        admin_role = Role(id=uuid7(), name=ROLE_ADMIN, description="Admin")
        mgr_role = Role(id=uuid7(), name=ROLE_MANAGER, description="Manager")
        emp_role = Role(id=uuid7(), name=ROLE_EMPLOYEE, description="Employee")
        dept_it = Department(id=uuid7(), code="IT", name="IT", is_active=True)
        dept_hr = Department(id=uuid7(), code="HR", name="HR", is_active=True)

        admin = User(
            id=uuid7(),
            employee_code="EMP-K01",
            email="kb.admin@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="KB Admin",
            is_active=True,
            must_change_password=False,
        )
        emp = User(
            id=uuid7(),
            employee_code="EMP-K02",
            email="kb.emp@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="KB Employee",
            is_active=True,
            must_change_password=False,
        )
        temp_emp = User(
            id=uuid7(),
            employee_code="EMP-K03",
            email="kb.temp@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="KB Temp",
            is_active=True,
            must_change_password=True,
        )
        seed.add_all([admin_role, mgr_role, emp_role, dept_it, dept_hr, admin, emp, temp_emp])
        await seed.flush()

        seed.add_all(
            [
                UserRole(user_id=admin.id, role_id=admin_role.id, is_primary=True),
                UserRole(user_id=emp.id, role_id=emp_role.id, is_primary=True),
                UserRole(user_id=temp_emp.id, role_id=emp_role.id, is_primary=True),
                UserDepartment(user_id=emp.id, department_id=dept_it.id, is_primary=True),
            ]
        )
        sessions: dict[str, uuid.UUID] = {}
        for key, u in [("admin", admin), ("emp", emp), ("temp", temp_emp)]:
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

    app = create_app(test_settings)

    async def override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            yield {
                "client": client,
                "factory": factory,
                "admin": (admin.id, sessions["admin"]),
                "emp": (emp.id, sessions["emp"]),
                "temp": (temp_emp.id, sessions["temp"]),
                "dept_hr": dept_hr.id,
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
async def test_knowledge_query_validation_citations_fallback_and_security(
    kb_api_env: dict[str, object],
) -> None:
    """Verify /api/v1/knowledge/query validation, citations, fallback, and redaction."""
    client: AsyncClient = kb_api_env["client"]  # type: ignore[assignment]
    factory: async_sessionmaker[AsyncSession] = kb_api_env["factory"]  # type: ignore[assignment]
    admin_hdr = _auth_header(*kb_api_env["admin"])  # type: ignore[misc]
    emp_hdr = _auth_header(*kb_api_env["emp"])  # type: ignore[misc]
    temp_hdr = _auth_header(*kb_api_env["temp"])  # type: ignore[misc]
    emp_id = kb_api_env["emp"][0]  # type: ignore[index]
    dept_hr_id = kb_api_env["dept_hr"]

    # 1. Auth & validation gates
    assert (await client.post("/api/v1/knowledge/query", json={"query": "mfa"})).status_code == 401
    assert (
        await client.post("/api/v1/knowledge/query", headers=temp_hdr, json={"query": "mfa"})
    ).status_code == 403
    assert (
        await client.post("/api/v1/knowledge/query", headers=emp_hdr, json={"query": "hi"})
    ).status_code == 422
    assert (
        await client.post("/api/v1/knowledge/query", headers=emp_hdr, json={"query": "x" * 1001})
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/knowledge/query", headers=emp_hdr, json={"query": "mfa policy", "top_k": 11}
        )
    ).status_code == 422
    # Client cannot supply min_similarity_score to weaken threshold
    assert (
        await client.post(
            "/api/v1/knowledge/query",
            headers=emp_hdr,
            json={"query": "mfa policy", "min_similarity_score": 0.0},
        )
    ).status_code == 422

    # 2. Seed public, HR-department, and restricted documents
    up_pub = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={
            "file": (
                "mfa.txt",
                b"Hardware MFA and 12-character passphrases are mandatory for SSO access.",
                "text/plain",
            )
        },
        data={"title": "SSO & MFA Standard", "access_level": "public"},
    )
    assert up_pub.status_code == 201
    pub_id = up_pub.json()["id"]

    up_hr = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={
            "file": (
                "hr.txt",
                b"HR payroll adjustment cycles occur every April.",
                "text/plain",
            )
        },
        data={
            "title": "HR Payroll Guide",
            "access_level": "department",
            "department_id": str(dept_hr_id),
        },
    )
    assert up_hr.status_code == 201

    restricted_marker = "RESTRICTED_PROJECT_AURORA_43"
    up_res = await client.post(
        "/api/v1/documents",
        headers=admin_hdr,
        files={
            "file": (
                "aurora.txt",
                f"Confidential Aurora briefing: {restricted_marker}.".encode(),
                "text/plain",
            )
        },
        data={
            "title": "Aurora Briefing",
            "access_level": "restricted",
            "permissions_json": json.dumps(
                [{"principal_type": "user", "principal_id": str(emp_id)}]
            ),
        },
    )
    assert up_res.status_code == 201
    res_id = up_res.json()["id"]

    # 3. Grounded RAG query with citation
    rag_ok = await client.post(
        "/api/v1/knowledge/query",
        headers=emp_hdr,
        json={"query": "hardware MFA SSO access", "top_k": 3},
    )
    assert rag_ok.status_code == 200
    body = rag_ok.json()
    assert body["is_fallback"] is False
    assert any(c["document_id"] == pub_id for c in body["citations"])

    # 4. Admin without grant cannot retrieve restricted document; gets fallback
    admin_res = await client.post(
        "/api/v1/knowledge/query",
        headers=admin_hdr,
        json={"query": restricted_marker, "top_k": 5},
    )
    assert admin_res.status_code == 200
    assert all(c["document_id"] != res_id for c in admin_res.json()["citations"])

    # 5. Client department filter cannot widen access to HR doc
    hr_attempt = await client.post(
        "/api/v1/knowledge/query",
        headers=emp_hdr,
        json={
            "query": "HR payroll adjustment cycles",
            "top_k": 5,
            "department_id": str(dept_hr_id),
        },
    )
    assert hr_attempt.status_code == 200
    assert hr_attempt.json()["is_fallback"] is True
    assert hr_attempt.json()["citations"] == []

    # 6. Audit log redaction check
    async with factory() as check_session:
        logs = (await check_session.execute(select(AuditLog))).scalars().all()
        assert len(logs) > 0
        for row in logs:
            assert restricted_marker not in str(row.details)
