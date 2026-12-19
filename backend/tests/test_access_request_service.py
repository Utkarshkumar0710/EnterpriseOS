"""Isolated PostgreSQL tests for AccessRequestService (Phase 5.2)."""

from __future__ import annotations

import os
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import AccessRequest, AuditLog, User
from app.schemas.access_request import AccessRequestCreateInput
from app.security.context import ActorContext
from app.security.passwords import hash_initial_password
from app.services.access_request_service import AccessRequestService
from app.services.exceptions import AuthorizationError, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def _run_alembic_upgrade(mig_url: str) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    python_exe = backend_dir / ".venv" / "Scripts" / "python.exe"
    env = os.environ.copy()
    env["MIGRATION_DATABASE_URL"] = mig_url
    proc = subprocess.run(  # noqa: S603
        [str(python_exe), "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Alembic upgrade failed: {proc.stdout}\n{proc.stderr}")


@pytest.fixture
async def isolated_access_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create an isolated PostgreSQL DB at head and drop it after tests."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_2_ar_{uuid7().hex[-8:]}"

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
    _run_alembic_upgrade(iso_mig_url)

    rt_engine = create_db_engine(iso_rt_url)
    factory = async_sessionmaker(
        bind=rt_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    try:
        yield factory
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


async def test_access_request_service_catalog_idempotency_and_audit(
    isolated_access_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify catalog validation, pending-only creation, idempotency, and audit."""
    user_id = uuid7()
    mgr_id = uuid7()
    async with isolated_access_db() as session:
        session.add(
            User(
                id=mgr_id,
                employee_code="MGR-5200",
                email="ar.manager@enterpriseos.local",
                full_name="Access Request Manager",
                password_hash=hash_initial_password(),
                is_active=True,
                must_change_password=False,
            )
        )
        await session.flush()
        session.add(
            User(
                id=user_id,
                employee_code="EMP-5201",
                email="ar.employee@enterpriseos.local",
                full_name="Access Request Tester",
                password_hash=hash_initial_password(),
                is_active=True,
                must_change_password=False,
                manager_id=mgr_id,
            )
        )
        await session.commit()

    actor = ActorContext(
        user_id=user_id,
        role_names=frozenset({"employee"}),
        department_ids=frozenset(),
    )

    async with isolated_access_db() as session:
        svc = AccessRequestService(session)
        catalog = await svc.list_resources(actor)
        assert catalog.total >= 3
        assert any(item.resource_id == "vpn_corporate" for item in catalog.items)

        with pytest.raises(ValidationError):
            await svc.create_pending_request(
                actor,
                AccessRequestCreateInput(
                    resource_id="unknown_system",
                    requested_access_level="admin",
                    justification="Need access to unknown system.",
                ),
            )

        with pytest.raises(ValidationError):
            await svc.create_pending_request(
                actor,
                AccessRequestCreateInput(
                    resource_id="vpn_corporate",
                    requested_access_level="super_admin",
                    justification="Invalid level for VPN.",
                ),
            )

        payload = AccessRequestCreateInput(
            resource_id="github_enterprise",
            requested_access_level="read",
            justification="Need repository read access for onboarding.",
            idempotency_key="ar-idem-key-0001",
        )
        first = await svc.create_pending_request(actor, payload)
        second = await svc.create_pending_request(actor, payload)
        assert first.id == second.id
        assert first.status == "pending"
        assert first.requester_user_id == user_id

        req_count = (
            await session.execute(select(func.count(AccessRequest.id)))
        ).scalar_one()
        assert req_count == 1

        audit_count = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.action == "access_request.created",
                    AuditLog.outcome == "success",
                    AuditLog.category == "permission",
                )
            )
        ).scalar_one()
        assert audit_count == 1


async def test_access_request_service_rejects_service_account_and_password_change(
    isolated_access_db: async_sessionmaker[AsyncSession],
) -> None:
    """Service accounts and must_change_password actors cannot create access requests."""
    svc_actor = ActorContext(
        user_id=uuid7(),
        role_names=frozenset({"admin"}),
        department_ids=frozenset(),
        is_service_account=True,
    )
    pwd_actor = ActorContext(
        user_id=uuid7(),
        role_names=frozenset({"employee"}),
        department_ids=frozenset(),
        must_change_password=True,
    )
    async with isolated_access_db() as session:
        svc = AccessRequestService(session)
        with pytest.raises(AuthorizationError):
            await svc.list_resources(svc_actor)
        with pytest.raises(AuthorizationError):
            await svc.create_pending_request(
                pwd_actor,
                AccessRequestCreateInput(
                    resource_id="vpn_corporate",
                    requested_access_level="read",
                    justification="Need VPN access immediately.",
                ),
            )
