"""Isolated disposable PostgreSQL tests for Phase 7.1.2.1 outbox foundation."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalDecision,
    ApprovalRequest,
    User,
)
from app.repositories.approval_repository import ApprovalRepository
from app.security.passwords import hash_initial_password
from app.services.access_request_service import compute_access_parameter_hash
from sqlalchemy import select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def _validate_eval_db(name: str) -> None:
    assert name.startswith("enterpriseos_eval_")
    assert name not in ("enterpriseos", "enterpriseos_demo")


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
        raise RuntimeError(f"Alembic {' '.join(args)} failed: {proc.stdout}\n{proc.stderr}")


@pytest.fixture
async def outbox_db() -> AsyncIterator[
    tuple[async_sessionmaker[AsyncSession], str, str]
]:
    """Create an isolated enterpriseos_eval_* DB migrated to head and drop on teardown."""
    settings = get_settings()
    base_mig_url = settings.migration_database_url.get_secret_value()
    base_run_url = settings.database_url.get_secret_value()
    admin_url = make_url(base_mig_url).set(database="postgres")

    db_name = f"enterpriseos_eval_{uuid.uuid4().hex[:12]}"
    _validate_eval_db(db_name)

    mig_url = make_url(base_mig_url).set(database=db_name).render_as_string(hide_password=False)
    run_url = make_url(base_run_url).set(database=db_name).render_as_string(hide_password=False)

    admin_engine = create_db_engine(
        admin_url.render_as_string(hide_password=False),
        echo=False,
    )
    async with admin_engine.connect() as conn:
        conn_ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn_ac.execute(text(f'CREATE DATABASE "{db_name}" OWNER enterpriseos_app'))
        await conn_ac.execute(
            text(f'GRANT CONNECT ON DATABASE "{db_name}" TO enterpriseos_runtime')
        )
    await admin_engine.dispose()

    _run_alembic(mig_url, "upgrade", "head")
    runtime_engine = create_db_engine(run_url, echo=False)
    session_factory = async_sessionmaker(
        runtime_engine, class_=AsyncSession, expire_on_commit=False
    )

    try:
        yield session_factory, mig_url, db_name
    finally:
        await runtime_engine.dispose()
        drop_engine = create_db_engine(
            admin_url.render_as_string(hide_password=False),
            echo=False,
        )
        async with drop_engine.connect() as conn:
            conn_ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn_ac.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": db_name},
            )
            await conn_ac.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        await drop_engine.dispose()


async def _seed_approval_pair(
    session: AsyncSession,
    *,
    suffix: str,
) -> tuple[User, User, AccessRequest, ApprovalRequest, str]:
    pw_hash = hash_initial_password()
    requester = User(
        id=uuid7(),
        email=f"emp.{suffix}@enterpriseos.local",
        full_name="Outbox Employee",
        employee_code=f"EMP-{suffix[:8]}",
        password_hash=pw_hash,
        is_active=True,
        is_service_account=False,
        must_change_password=False,
    )
    approver = User(
        id=uuid7(),
        email=f"mgr.{suffix}@enterpriseos.local",
        full_name="Outbox Manager",
        employee_code=f"MGR-{suffix[:8]}",
        password_hash=pw_hash,
        is_active=True,
        is_service_account=False,
        must_change_password=False,
    )
    session.add_all([requester, approver])
    await session.flush()

    param_hash = compute_access_parameter_hash(
        requester_user_id=requester.id,
        resource_identifier="git_repo_push",
        requested_access_level="write",
    )
    now = datetime.now(UTC)
    access_req = AccessRequest(
        id=uuid7(),
        requester_user_id=requester.id,
        resource_identifier="git_repo_push",
        requested_access_level="write",
        business_justification="Need repo write access for release.",
        status="pending",
        parameter_hash=param_hash,
        idempotency_key=f"req-{suffix}",
        expires_at=now + timedelta(hours=72),
    )
    approval_req = ApprovalRequest(
        id=uuid7(),
        access_request_id=access_req.id,
        assigned_approver_id=approver.id,
        approver_strategy="direct_manager",
        status="pending",
        parameter_hash=param_hash,
        expires_at=now + timedelta(hours=72),
    )
    session.add_all([access_req, approval_req])
    await session.commit()
    return requester, approver, access_req, approval_req, param_hash


@pytest.mark.asyncio
async def test_outbox_atomic_enqueue_constraints_and_transitions(
    outbox_db: tuple[async_sessionmaker[AsyncSession], str, str],
) -> None:
    """Verify atomic decision+outbox commit, rollback, constraints, FKs, and transitions."""
    session_factory, mig_url, db_name = outbox_db
    _validate_eval_db(db_name)

    async with session_factory() as session:
        _, approver, access_req, approval_req, param_hash = await _seed_approval_pair(
            session, suffix=uuid.uuid4().hex[:8]
        )
        repo = ApprovalRepository(session)
        now = datetime.now(UTC)

        decision_ok = ApprovalDecision(
            id=uuid7(),
            approval_request_id=approval_req.id,
            actor_user_id=approver.id,
            decision="approved",
            reason="Approved for release deployment.",
            parameter_hash=param_hash,
            idempotency_key=f"dec-{uuid.uuid4().hex[:8]}",
        )
        outbox_ok = AccessProvisioningOutbox(
            id=uuid7(),
            access_request_id=access_req.id,
            approval_decision_id=decision_ok.id,
            idempotency_key=f"prov-{access_req.id.hex}",
            parameter_hash=param_hash,
            status="pending",
            attempt_count=0,
            max_attempts=8,
            available_at=now,
            fencing_token=0,
            execution_deadline_at=now + timedelta(hours=24),
        )
        await repo.create_decision_with_outbox(decision=decision_ok, outbox=outbox_ok)
        await session.commit()

        fetched = await repo.get_outbox_by_request(access_req.id)
        assert fetched is not None
        assert fetched.id == outbox_ok.id
        assert fetched.status == "pending"

        # Valid status transitions
        for next_status in ("processing", "retry_wait", "processing", "completed"):
            fetched.status = next_status
            if next_status == "processing":
                fetched.lease_owner = "worker-1"
                fetched.lease_expires_at = now + timedelta(seconds=60)
                fetched.fencing_token += 1
            elif next_status == "completed":
                fetched.completed_at = datetime.now(UTC)
            await session.commit()

        for terminal_status in ("dead_letter", "cancelled"):
            fetched.status = terminal_status
            await session.commit()

    # Verify atomic rollback when outbox insert fails CHECK constraint
    async with session_factory() as session:
        _, approver2, access_req2, approval_req2, param_hash2 = await _seed_approval_pair(
            session, suffix=uuid.uuid4().hex[:8]
        )
        req2_id = access_req2.id
        apr2_id = approval_req2.id
        repo2 = ApprovalRepository(session)
        bad_decision = ApprovalDecision(
            id=uuid7(),
            approval_request_id=apr2_id,
            actor_user_id=approver2.id,
            decision="approved",
            reason="Should roll back atomically.",
            parameter_hash=param_hash2,
            idempotency_key=f"dec-rb-{uuid.uuid4().hex[:8]}",
        )
        bad_outbox = AccessProvisioningOutbox(
            id=uuid7(),
            access_request_id=req2_id,
            approval_decision_id=bad_decision.id,
            idempotency_key="   ",  # violates non-empty CHECK
            parameter_hash=param_hash2,
            execution_deadline_at=datetime.now(UTC) + timedelta(hours=24),
        )
        with pytest.raises(IntegrityError):
            await repo2.create_decision_with_outbox(decision=bad_decision, outbox=bad_outbox)
        await session.rollback()

        assert await repo2.get_decision_by_approval(apr2_id) is None
        assert await repo2.get_outbox_by_request(req2_id) is None

    # Verify unique idempotency_key, invalid status CHECK, and FK restriction
    async with session_factory() as session:
        _, approver3, access_req3, approval_req3, param_hash3 = await _seed_approval_pair(
            session, suffix=uuid.uuid4().hex[:8]
        )
        req3_id = access_req3.id
        apr3_id = approval_req3.id
        repo3 = ApprovalRepository(session)
        dec3 = ApprovalDecision(
            id=uuid7(),
            approval_request_id=apr3_id,
            actor_user_id=approver3.id,
            decision="approved",
            reason="Unique key & status checks.",
            parameter_hash=param_hash3,
            idempotency_key=f"dec3-{uuid.uuid4().hex[:8]}",
        )
        dup_outbox = AccessProvisioningOutbox(
            id=uuid7(),
            access_request_id=req3_id,
            approval_decision_id=dec3.id,
            idempotency_key=f"prov-{access_req.id.hex}",  # duplicates outbox_ok
            parameter_hash=param_hash3,
            execution_deadline_at=datetime.now(UTC) + timedelta(hours=24),
        )
        with pytest.raises(IntegrityError):
            await repo3.create_decision_with_outbox(decision=dec3, outbox=dup_outbox)
        await session.rollback()

        bad_status = AccessProvisioningOutbox(
            id=uuid7(),
            access_request_id=req3_id,
            approval_decision_id=uuid7(),  # invalid FK too
            idempotency_key=f"prov-{req3_id.hex}",
            parameter_hash=param_hash3,
            status="invalid_status",
            execution_deadline_at=datetime.now(UTC) + timedelta(hours=24),
        )
        session.add(bad_status)
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()

    # Verify runtime least-privilege permissions (no DELETE, no DDL)
    async with session_factory() as session:
        with pytest.raises(ProgrammingError):
            await session.execute(text("DELETE FROM access_provisioning_outbox"))
        await session.rollback()

        with pytest.raises(ProgrammingError):
            await session.execute(
                text("ALTER TABLE access_provisioning_outbox ADD COLUMN extra TEXT")
            )
        await session.rollback()

        count = (
            await session.execute(select(AccessProvisioningOutbox))
        ).scalars().all()
        assert len(count) == 1

    # Verify safe downgrade & re-upgrade on disposable DB
    _run_alembic(mig_url, "downgrade", "0007_access_approvals")
    _run_alembic(mig_url, "upgrade", "head")
