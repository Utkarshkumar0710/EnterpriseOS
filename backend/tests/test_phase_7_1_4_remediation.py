"""Regression tests for Phase 7.1.4 remediations (F-01 through F-04)."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AccessGrant,
    AccessProvisioningOutbox,
    AccessRequest,
    AuditLog,
    Department,
    Role,
    User,
    UserDepartment,
    UserRole,
)
from app.schemas.access_request import AccessRequestCreateInput
from app.schemas.approval import ApprovalDecisionChoice, ApprovalDecisionCreateRequest
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.security.passwords import hash_initial_password
from app.services.access_request_service import AccessRequestService
from app.services.approval_service import ApprovalService
from app.services.exceptions import ConflictError, ValidationError
from app.services.outbox_lease_service import OutboxLeaseService
from app.services.provisioner import (
    DeprovisionResult,
    OfflineMockAccessProvisioner,
    ProvisioningRequest,
    ProvisioningResult,
)
from app.services.provisioning_worker_service import ProvisioningWorkerService
from sqlalchemy import select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError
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


def _mock_opa(*, allow: bool = True) -> OPAClient:
    return OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={
                    "result": {
                        "allow": allow,
                        "requires_approval": True,
                        "reasons": [] if allow else ["Denied"],
                    }
                },
            )
        ),
    )


@pytest.fixture
async def rem_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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


async def _seed_and_approve(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    enqueue_only: bool = True,
) -> tuple[ActorContext, ActorContext, uuid.UUID, uuid.UUID, str]:
    suffix = uuid.uuid4().hex[:8]
    pw_hash = hash_initial_password()
    async with session_factory() as s:
        role_emp = (
            await s.execute(select(Role).where(Role.name == "employee"))
        ).scalar_one_or_none()
        if role_emp is None:
            role_emp = Role(id=uuid7(), name="employee", description="Employee")
            role_mgr = Role(id=uuid7(), name="manager", description="Manager")
            s.add_all([role_emp, role_mgr])
            await s.flush()
        else:
            role_mgr = (await s.execute(select(Role).where(Role.name == "manager"))).scalar_one()

        dept = Department(id=uuid7(), code=f"D-{suffix[:6]}", name=f"Dept {suffix}", is_active=True)
        mgr = User(
            id=uuid7(),
            email=f"mgr.{suffix}@enterpriseos.local",
            full_name="Rem Manager",
            employee_code=f"RM-{suffix[:6]}",
            password_hash=pw_hash,
            is_active=True,
        )
        s.add_all([dept, mgr])
        await s.flush()

        emp = User(
            id=uuid7(),
            email=f"emp.{suffix}@enterpriseos.local",
            full_name="Rem Employee",
            employee_code=f"RE-{suffix[:6]}",
            password_hash=pw_hash,
            is_active=True,
            manager_id=mgr.id,
        )
        s.add(emp)
        await s.flush()
        s.add_all(
            [
                UserRole(user_id=emp.id, role_id=role_emp.id),
                UserRole(user_id=mgr.id, role_id=role_mgr.id),
                UserDepartment(user_id=emp.id, department_id=dept.id, is_primary=True),
                UserDepartment(user_id=mgr.id, department_id=dept.id, is_primary=True),
            ]
        )
        await s.commit()
        emp_ctx = ActorContext(
            user_id=emp.id, role_names=frozenset({"employee"}), department_ids=frozenset({dept.id})
        )
        mgr_ctx = ActorContext(
            user_id=mgr.id, role_names=frozenset({"manager"}), department_ids=frozenset({dept.id})
        )

    async with session_factory() as s:
        created = await AccessRequestService(s, opa_client=_mock_opa()).create_pending_request(
            emp_ctx,
            AccessRequestCreateInput(
                resource_id="github_enterprise",
                requested_access_level="write",
                justification="Regression test access request.",
                idempotency_key=f"req-{suffix}",
            ),
        )
        assert created.approval_request_id is not None
        req_id, apr_id = created.id, created.approval_request_id

    dec_key = f"dec-{suffix}"
    async with session_factory() as s:
        await ApprovalService(s, opa_client=_mock_opa()).decide_approval(
            mgr_ctx,
            apr_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Approved for regression test.",
                idempotency_key=dec_key,
            ),
            enqueue_only=enqueue_only,
        )
    return emp_ctx, mgr_ctx, req_id, apr_id, dec_key


@pytest.mark.asyncio
async def test_f01_cancellation_fencing_and_unclaimed_cancel(
    rem_db: async_sessionmaker[AsyncSession],
) -> None:
    """F-01: Stale cancel_event fails without mutation; unclaimed cancel still works."""
    _, _, req_id, _, _ = await _seed_and_approve(rem_db, enqueue_only=True)
    _, _, req2_id, _, _ = await _seed_and_approve(rem_db, enqueue_only=True)

    t_now = datetime.now(UTC) + timedelta(seconds=1)
    async with rem_db() as s:
        leases = await OutboxLeaseService(s).claim_available_events(worker_id="w1", now=t_now)
        l1 = next(x for x in leases if x.access_request_id == req_id)

        with pytest.raises(ValidationError):
            await OutboxLeaseService(s).cancel_event(outbox_id=l1.outbox_id, worker_id="w1")

        with pytest.raises(ConflictError):
            await OutboxLeaseService(s).cancel_event(
                outbox_id=l1.outbox_id,
                worker_id="w1",
                fencing_token=l1.fencing_token + 99,
            )

        # Row remains untouched in 'processing'
        ob1 = (
            await s.execute(
                select(AccessProvisioningOutbox).where(AccessProvisioningOutbox.id == l1.outbox_id)
            )
        ).scalar_one()
        assert ob1.status == "processing"

        # Unclaimed req2 can still be cancelled without worker_id/fencing_token
        ob2 = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req2_id
                )
            )
        ).scalar_one()
        cancelled = await OutboxLeaseService(s).cancel_event(outbox_id=ob2.id, now=t_now)
        assert cancelled.status == "cancelled"


@pytest.mark.asyncio
async def test_f02_approval_replay_enqueue_only_and_reconcile_gating(
    rem_db: async_sessionmaker[AsyncSession],
) -> None:
    """F-02: Replay honors enqueue_only, syncs outbox, and gates reconcile_stuck_executions."""
    _, mgr_ctx, req_id, apr_id, dec_key = await _seed_and_approve(rem_db, enqueue_only=True)

    # Replay with enqueue_only=True must NOT execute grant synchronously or duplicate outbox
    async with rem_db() as s:
        res = await ApprovalService(s, opa_client=_mock_opa()).decide_approval(
            mgr_ctx,
            apr_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Approved for regression test.",
                idempotency_key=dec_key,
            ),
            enqueue_only=True,
        )
        assert res.replayed is True
        assert res.approval_request.grant is None
        outboxes = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req_id
                )
            )
        ).scalars().all()
        assert len(outboxes) == 1
        assert outboxes[0].status == "pending"

    # Claim outbox -> reconcile_stuck_executions skips 'processing' outbox
    t_now = datetime.now(UTC) + timedelta(seconds=1)
    async with rem_db() as s:
        await OutboxLeaseService(s).claim_available_events(worker_id="w-active", now=t_now)

    async with rem_db() as s:
        rec = await ApprovalService(s, opa_client=_mock_opa()).reconcile_stuck_executions(
            stale_after_seconds=0
        )
        assert rec == {"reconciled": 0, "failed": 0}

    # Replay with enqueue_only=False executes and syncs outbox to completed
    _, mgr2, req2_id, apr2_id, dec2_key = await _seed_and_approve(rem_db, enqueue_only=True)
    async with rem_db() as s:
        res2 = await ApprovalService(s, opa_client=_mock_opa()).decide_approval(
            mgr2,
            apr2_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Approved for regression test.",
                idempotency_key=dec2_key,
            ),
            enqueue_only=False,
        )
        assert res2.replayed is True
        assert res2.approval_request.grant is not None
        ob2 = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req2_id
                )
            )
        ).scalar_one()
        assert ob2.status == "completed"


@pytest.mark.asyncio
async def test_f03_integrity_error_validation_on_finalize(
    rem_db: async_sessionmaker[AsyncSession],
) -> None:
    """F-03: Unrelated IntegrityErrors and mismatched grants are re-raised."""
    emp_ctx, _, req_id, _, _ = await _seed_and_approve(rem_db, enqueue_only=True)
    t_now = datetime.now(UTC) + timedelta(seconds=1)
    async with rem_db() as s:
        leases = await OutboxLeaseService(s).claim_available_events(worker_id="w-int", now=t_now)
        lease = next(x for x in leases if x.access_request_id == req_id)

    # 1. Unrelated IntegrityError (non-grant-uniqueness constraint) must re-raise
    class _FakeOrigError(Exception):
        constraint_name = "ck_access_grants_status_valid"

    async with rem_db() as s:
        worker = ProvisioningWorkerService(
            s, opa_client=_mock_opa(), provisioner=OfflineMockAccessProvisioner()
        )
        with (
            patch.object(
                worker._approvals,
                "create_grant",
                new=AsyncMock(side_effect=IntegrityError("stmt", {}, _FakeOrigError("check"))),
            ),
            pytest.raises(IntegrityError),
        ):
            await worker._finalize_grant_tx(
                lease=lease,
                access_req_id=req_id,
                decision_id=lease.approval_decision_id,
                requester_user_id=emp_ctx.user_id,
                resource_identifier="github_enterprise",
                access_level="write",
                external_grant_ref="mock-grant-1",
                is_mock=True,
                now=t_now,
            )

    # 2. Grant uniqueness race where reloaded grant is revoked (status != active) must re-raise
    async with rem_db() as s:
        s.add(
            AccessGrant(
                id=uuid7(),
                access_request_id=req_id,
                approval_decision_id=lease.approval_decision_id,
                user_id=emp_ctx.user_id,
                resource_identifier="github_enterprise",
                access_level="write",
                status="revoked",
                external_grant_id="mock-grant-rev",
                is_mock=True,
                revoked_at=t_now,
            )
        )
        await s.commit()

    class _FakeUqOrigError(Exception):
        constraint_name = "uq_access_grants_access_request_id"

    async with rem_db() as s:
        worker2 = ProvisioningWorkerService(
            s, opa_client=_mock_opa(), provisioner=OfflineMockAccessProvisioner()
        )
        with (
            patch.object(
                worker2._approvals,
                "get_grant_by_request",
                new=AsyncMock(
                    side_effect=[
                        None,
                        AccessGrant(
                            id=uuid7(),
                            access_request_id=req_id,
                            approval_decision_id=lease.approval_decision_id,
                            user_id=emp_ctx.user_id,
                            resource_identifier="github_enterprise",
                            access_level="write",
                            status="revoked",
                            is_mock=True,
                        ),
                    ]
                ),
            ),
            patch.object(
                worker2._approvals,
                "create_grant",
                new=AsyncMock(side_effect=IntegrityError("stmt", {}, _FakeUqOrigError("dup"))),
            ),
            pytest.raises(IntegrityError),
        ):
            await worker2._finalize_grant_tx(
                lease=lease,
                access_req_id=req_id,
                decision_id=lease.approval_decision_id,
                requester_user_id=emp_ctx.user_id,
                resource_identifier="github_enterprise",
                access_level="write",
                external_grant_ref="mock-grant-1",
                is_mock=True,
                now=t_now,
            )


@pytest.mark.asyncio
async def test_f04_deprovision_exception_persists_revoked_grant_and_alert(
    rem_db: async_sessionmaker[AsyncSession],
) -> None:
    """F-04: Unexpected deprovision exception records revoked grant and cancellation_alert."""

    class _ExplodingDeprovisioner:
        async def provision(
            self, request: ProvisioningRequest, idempotency_key: str
        ) -> ProvisioningResult:
            del idempotency_key
            return ProvisioningResult(
                status="succeeded",
                external_grant_reference=f"mock-grant-{request.access_request_id.hex[:12]}",
                is_mock=True,
            )

        async def lookup_existing_grant(self, idempotency_key: str) -> ProvisioningResult | None:
            del idempotency_key
            return None

        async def deprovision(
            self, external_grant_reference: str, idempotency_key: str
        ) -> DeprovisionResult:
            del external_grant_reference, idempotency_key
            raise RuntimeError("Target IAM exploded during deprovision")

    emp_ctx, _, req_id, _, _ = await _seed_and_approve(rem_db, enqueue_only=True)
    t_now = datetime.now(UTC) + timedelta(seconds=1)
    async with rem_db() as s:
        leases = await OutboxLeaseService(s).claim_available_events(worker_id="w-exp", now=t_now)
        lease = next(x for x in leases if x.access_request_id == req_id)
        req_row = (
            await s.execute(select(AccessRequest).where(AccessRequest.id == req_id))
        ).scalar_one()
        req_row.status = "rejected"
        await s.commit()

    async with rem_db() as s:
        worker = ProvisioningWorkerService(
            s, opa_client=_mock_opa(), provisioner=_ExplodingDeprovisioner()
        )
        outcome = await worker._finalize_grant_tx(
            lease=lease,
            access_req_id=req_id,
            decision_id=lease.approval_decision_id,
            requester_user_id=emp_ctx.user_id,
            resource_identifier="github_enterprise",
            access_level="write",
            external_grant_ref="mock-grant-boom",
            is_mock=True,
            now=t_now,
        )
        assert outcome == "cancelled"

    async with rem_db() as s:
        req_row = (
            await s.execute(select(AccessRequest).where(AccessRequest.id == req_id))
        ).scalar_one()
        assert req_row.status != "executed"
        grant = (
            await s.execute(select(AccessGrant).where(AccessGrant.access_request_id == req_id))
        ).scalar_one()
        assert grant.status == "revoked"
        alert = (
            await s.execute(
                select(AuditLog).where(AuditLog.action == "access_grant.cancellation_alert")
            )
        ).scalar_one()
        assert alert.outcome == "failure"
        assert alert.details.get("error_code") == "RuntimeError"
