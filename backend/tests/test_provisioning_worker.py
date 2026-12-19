"""Comprehensive isolated-DB tests for Phase 7.1.2.5 ProvisioningWorkerService."""

from __future__ import annotations

import asyncio
import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AccessGrant,
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalRequest,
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
from app.services.exceptions import AuthorizationError
from app.services.outbox_lease_service import OutboxLeaseService
from app.services.provisioner import MockFaultPlan, OfflineMockAccessProvisioner
from app.services.provisioning_worker_service import ProvisioningWorkerService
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


def _mock_opa(*, allow: bool = True, outage: bool = False) -> OPAClient:
    def _handler(_req: httpx.Request) -> httpx.Response:
        if outage:
            raise httpx.ConnectError("OPA unreachable")
        return httpx.Response(
            200,
            json={
                "result": {
                    "allow": allow,
                    "requires_approval": True,
                    "reasons": [] if allow else ["Denied by OPA access policy."],
                }
            },
        )

    return OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_handler),
    )


@pytest.fixture
async def worker_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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


async def _seed_actors_and_request(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    suffix: str,
) -> tuple[ActorContext, ActorContext, ActorContext, uuid.UUID, uuid.UUID]:
    pw_hash = hash_initial_password()
    async with session_factory() as s:
        role_emp = (
            await s.execute(select(Role).where(Role.name == "employee"))
        ).scalar_one_or_none()
        if role_emp is None:
            role_emp = Role(id=uuid7(), name="employee", description="Employee")
            role_mgr = Role(id=uuid7(), name="manager", description="Manager")
            role_adm = Role(id=uuid7(), name="admin", description="Admin")
            s.add_all([role_emp, role_mgr, role_adm])
            await s.flush()
        else:
            role_mgr = (await s.execute(select(Role).where(Role.name == "manager"))).scalar_one()
            role_adm = (await s.execute(select(Role).where(Role.name == "admin"))).scalar_one()

        dept = Department(
            id=uuid7(),
            code=f"IT-{suffix[:6]}",
            name=f"IT {suffix}",
            is_active=True,
        )
        mgr = User(
            id=uuid7(),
            email=f"mgr.{suffix}@enterpriseos.local",
            full_name="Worker Test Manager",
            employee_code=f"WM-{suffix[:6]}",
            password_hash=pw_hash,
            is_active=True,
        )
        adm = User(
            id=uuid7(),
            email=f"adm.{suffix}@enterpriseos.local",
            full_name="Worker Test Admin",
            employee_code=f"WA-{suffix[:6]}",
            password_hash=pw_hash,
            is_active=True,
        )
        s.add_all([dept, mgr, adm])
        await s.flush()

        emp = User(
            id=uuid7(),
            email=f"emp.{suffix}@enterpriseos.local",
            full_name="Worker Test Employee",
            employee_code=f"WE-{suffix[:6]}",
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
                UserRole(user_id=adm.id, role_id=role_adm.id),
                UserDepartment(user_id=emp.id, department_id=dept.id, is_primary=True),
                UserDepartment(user_id=mgr.id, department_id=dept.id, is_primary=True),
                UserDepartment(user_id=adm.id, department_id=dept.id, is_primary=True),
            ]
        )
        await s.commit()

        emp_ctx = ActorContext(
            user_id=emp.id, role_names=frozenset({"employee"}), department_ids=frozenset({dept.id})
        )
        mgr_ctx = ActorContext(
            user_id=mgr.id, role_names=frozenset({"manager"}), department_ids=frozenset({dept.id})
        )
        adm_ctx = ActorContext(
            user_id=adm.id, role_names=frozenset({"admin"}), department_ids=frozenset({dept.id})
        )

    async with session_factory() as s:
        req_svc = AccessRequestService(s, opa_client=_mock_opa(allow=True))
        created = await req_svc.create_pending_request(
            emp_ctx,
            AccessRequestCreateInput(
                resource_id="github_enterprise",
                requested_access_level="write",
                justification="Need git push access for service deployment.",
                idempotency_key=f"req-{suffix}",
            ),
        )
        assert created.approval_request_id is not None
        return emp_ctx, mgr_ctx, adm_ctx, created.id, created.approval_request_id


@pytest.mark.asyncio
async def test_end_to_end_enqueue_worker_execution_and_live_opa(
    worker_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify ApprovalService atomic enqueue + ProvisioningWorkerService with live OPA."""
    settings = get_settings()
    live_opa = OPAClient(opa_url=settings.opa_url, timeout_ms=settings.opa_timeout_ms)
    _, mgr_ctx, _, req_id, apr_id = await _seed_actors_and_request(
        worker_db, suffix=uuid.uuid4().hex[:8]
    )

    async with worker_db() as s:
        app_svc = ApprovalService(s, opa_client=live_opa)
        dec_res = await app_svc.decide_approval(
            mgr_ctx,
            apr_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Approved for release.",
                idempotency_key=f"dec-{uuid.uuid4().hex[:8]}",
            ),
            enqueue_only=True,
        )
        assert dec_res.approval_request.access_request_status == "approved"
        assert dec_res.approval_request.grant is None

    prov = OfflineMockAccessProvisioner()
    async with worker_db() as s:
        worker = ProvisioningWorkerService(s, opa_client=live_opa, provisioner=prov)
        summary = await worker.run_once(worker_id="worker-live-1")
        assert summary.claimed == 1
        assert summary.completed == 1

    async with worker_db() as s:
        grants = (
            await s.execute(select(AccessGrant).where(AccessGrant.access_request_id == req_id))
        ).scalars().all()
        assert len(grants) == 1
        assert grants[0].is_mock is True
        req_row = (
            await s.execute(select(AccessRequest).where(AccessRequest.id == req_id))
        ).scalar_one()
        assert req_row.status == "executed"
        outbox_row = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req_id
                )
            )
        ).scalar_one()
        assert outbox_row.status == "completed"


@pytest.mark.asyncio
async def test_concurrent_workers_stale_fencing_and_approval_expiry_separation(
    worker_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify concurrent execution, stale worker fencing, and separate execution deadline."""
    t0 = datetime.now(UTC)
    prov = OfflineMockAccessProvisioner()
    req_ids: list[uuid.UUID] = []

    for _ in range(2):
        _, mgr_ctx, _, req_id, apr_id = await _seed_actors_and_request(
            worker_db, suffix=uuid.uuid4().hex[:8]
        )
        req_ids.append(req_id)
        async with worker_db() as s:
            await ApprovalService(s, opa_client=_mock_opa(allow=True)).decide_approval(
                mgr_ctx,
                apr_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Concurrent test approval.",
                    idempotency_key=f"dec-{uuid.uuid4().hex[:8]}",
                ),
                enqueue_only=True,
            )

    # Set approval_requests.expires_at in the past on req_ids[0] — must NOT block queued execution!
    async with worker_db() as s:
        apr0 = (
            await s.execute(
                select(ApprovalRequest).where(ApprovalRequest.access_request_id == req_ids[0])
            )
        ).scalar_one()
        apr0.expires_at = datetime.now(UTC) - timedelta(hours=1)
        await s.commit()

    t0 = datetime.now(UTC) + timedelta(seconds=1)
    async def _run(wid: str) -> int:
        async with worker_db() as s:
            res = await ProvisioningWorkerService(
                s, opa_client=_mock_opa(allow=True), provisioner=prov
            ).run_once(worker_id=wid, batch_size=1, now=t0)
            return res.completed

    done1, done2 = await asyncio.gather(_run("w-a"), _run("w-b"))
    assert done1 + done2 == 2

    # Test stale worker fencing: Worker 1 claims req3, lease expires, Worker 2 completes
    _, mgr3, _, req3_id, apr3_id = await _seed_actors_and_request(
        worker_db, suffix=uuid.uuid4().hex[:8]
    )
    async with worker_db() as s:
        await ApprovalService(s, opa_client=_mock_opa(allow=True)).decide_approval(
            mgr3,
            apr3_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Stale worker test.",
                idempotency_key=f"dec-{uuid.uuid4().hex[:8]}",
            ),
            enqueue_only=True,
        )

    t_claim = datetime.now(UTC) + timedelta(seconds=1)
    async with worker_db() as s:
        stale_leases = await OutboxLeaseService(s).claim_available_events(
            worker_id="stale-w1", now=t_claim
        )
        stale_lease = next(x for x in stale_leases if x.access_request_id == req3_id)

    t_reclaim = t_claim + timedelta(seconds=65)
    async with worker_db() as s:
        summary2 = await ProvisioningWorkerService(
            s, opa_client=_mock_opa(allow=True), provisioner=prov
        ).run_once(worker_id="fresh-w2", now=t_reclaim)
        assert summary2.completed == 1

    async with worker_db() as s:
        w1 = ProvisioningWorkerService(s, opa_client=_mock_opa(allow=True), provisioner=prov)
        outcome = await w1._finalize_grant_tx(
            lease=stale_lease,
            access_req_id=req3_id,
            decision_id=stale_lease.approval_decision_id,
            requester_user_id=uuid7(),
            resource_identifier="github_enterprise",
            access_level="write",
            external_grant_ref="mock-grant-stale",
            is_mock=True,
            now=t_reclaim + timedelta(seconds=1),
        )
        assert outcome == "stale_fenced"


@pytest.mark.asyncio
async def test_opa_outage_denial_unknown_reconciliation_and_admin_requeue(
    worker_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify OPA 503 retry, OPA 403 dead-letter, timeout lookup, and admin requeue."""
    prov = OfflineMockAccessProvisioner()

    # Case 1: OPA 503 -> retry_wait -> recovers -> timeout_after_apply -> lookup reconciles
    emp1, mgr1, _adm1, req1_id, apr1_id = await _seed_actors_and_request(
        worker_db, suffix=uuid.uuid4().hex[:8]
    )
    async with worker_db() as s:
        await ApprovalService(s, opa_client=_mock_opa(allow=True)).decide_approval(
            mgr1,
            apr1_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="OPA outage + timeout recovery.",
                idempotency_key=f"dec-{uuid.uuid4().hex[:8]}",
            ),
            enqueue_only=True,
        )

    t_case1 = datetime.now(UTC) + timedelta(seconds=1)
    async with worker_db() as s:
        sum_503 = await ProvisioningWorkerService(
            s, opa_client=_mock_opa(outage=True), provisioner=prov
        ).run_once(worker_id="w-503", now=t_case1)
        assert sum_503.retried == 1

    # Register timeout_after_apply for retry -> lookup_existing_grant reconciles immediately
    prov.register_fault(
        f"prov-{req1_id.hex}",
        MockFaultPlan(mode="timeout_after_apply", delay_seconds=0.0, error_code="net_timeout"),
    )
    t_retry = t_case1 + timedelta(seconds=30)
    async with worker_db() as s:
        sum_ok = await ProvisioningWorkerService(
            s, opa_client=_mock_opa(allow=True), provisioner=prov
        ).run_once(worker_id="w-rec", now=t_retry)
        assert sum_ok.completed == 1

    # Case 2: OPA 403 denial -> dead_letter -> admin requeue -> succeeds
    _, mgr2, adm2, req2_id, apr2_id = await _seed_actors_and_request(
        worker_db, suffix=uuid.uuid4().hex[:8]
    )
    async with worker_db() as s:
        await ApprovalService(s, opa_client=_mock_opa(allow=True)).decide_approval(
            mgr2,
            apr2_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Dead letter and requeue test.",
                idempotency_key=f"dec-{uuid.uuid4().hex[:8]}",
            ),
            enqueue_only=True,
        )

    t_case2 = datetime.now(UTC) + timedelta(seconds=1)
    async with worker_db() as s:
        sum_403 = await ProvisioningWorkerService(
            s, opa_client=_mock_opa(allow=False), provisioner=prov
        ).run_once(worker_id="w-403", now=t_case2)
        assert sum_403.dead_lettered == 1
        ob2 = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req2_id
                )
            )
        ).scalar_one()
        ob2_id = ob2.id
        assert ob2.last_error_code == "opa_denied"

    # Non-admin employee cannot requeue
    async with worker_db() as s:
        w_svc = ProvisioningWorkerService(s, opa_client=_mock_opa(allow=True), provisioner=prov)
        with pytest.raises(AuthorizationError):
            await w_svc.requeue_dead_letter_event(
                actor=emp1, outbox_id=ob2_id, reason="Unauthorized attempt", now=t_retry
            )

    # Active admin requeues and worker completes cleanly
    async with worker_db() as s:
        w_svc = ProvisioningWorkerService(s, opa_client=_mock_opa(allow=True), provisioner=prov)
        requeued = await w_svc.requeue_dead_letter_event(
            actor=adm2, outbox_id=ob2_id, reason="OPA policy restored", now=t_retry
        )
        assert requeued.status == "pending"

    async with worker_db() as s:
        sum_requeued = await ProvisioningWorkerService(
            s, opa_client=_mock_opa(allow=True), provisioner=prov
        ).run_once(worker_id="w-req", now=t_retry + timedelta(seconds=1))
        assert sum_requeued.completed == 1


@pytest.mark.asyncio
async def test_cancellation_during_provisioning_deprovisions_and_never_marks_executed(
    worker_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify cancelled/rejected request during provisioning never becomes executed."""
    t0 = datetime.now(UTC)
    prov = OfflineMockAccessProvisioner()
    emp, mgr, _, req_id, apr_id = await _seed_actors_and_request(
        worker_db, suffix=uuid.uuid4().hex[:8]
    )

    async with worker_db() as s:
        await ApprovalService(s, opa_client=_mock_opa(allow=True)).decide_approval(
            mgr,
            apr_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Approved before mid-flight cancel.",
                idempotency_key=f"dec-{uuid.uuid4().hex[:8]}",
            ),
            enqueue_only=True,
        )

    t_can = datetime.now(UTC) + timedelta(seconds=1)
    async with worker_db() as s:
        leases = await OutboxLeaseService(s).claim_available_events(worker_id="w-can", now=t_can)
        lease = next(x for x in leases if x.access_request_id == req_id)

    # External provision succeeds before Tx B runs
    from app.services.provisioner import ProvisioningRequest, invoke_provision_with_timeout

    ext = await invoke_provision_with_timeout(
        prov,
        request=ProvisioningRequest(
            access_request_id=req_id,
            user_id=emp.user_id,
            resource_identifier="github_enterprise",
            requested_access_level="write",
            parameter_hash=lease.parameter_hash,
        ),
        idempotency_key=lease.idempotency_key,
    )
    assert ext.status == "succeeded" and ext.external_grant_reference is not None

    # Request is rejected/cancelled while external call was in-flight
    async with worker_db() as s:
        req_row = (
            await s.execute(select(AccessRequest).where(AccessRequest.id == req_id))
        ).scalar_one()
        req_row.status = "rejected"
        await s.commit()

    async with worker_db() as s:
        w = ProvisioningWorkerService(s, opa_client=_mock_opa(allow=True), provisioner=prov)
        outcome = await w._finalize_grant_tx(
            lease=lease,
            access_req_id=req_id,
            decision_id=lease.approval_decision_id,
            requester_user_id=emp.user_id,
            resource_identifier="github_enterprise",
            access_level="write",
            external_grant_ref=ext.external_grant_reference,
            is_mock=True,
            now=t0 + timedelta(seconds=2),
        )
        assert outcome == "cancelled"

    # Verify request is NOT executed, outbox is cancelled, and deprovisioned audit exists
    async with worker_db() as s:
        req_row = (
            await s.execute(select(AccessRequest).where(AccessRequest.id == req_id))
        ).scalar_one()
        assert req_row.status != "executed"
        ob = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req_id
                )
            )
        ).scalar_one()
        assert ob.status == "cancelled"
        audits = (
            await s.execute(
                select(AuditLog).where(AuditLog.action == "access_grant.deprovisioned_on_cancel")
            )
        ).scalars().all()
        assert len(audits) == 1
