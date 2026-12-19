"""Tests for Phase 7.1.2.4 Provisioner contract and OfflineMockAccessProvisioner."""

from __future__ import annotations

import logging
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
    AccessGrant,
    AccessProvisioningOutbox,
    AccessRequest,
    ApprovalDecision,
    ApprovalRequest,
    User,
)
from app.repositories.approval_repository import ApprovalRepository
from app.security.passwords import hash_initial_password
from app.services.access_request_service import compute_access_parameter_hash
from app.services.outbox_lease_service import OutboxLeaseService
from app.services.provisioner import (
    MockFaultPlan,
    OfflineMockAccessProvisioner,
    ProvisioningRequest,
    invoke_provision_with_timeout,
)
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
async def provisioner_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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


def _sample_req() -> ProvisioningRequest:
    req_id = uuid7()
    user_id = uuid7()
    return ProvisioningRequest(
        access_request_id=req_id,
        user_id=user_id,
        resource_identifier="git_repo_push",
        requested_access_level="write",
        parameter_hash=compute_access_parameter_hash(
            requester_user_id=user_id,
            resource_identifier="git_repo_push",
            requested_access_level="write",
        ),
    )


@pytest.mark.asyncio
async def test_offline_mock_provision_idempotency_lookup_and_deprovision() -> None:
    """Verify first provision, duplicate idempotent call, and repeated deprovision."""
    prov = OfflineMockAccessProvisioner()
    req = _sample_req()
    key = f"prov-{req.access_request_id.hex}"

    assert await prov.lookup_existing_grant(key) is None

    first = await prov.provision(req, key)
    assert first.status == "succeeded"
    assert first.is_mock is True
    assert first.external_grant_reference == f"mock-grant-{req.access_request_id.hex[:12]}"
    assert first.external_operation_id is not None

    dup = await prov.provision(req, key)
    assert dup.status == "already_provisioned"
    assert dup.external_grant_reference == first.external_grant_reference
    assert dup.external_operation_id == first.external_operation_id
    assert dup.is_mock is True

    looked_up = await prov.lookup_existing_grant(key)
    assert looked_up is not None
    assert looked_up.status == "already_provisioned"
    assert looked_up.external_grant_reference == first.external_grant_reference

    assert first.external_grant_reference is not None
    deprov1 = await prov.deprovision(first.external_grant_reference, f"deprov-{key}")
    assert deprov1.status == "deprovisioned"
    assert deprov1.is_mock is True

    deprov2 = await prov.deprovision(first.external_grant_reference, f"deprov-{key}")
    assert deprov2.status == "already_deprovisioned"

    deprov_missing = await prov.deprovision("mock-grant-nonexistent", f"deprov-missing-{key}")
    assert deprov_missing.status == "not_found"


@pytest.mark.asyncio
async def test_timeout_lookup_partial_unknown_and_secret_free_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify <=15s timeout enforcement, lookup after timeout, partial/unknown, and clean logs."""
    prov = OfflineMockAccessProvisioner()
    req = _sample_req()

    # Invalid timeout > 15.0 rejected
    with pytest.raises(ValueError, match=r"15\.0"):
        await invoke_provision_with_timeout(
            prov, request=req, idempotency_key="k-invalid", timeout_seconds=16.0
        )

    # Simulated timeout after external apply -> unknown_outcome, then lookup recovers grant
    k_timeout = f"prov-to-{req.access_request_id.hex}"
    prov.register_fault(
        k_timeout,
        MockFaultPlan(
            mode="timeout_after_apply",
            delay_seconds=0.2,
            error_code="downstream_timeout",
        ),
    )
    with caplog.at_level(logging.WARNING):
        res_to = await invoke_provision_with_timeout(
            prov, request=req, idempotency_key=k_timeout, timeout_seconds=0.05
        )
    assert res_to.status == "unknown_outcome"
    assert res_to.error_code == "provisioner_timeout"
    assert res_to.retryable is True
    assert "secret" not in caplog.text.lower()
    assert "password" not in caplog.text.lower()

    recovered = await prov.lookup_existing_grant(k_timeout)
    assert recovered is not None
    assert recovered.status == "already_provisioned"
    assert recovered.external_grant_reference == f"mock-grant-{req.access_request_id.hex[:12]}"

    # Partial failure -> retryable_failure with operation_id, next call succeeds
    req2 = _sample_req()
    k_partial = f"prov-part-{req2.access_request_id.hex}"
    prov.register_fault(
        k_partial,
        MockFaultPlan(mode="partial_failure", error_code="partial_step_failed"),
    )
    res_part = await prov.provision(req2, k_partial)
    assert res_part.status == "retryable_failure"
    assert res_part.retryable is True
    assert res_part.external_operation_id is not None

    res_part_ok = await prov.provision(req2, k_partial)
    assert res_part_ok.status == "succeeded"

    # Unknown after apply -> lookup recovers; permanent failure -> non-retryable
    req3 = _sample_req()
    k_unk = f"prov-unk-{req3.access_request_id.hex}"
    prov.register_fault(k_unk, MockFaultPlan(mode="unknown_after_apply"))
    res_unk = await prov.provision(req3, k_unk)
    assert res_unk.status == "unknown_outcome"
    assert await prov.lookup_existing_grant(k_unk) is not None

    req4 = _sample_req()
    k_perm = f"prov-perm-{req4.access_request_id.hex}"
    prov.register_fault(
        k_perm, MockFaultPlan(mode="permanent_failure", error_code="invalid_target_role")
    )
    res_perm = await prov.provision(req4, k_perm)
    assert res_perm.status == "permanent_failure"
    assert res_perm.retryable is False


@pytest.mark.asyncio
async def test_external_success_followed_by_db_failure_recovers_via_lookup(
    provisioner_db: async_sessionmaker[AsyncSession],
) -> None:
    """Simulate external provision success + DB failure, then lease reclaim + lookup."""
    t0 = datetime.now(UTC)
    pw_hash = hash_initial_password()
    async with provisioner_db() as s:
        emp = User(
            id=uuid7(),
            email=f"emp.{uuid.uuid4().hex[:6]}@enterpriseos.local",
            full_name="Prov Employee",
            employee_code=f"PE-{uuid.uuid4().hex[:6]}",
            password_hash=pw_hash,
            is_active=True,
        )
        mgr = User(
            id=uuid7(),
            email=f"mgr.{uuid.uuid4().hex[:6]}@enterpriseos.local",
            full_name="Prov Manager",
            employee_code=f"PM-{uuid.uuid4().hex[:6]}",
            password_hash=pw_hash,
            is_active=True,
        )
        s.add_all([emp, mgr])
        await s.flush()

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
            business_justification="Need repo write access.",
            status="approved",
            parameter_hash=phash,
            idempotency_key=f"req-{uuid.uuid4().hex[:8]}",
            expires_at=t0 + timedelta(hours=72),
            decided_at=t0,
        )
        apr = ApprovalRequest(
            id=uuid7(),
            access_request_id=req.id,
            assigned_approver_id=mgr.id,
            approver_strategy="direct_manager",
            status="approved",
            parameter_hash=phash,
            expires_at=t0 + timedelta(hours=72),
            decided_at=t0,
        )
        s.add_all([req, apr])
        await s.flush()

        dec = ApprovalDecision(
            id=uuid7(),
            approval_request_id=apr.id,
            actor_user_id=mgr.id,
            decision="approved",
            reason="Approved.",
            parameter_hash=phash,
            idempotency_key=f"dec-{uuid.uuid4().hex[:8]}",
        )
        outbox = AccessProvisioningOutbox(
            id=uuid7(),
            access_request_id=req.id,
            approval_decision_id=dec.id,
            idempotency_key=f"prov-{req.id.hex}",
            parameter_hash=phash,
            status="pending",
            available_at=t0,
            execution_deadline_at=t0 + timedelta(hours=24),
        )
        await ApprovalRepository(s).create_decision_with_outbox(decision=dec, outbox=outbox)
        await s.commit()
        req_id, dec_id, emp_id, idem_key = req.id, dec.id, emp.id, outbox.idempotency_key

    prov = OfflineMockAccessProvisioner()
    prov_req = ProvisioningRequest(
        access_request_id=req_id,
        user_id=emp_id,
        resource_identifier="git_repo_push",
        requested_access_level="write",
        parameter_hash=phash,
    )

    # Worker 1 claims, external provision succeeds, then DB commit fails (simulated crash)
    async with provisioner_db() as s:
        leases = await OutboxLeaseService(s).claim_available_events(worker_id="w1", now=t0)
        assert len(leases) == 1
    ext_res = await invoke_provision_with_timeout(
        prov, request=prov_req, idempotency_key=idem_key, timeout_seconds=15.0
    )
    assert ext_res.status == "succeeded"
    # Simulated DB failure: Worker 1 never commits AccessGrant or outbox completion.

    # Lease expires -> Worker 2 reclaims, calls lookup_existing_grant first, persists AccessGrant
    t_reclaim = t0 + timedelta(seconds=65)
    async with provisioner_db() as s:
        leases2 = await OutboxLeaseService(s).claim_available_events(
            worker_id="w2", now=t_reclaim
        )
        assert len(leases2) == 1
        assert leases2[0].fencing_token == 2

    looked = await prov.lookup_existing_grant(idem_key)
    assert looked is not None
    assert looked.external_grant_reference == ext_res.external_grant_reference

    async with provisioner_db() as s:
        grant = AccessGrant(
            id=uuid7(),
            access_request_id=req_id,
            approval_decision_id=dec_id,
            user_id=emp_id,
            resource_identifier="git_repo_push",
            access_level="write",
            status="active",
            external_grant_id=looked.external_grant_reference,
            is_mock=looked.is_mock,
        )
        s.add(grant)
        await OutboxLeaseService(s).complete_claimed_event(
            lease=leases2[0], now=t_reclaim + timedelta(seconds=1)
        )

    async with provisioner_db() as s:
        grants = (
            await s.execute(select(AccessGrant).where(AccessGrant.access_request_id == req_id))
        ).scalars().all()
        assert len(grants) == 1
        assert grants[0].is_mock is True
        assert grants[0].external_grant_id == ext_res.external_grant_reference
