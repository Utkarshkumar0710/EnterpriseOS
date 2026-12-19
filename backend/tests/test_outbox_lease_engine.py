"""Isolated disposable PostgreSQL tests for Phase 7.1.2.3 outbox claim & lease engine."""

from __future__ import annotations

import asyncio
import os
import random
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalDecision,
    ApprovalRequest,
    AuditLog,
    User,
)
from app.repositories.approval_repository import ApprovalRepository
from app.security.passwords import hash_initial_password
from app.services.access_request_service import compute_access_parameter_hash
from app.services.exceptions import ConflictError, ValidationError
from app.services.outbox_lease_service import (
    OutboxLeaseService,
    compute_retry_backoff_seconds,
    sanitize_error_code,
    validate_outbox_transition,
)
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def _run_alembic_head(mig_url: str) -> None:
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
async def lease_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create an isolated enterpriseos_eval_* DB migrated to head and drop on teardown."""
    settings = get_settings()
    base_mig_url = settings.migration_database_url.get_secret_value()
    base_run_url = settings.database_url.get_secret_value()
    admin_url = make_url(base_mig_url).set(database="postgres")

    db_name = f"enterpriseos_eval_{uuid.uuid4().hex[:12]}"
    assert db_name.startswith("enterpriseos_eval_")
    assert db_name not in ("enterpriseos", "enterpriseos_demo")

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

    _run_alembic_head(mig_url)
    runtime_engine = create_db_engine(run_url, echo=False)
    session_factory = async_sessionmaker(
        runtime_engine, class_=AsyncSession, expire_on_commit=False
    )

    try:
        yield session_factory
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


async def _enqueue_test_outbox(
    session: AsyncSession,
    *,
    suffix: str,
    max_attempts: int = 8,
    execution_deadline_hours: int = 24,
    now: datetime | None = None,
) -> AccessProvisioningOutbox:
    ts = now or datetime.now(UTC)
    pw_hash = hash_initial_password()
    emp = User(
        id=uuid7(),
        email=f"emp.{suffix}@enterpriseos.local",
        full_name="Lease Employee",
        employee_code=f"LE-{suffix[:8]}",
        password_hash=pw_hash,
        is_active=True,
    )
    mgr = User(
        id=uuid7(),
        email=f"mgr.{suffix}@enterpriseos.local",
        full_name="Lease Manager",
        employee_code=f"LM-{suffix[:8]}",
        password_hash=pw_hash,
        is_active=True,
    )
    session.add_all([emp, mgr])
    await session.flush()

    phash = compute_access_parameter_hash(
        requester_user_id=emp.id,
        resource_identifier="git_repo_push",
        requested_access_level="write",
    )
    req = AccessRequest(
        id=uuid7(),
        requester_user_id=emp.id,
        resource_identifier="git_repo_push",
        requested_access_level="write",
        business_justification="Need access for deployment.",
        status="approved",
        parameter_hash=phash,
        idempotency_key=f"req-{suffix}",
        expires_at=ts + timedelta(hours=72),
        decided_at=ts,
    )
    apr = ApprovalRequest(
        id=uuid7(),
        access_request_id=req.id,
        assigned_approver_id=mgr.id,
        approver_strategy="direct_manager",
        status="approved",
        parameter_hash=phash,
        expires_at=ts + timedelta(hours=72),
        decided_at=ts,
    )
    session.add_all([req, apr])
    await session.flush()

    dec = ApprovalDecision(
        id=uuid7(),
        approval_request_id=apr.id,
        actor_user_id=mgr.id,
        decision="approved",
        reason="Approved for deployment.",
        parameter_hash=phash,
        idempotency_key=f"dec-{suffix}",
    )
    outbox = AccessProvisioningOutbox(
        id=uuid7(),
        access_request_id=req.id,
        approval_decision_id=dec.id,
        idempotency_key=f"prov-{req.id.hex}",
        parameter_hash=phash,
        status="pending",
        attempt_count=0,
        max_attempts=max_attempts,
        available_at=ts,
        fencing_token=0,
        execution_deadline_at=ts + timedelta(hours=execution_deadline_hours),
    )
    repo = ApprovalRepository(session)
    await repo.create_decision_with_outbox(decision=dec, outbox=outbox)
    await session.commit()
    return outbox


def test_timeout_lease_invariants_and_transition_validation() -> None:
    """Enforce lease >= 60s, timeout <= 15s, lease >= 3x timeout, and state rules."""
    with pytest.raises(PydanticValidationError):
        Settings(
            jwt_secret_key="x" * 32,
            database_url="postgresql+asyncpg://u:p@localhost/db",
            provisioning_lease_duration_seconds=30,
        )
    with pytest.raises(PydanticValidationError):
        Settings(
            jwt_secret_key="x" * 32,
            database_url="postgresql+asyncpg://u:p@localhost/db",
            provisioning_timeout_seconds=20.0,
        )

    validate_outbox_transition("pending", "processing")
    validate_outbox_transition("processing", "completed")
    with pytest.raises(ConflictError):
        validate_outbox_transition("completed", "pending")
    with pytest.raises(ConflictError):
        validate_outbox_transition("dead_letter", "processing")
    with pytest.raises(ValidationError):
        validate_outbox_transition("bogus", "processing")

    rng = random.Random(42)  # noqa: S311
    d1 = compute_retry_backoff_seconds(
        attempt_count=1, base_seconds=5.0, max_seconds=60.0, rng=rng
    )
    d2 = compute_retry_backoff_seconds(
        attempt_count=2, base_seconds=5.0, max_seconds=60.0, rng=rng
    )
    assert 5.0 <= d1 <= 6.0
    assert 10.0 <= d2 <= 12.0
    assert sanitize_error_code("  opa_timeout: secret=xyz!  ") == "opa_timeout_secret_xyz"


@pytest.mark.asyncio
async def test_concurrent_skip_locked_claims_and_stale_fencing_rejection(
    lease_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify concurrent workers claim disjointly and stale fencing tokens fail."""
    t0 = datetime.now(UTC)
    async with lease_db() as s:
        ids = [
            (await _enqueue_test_outbox(s, suffix=f"c{i}-{uuid.uuid4().hex[:6]}", now=t0)).id
            for i in range(3)
        ]

    async def _claim(worker_id: str) -> list[uuid.UUID]:
        async with lease_db() as s:
            svc = OutboxLeaseService(s)
            leases = await svc.claim_available_events(
                worker_id=worker_id, batch_size=2, now=t0
            )
            return [x.outbox_id for x in leases]

    c1, c2 = await asyncio.gather(_claim("worker-a"), _claim("worker-b"))
    assert len(c1) + len(c2) == 3
    assert set(c1).isdisjoint(set(c2))
    assert set(c1) | set(c2) == set(ids)

    # Simulate lease expiry on the first claimed row and reclaim by worker-c
    target_id = c1[0]
    async with lease_db() as s:
        row = (
            await s.execute(
                select(AccessProvisioningOutbox).where(AccessProvisioningOutbox.id == target_id)
            )
        ).scalar_one()
        stale_owner = row.lease_owner or "worker-a"
        stale_token = row.fencing_token
        assert stale_token == 1

    t_expired = t0 + timedelta(seconds=65)
    async with lease_db() as s:
        svc = OutboxLeaseService(s)
        reclaimed = await svc.claim_available_events(
            worker_id="worker-c", batch_size=5, now=t_expired
        )
        reclaimed_target = next(x for x in reclaimed if x.outbox_id == target_id)
        assert reclaimed_target.fencing_token == 2
        assert reclaimed_target.attempt_count == 2

    # Stale worker-a with fencing_token=1 cannot renew, retry, or complete
    from app.services.outbox_lease_service import ClaimedOutboxLease

    stale_lease = ClaimedOutboxLease(
        outbox_id=target_id,
        access_request_id=reclaimed_target.access_request_id,
        approval_decision_id=reclaimed_target.approval_decision_id,
        idempotency_key=reclaimed_target.idempotency_key,
        parameter_hash=reclaimed_target.parameter_hash,
        worker_id=stale_owner,
        fencing_token=stale_token,
        lease_expires_at=t0 + timedelta(seconds=60),
        attempt_count=1,
        max_attempts=8,
        execution_deadline_at=reclaimed_target.execution_deadline_at,
    )
    async with lease_db() as s:
        svc = OutboxLeaseService(s)
        with pytest.raises(ConflictError):
            await svc.renew_lease(lease=stale_lease, now=t_expired + timedelta(seconds=5))
        with pytest.raises(ConflictError):
            await svc.schedule_retry_or_dead_letter(
                lease=stale_lease, error_code="stale_err", now=t_expired + timedelta(seconds=5)
            )
        with pytest.raises(ConflictError):
            await svc.complete_claimed_event(
                lease=stale_lease, now=t_expired + timedelta(seconds=5)
            )

    # Active worker-c renews and completes cleanly
    async with lease_db() as s:
        svc = OutboxLeaseService(s)
        renewed = await svc.renew_lease(
            lease=reclaimed_target, now=t_expired + timedelta(seconds=10)
        )
        assert renewed.lease_expires_at > reclaimed_target.lease_expires_at
        done = await svc.complete_claimed_event(
            lease=renewed, now=t_expired + timedelta(seconds=12)
        )
        assert done.status == "completed"
        assert done.lease_owner is None
        assert done.completed_at is not None

        # Cannot complete twice
        with pytest.raises(ConflictError):
            await svc.complete_claimed_event(lease=renewed, now=t_expired + timedelta(seconds=13))


@pytest.mark.asyncio
async def test_retry_backoff_and_dead_letter_on_max_attempts_and_deadline(
    lease_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify retry_wait backoff and dead_letter transitions on max_attempts & deadline."""
    t0 = datetime.now(UTC)
    async with lease_db() as s:
        ob1 = await _enqueue_test_outbox(
            s, suffix=f"dlq-{uuid.uuid4().hex[:6]}", max_attempts=2, now=t0
        )
        ob2 = await _enqueue_test_outbox(
            s,
            suffix=f"exp-{uuid.uuid4().hex[:6]}",
            max_attempts=8,
            execution_deadline_hours=1,
            now=t0,
        )

    # Attempt 1 on ob1 -> retry_wait
    async with lease_db() as s:
        svc = OutboxLeaseService(s)
        leases = await svc.claim_available_events(worker_id="w1", batch_size=1, now=t0)
        assert len(leases) == 1 and leases[0].outbox_id == ob1.id
        res1 = await svc.schedule_retry_or_dead_letter(
            lease=leases[0],
            error_code="opa_503",
            now=t0 + timedelta(seconds=1),
            rng=random.Random(1),  # noqa: S311
        )
        assert res1.status == "retry_wait"
        assert res1.last_error_code == "opa_503"
        assert res1.available_at > t0 + timedelta(seconds=1)

    # Before available_at -> ob1 is not claimed; ob2 fails past deadline -> dead_letter
    t_past_deadline = t0 + timedelta(hours=2)
    async with lease_db() as s:
        svc = OutboxLeaseService(s)
        leases2 = await svc.claim_available_events(
            worker_id="w1", batch_size=10, now=t_past_deadline
        )
        assert {x.outbox_id for x in leases2} == {ob1.id, ob2.id}
        for l_item in leases2:
            res = await svc.schedule_retry_or_dead_letter(
                lease=l_item, error_code="prov_timeout", now=t_past_deadline
            )
            assert res.status == "dead_letter"

        reqs = (
            await s.execute(
                select(AccessRequest).where(
                    AccessRequest.id.in_([ob1.access_request_id, ob2.access_request_id])
                )
            )
        ).scalars().all()
        assert all(r.status == "execution_failed" for r in reqs)

        audits = (
            await s.execute(select(AuditLog).where(AuditLog.action == "outbox.dead_lettered"))
        ).scalars().all()
        assert len(audits) == 2
