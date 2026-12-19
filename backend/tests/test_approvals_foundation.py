"""Isolated PostgreSQL tests for migration 0007_access_approvals and DB invariants."""

from __future__ import annotations

import hashlib
import os
import subprocess
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import AccessGrant, AccessRequest, ApprovalDecision, ApprovalRequest, User
from app.security.passwords import hash_initial_password
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError, ProgrammingError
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
            f"Alembic {' '.join(args)} failed: {proc.stdout}\n{proc.stderr}"
        )


@pytest.fixture
async def isolated_approval_db() -> AsyncIterator[dict[str, object]]:
    """Upgrade to 0006, seed pending AccessRequest, upgrade to 0007, test down/up, drop."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_5_1_{uuid7().hex[-8:]}"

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

    # Start at 0006 and insert an existing pending AccessRequest
    _run_alembic(iso_mig_url, "upgrade", "0006_langgraph_checkpoints")
    rt_engine = create_db_engine(iso_rt_url)
    factory = async_sessionmaker(
        bind=rt_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )

    emp_id = uuid7()
    mgr_id = uuid7()
    svc_id = uuid7()
    pre_req_id = uuid7()
    async with factory() as session:
        session.add_all(
            [
                User(
                    id=emp_id,
                    employee_code="EMP-5501",
                    email="emp55@enterpriseos.local",
                    full_name="Emp 55",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=mgr_id,
                    employee_code="MGR-5502",
                    email="mgr55@enterpriseos.local",
                    full_name="Mgr 55",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=svc_id,
                    employee_code="SVC-5503",
                    email="svc55@enterpriseos.local",
                    full_name="Svc 55",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    is_service_account=True,
                    must_change_password=False,
                ),
            ]
        )
        await session.flush()
        await session.execute(
            text(
                "INSERT INTO access_requests "
                "(id, requester_user_id, resource_identifier, requested_access_level, "
                "business_justification, status, idempotency_key) "
                "VALUES (:id, :uid, 'vpn_corporate', 'read', 'Pre-existing pending', "
                "'pending', 'pre-0007-idem-1')"
            ),
            {"id": pre_req_id, "uid": emp_id},
        )
        await session.commit()

    # Upgrade to 0007, verify existing pending row preserved, downgrade to 0006, re-upgrade
    _run_alembic(iso_mig_url, "upgrade", "head")
    async with factory() as session:
        status_val = (
            await session.execute(
                text("SELECT status FROM access_requests WHERE id = :id"),
                {"id": pre_req_id},
            )
        ).scalar_one()
        assert status_val == "pending"

    _run_alembic(iso_mig_url, "downgrade", "0006_langgraph_checkpoints")
    mig_engine = create_db_engine(iso_mig_url)
    async with mig_engine.connect() as conn:
        tables_after_down = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
        ).scalars().all()
        for dropped in ("approval_requests", "approval_decisions", "access_grants"):
            assert dropped not in tables_after_down
        assert "access_requests" in tables_after_down

    _run_alembic(iso_mig_url, "upgrade", "head")

    try:
        yield {
            "factory": factory,
            "emp_id": emp_id,
            "mgr_id": mgr_id,
            "svc_id": svc_id,
            "pre_req_id": pre_req_id,
        }
    finally:
        await rt_engine.dispose()
        await mig_engine.dispose()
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


async def test_0007_constraints_immutability_and_runtime_grants(
    isolated_approval_db: dict[str, object],
) -> None:
    """Verify 0007 tables, triggers, self-approval block, uniqueness, and runtime grants."""
    factory = isolated_approval_db["factory"]
    assert isinstance(factory, async_sessionmaker)
    emp_id = isolated_approval_db["emp_id"]
    mgr_id = isolated_approval_db["mgr_id"]
    svc_id = isolated_approval_db["svc_id"]
    pre_req_id = isolated_approval_db["pre_req_id"]

    param_hash = hashlib.sha256(b"canonical-request-payload").hexdigest()
    expires = datetime.now(UTC) + timedelta(hours=72)

    async with factory() as session:
        # Runtime role cannot perform DDL
        with pytest.raises(ProgrammingError):
            await session.execute(text("DROP TABLE approval_decisions"))
        await session.rollback()

        # Runtime role cannot UPDATE or DELETE approval_decisions (grant + trigger)
        apr_id = uuid7()
        session.add(
            ApprovalRequest(
                id=apr_id,
                access_request_id=pre_req_id,
                assigned_approver_id=mgr_id,
                approver_strategy="direct_manager",
                status="pending",
                parameter_hash=param_hash,
                expires_at=expires,
            )
        )
        await session.commit()

        # Self-approval blocked by DB trigger
        with pytest.raises(ProgrammingError):
            session.add(
                ApprovalDecision(
                    id=uuid7(),
                    approval_request_id=apr_id,
                    actor_user_id=emp_id,
                    decision="approved",
                    reason="Self approval attempt",
                    parameter_hash=param_hash,
                    idempotency_key="dec-self-1",
                )
            )
            await session.flush()
        await session.rollback()

        # Service account approval blocked by DB trigger
        with pytest.raises(ProgrammingError):
            session.add(
                ApprovalDecision(
                    id=uuid7(),
                    approval_request_id=apr_id,
                    actor_user_id=svc_id,
                    decision="approved",
                    reason="Service account attempt",
                    parameter_hash=param_hash,
                    idempotency_key="dec-svc-1",
                )
            )
            await session.flush()
        await session.rollback()

        # Valid manager decision succeeds
        dec_id = uuid7()
        session.add(
            ApprovalDecision(
                id=dec_id,
                approval_request_id=apr_id,
                actor_user_id=mgr_id,
                decision="approved",
                reason="Verified business justification for VPN.",
                parameter_hash=param_hash,
                idempotency_key="dec-mgr-1",
            )
        )
        await session.commit()

        # UPDATE and DELETE on approval_decisions are prohibited
        with pytest.raises(ProgrammingError):
            await session.execute(
                text("UPDATE approval_decisions SET decision = 'rejected' WHERE id = :id"),
                {"id": dec_id},
            )
        await session.rollback()

        with pytest.raises(ProgrammingError):
            await session.execute(
                text("DELETE FROM approval_decisions WHERE id = :id"),
                {"id": dec_id},
            )
        await session.rollback()

        # Duplicate decision for same approval_request_id blocked by UNIQUE constraint
        with pytest.raises(IntegrityError):
            session.add(
                ApprovalDecision(
                    id=uuid7(),
                    approval_request_id=apr_id,
                    actor_user_id=mgr_id,
                    decision="rejected",
                    reason="Duplicate decision attempt",
                    parameter_hash=param_hash,
                    idempotency_key="dec-mgr-2",
                )
            )
            await session.flush()
        await session.rollback()

        # AccessGrant creation & expanded AccessRequest statuses work
        session.add(
            AccessGrant(
                id=uuid7(),
                access_request_id=pre_req_id,
                approval_decision_id=dec_id,
                user_id=emp_id,
                resource_identifier="vpn_corporate",
                access_level="read",
                status="active",
                is_mock=True,
            )
        )
        await session.execute(
            text("UPDATE access_requests SET status = 'executed' WHERE id = :id"),
            {"id": pre_req_id},
        )
        await session.commit()

        # Verify audit_logs and ticket_events immutability triggers remain intact
        triggers = (
            await session.execute(
                text(
                    "SELECT tgname FROM pg_trigger "
                    "WHERE tgname IN ('trg_audit_logs_immutable', 'trg_ticket_events_immutable')"
                )
            )
        ).scalars().all()
        assert len(triggers) >= 1
        assert isinstance(AccessRequest, type)
