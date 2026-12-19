"""Tests for Phase 7.2.1 dedicated provisioning worker entrypoint and graceful shutdown."""

from __future__ import annotations

import asyncio
import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AccessGrant,
    AccessProvisioningOutbox,
    AccessRequest,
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
from app.services.provisioner import (
    DeprovisionResult,
    OfflineMockAccessProvisioner,
    ProvisioningRequest,
    ProvisioningResult,
)
from app.services.provisioning_worker_service import WorkerBatchSummary
from app.workers.provisioning import ProvisioningWorkerRunner, WorkerDisabledError, main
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


def _worker_settings(
    *,
    enabled: bool = True,
    grace_seconds: float = 25.0,
    poll_seconds: float = 0.5,
    error_backoff: float = 0.5,
) -> Settings:
    base = get_settings()
    return Settings.model_construct(
        **{
            **base.model_dump(),
            "provisioning_worker_enabled": enabled,
            "provisioning_worker_shutdown_grace_seconds": grace_seconds,
            "provisioning_worker_poll_interval_seconds": poll_seconds,
            "provisioning_worker_error_backoff_seconds": error_backoff,
            "provisioning_worker_batch_size": 5,
        }
    )


@pytest.fixture
async def entrypoint_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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


async def _enqueue_approved_request(
    session_factory: async_sessionmaker[AsyncSession],
) -> uuid.UUID:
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

        dept = Department(
            id=uuid7(), code=f"W-{suffix[:6]}", name=f"WDept {suffix}", is_active=True
        )
        mgr = User(
            id=uuid7(),
            email=f"wmgr.{suffix}@enterpriseos.local",
            full_name="Entrypoint Manager",
            employee_code=f"EM-{suffix[:6]}",
            password_hash=pw_hash,
            is_active=True,
        )
        s.add_all([dept, mgr])
        await s.flush()

        emp = User(
            id=uuid7(),
            email=f"wemp.{suffix}@enterpriseos.local",
            full_name="Entrypoint Employee",
            employee_code=f"EE-{suffix[:6]}",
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
                justification="Worker entrypoint test request.",
                idempotency_key=f"req-{suffix}",
            ),
        )
        assert created.approval_request_id is not None
        req_id, apr_id = created.id, created.approval_request_id

    async with session_factory() as s:
        await ApprovalService(s, opa_client=_mock_opa()).decide_approval(
            mgr_ctx,
            apr_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Approved for worker entrypoint test.",
                idempotency_key=f"dec-{suffix}",
            ),
            enqueue_only=True,
        )
    return req_id


@pytest.mark.asyncio
async def test_disabled_worker_refuses_startup_and_disposes_resources() -> None:
    """Default provisioning_worker_enabled=False must refuse startup and clean up."""
    assert get_settings().provisioning_worker_enabled is False
    disposed = AsyncMock()
    runner = ProvisioningWorkerRunner(
        settings=_worker_settings(enabled=False),
        session_factory=MagicMock(),
        dispose_fn=disposed,
    )
    with pytest.raises(WorkerDisabledError):
        await runner.run()
    disposed.assert_awaited_once()


def test_main_cli_refuses_startup_when_disabled() -> None:
    """CLI main() must refuse startup with exit code 1 when disabled."""
    assert main() == 1


@pytest.mark.asyncio
async def test_successful_startup_single_cycle_and_db_disposal(
    entrypoint_db: async_sessionmaker[AsyncSession],
) -> None:
    """Worker starts, executes one polling cycle, provisions mock grant, and disposes pool."""
    req_id = await _enqueue_approved_request(entrypoint_db)
    disposed = AsyncMock()
    runner = ProvisioningWorkerRunner(
        settings=_worker_settings(enabled=True, poll_seconds=0.5),
        session_factory=entrypoint_db,
        opa_client=_mock_opa(),
        provisioner=OfflineMockAccessProvisioner(),
        dispose_fn=disposed,
        max_cycles=1,
    )
    exit_code = await runner.run()
    assert exit_code == 0
    disposed.assert_awaited_once()

    async with entrypoint_db() as s:
        grant = (
            await s.execute(select(AccessGrant).where(AccessGrant.access_request_id == req_id))
        ).scalar_one()
        assert grant.is_mock is True
        req_row = (
            await s.execute(select(AccessRequest).where(AccessRequest.id == req_id))
        ).scalar_one()
        assert req_row.status == "executed"


@pytest.mark.asyncio
async def test_no_overlapping_batches_and_graceful_shutdown_drain(
    entrypoint_db: async_sessionmaker[AsyncSession],
) -> None:
    """Shutdown signal stops new claims while letting in-flight batch finish within grace."""
    req1_id = await _enqueue_approved_request(entrypoint_db)
    req2_id = await _enqueue_approved_request(entrypoint_db)

    started_event = asyncio.Event()
    inner_prov = OfflineMockAccessProvisioner()

    class _SlowProvisioner:
        async def provision(
            self, request: ProvisioningRequest, idempotency_key: str
        ) -> ProvisioningResult:
            started_event.set()
            await asyncio.sleep(0.15)
            return await inner_prov.provision(request, idempotency_key)

        async def lookup_existing_grant(self, idempotency_key: str) -> ProvisioningResult | None:
            return await inner_prov.lookup_existing_grant(idempotency_key)

        async def deprovision(
            self, external_grant_reference: str, idempotency_key: str
        ) -> DeprovisionResult:
            return await inner_prov.deprovision(external_grant_reference, idempotency_key)

    settings = Settings.model_construct(
        **{
            **_worker_settings(enabled=True, grace_seconds=5.0).model_dump(),
            "provisioning_worker_batch_size": 1,
        }
    )
    disposed = AsyncMock()
    runner = ProvisioningWorkerRunner(
        settings=settings,
        session_factory=entrypoint_db,
        opa_client=_mock_opa(),
        provisioner=_SlowProvisioner(),
        dispose_fn=disposed,
    )

    # Guard against overlapping batch execution
    async with runner._batch_lock:
        with pytest.raises(RuntimeError, match="Overlapping"):
            await runner._execute_one_batch()

    run_task = asyncio.create_task(runner.run())
    await asyncio.wait_for(started_event.wait(), timeout=5.0)
    runner.request_shutdown("SIGTERM")
    assert await run_task == 0
    disposed.assert_awaited_once()

    # Exactly 1 item finished in-flight; 2nd item was NOT claimed after shutdown
    async with entrypoint_db() as s:
        grants = (await s.execute(select(AccessGrant))).scalars().all()
        assert len(grants) == 1
        assert grants[0].access_request_id in (req1_id, req2_id)


@pytest.mark.asyncio
async def test_shutdown_timeout_leaves_lease_for_safe_reclaim(
    entrypoint_db: async_sessionmaker[AsyncSession],
) -> None:
    """When grace expires, worker cancels locally and second worker reclaims after lease."""
    req_id = await _enqueue_approved_request(entrypoint_db)
    started_event = asyncio.Event()
    inner_prov = OfflineMockAccessProvisioner()

    class _HungProvisioner:
        async def provision(
            self, request: ProvisioningRequest, idempotency_key: str
        ) -> ProvisioningResult:
            started_event.set()
            await asyncio.sleep(5.0)
            return await inner_prov.provision(request, idempotency_key)

        async def lookup_existing_grant(self, idempotency_key: str) -> ProvisioningResult | None:
            return await inner_prov.lookup_existing_grant(idempotency_key)

        async def deprovision(
            self, external_grant_reference: str, idempotency_key: str
        ) -> DeprovisionResult:
            return await inner_prov.deprovision(external_grant_reference, idempotency_key)

    runner1 = ProvisioningWorkerRunner(
        settings=_worker_settings(enabled=True, grace_seconds=0.05),
        session_factory=entrypoint_db,
        opa_client=_mock_opa(),
        provisioner=_HungProvisioner(),
        dispose_fn=AsyncMock(),
    )
    t1 = asyncio.create_task(runner1.run())
    await asyncio.wait_for(started_event.wait(), timeout=5.0)
    runner1.request_shutdown("SIGINT")
    assert await t1 == 0

    # Outbox remains in 'processing' with fencing_token=1; force lease expiry to simulate 60s
    async with entrypoint_db() as s:
        ob = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req_id
                )
            )
        ).scalar_one()
        assert ob.status == "processing"
        assert ob.fencing_token == 1
        ob.lease_expires_at = datetime.now(UTC) - timedelta(seconds=5)
        await s.commit()

    # Second worker reclaims and completes cleanly
    runner2 = ProvisioningWorkerRunner(
        settings=_worker_settings(enabled=True),
        session_factory=entrypoint_db,
        opa_client=_mock_opa(),
        provisioner=inner_prov,
        dispose_fn=AsyncMock(),
        max_cycles=1,
    )
    assert await runner2.run() == 0
    async with entrypoint_db() as s:
        ob2 = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req_id
                )
            )
        ).scalar_one()
        assert ob2.status == "completed"
        assert ob2.fencing_token == 2


@pytest.mark.asyncio
async def test_startup_failure_and_transient_error_backoff() -> None:
    """Startup DB failure disposes resources; transient errors back off without crashing."""
    disposed_fail = AsyncMock()
    failing_sf = MagicMock()
    failing_session = AsyncMock()
    failing_session.execute.side_effect = RuntimeError("DB down on startup")
    failing_sf.return_value.__aenter__ = AsyncMock(return_value=failing_session)
    failing_sf.return_value.__aexit__ = AsyncMock(return_value=None)

    runner_fail = ProvisioningWorkerRunner(
        settings=_worker_settings(enabled=True),
        session_factory=failing_sf,
        dispose_fn=disposed_fail,
    )
    with pytest.raises(RuntimeError, match="DB down on startup"):
        await runner_fail.run()
    disposed_fail.assert_awaited_once()

    # Transient cycle error backs off and recovers on cycle 2
    ok_sf = MagicMock()
    ok_session = AsyncMock()
    ok_sf.return_value.__aenter__ = AsyncMock(return_value=ok_session)
    ok_sf.return_value.__aexit__ = AsyncMock(return_value=None)
    disposed_ok = AsyncMock()

    runner_rec = ProvisioningWorkerRunner(
        settings=_worker_settings(enabled=True, error_backoff=0.02, poll_seconds=0.01),
        session_factory=ok_sf,
        dispose_fn=disposed_ok,
        max_cycles=2,
    )
    with patch.object(
        runner_rec,
        "_execute_one_batch",
        new=AsyncMock(
            side_effect=[RuntimeError("Transient OPA/DB hiccup"), WorkerBatchSummary(claimed=0)]
        ),
    ):
        assert await runner_rec.run() == 0
    disposed_ok.assert_awaited_once()
