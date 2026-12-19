"""Tests for Phase 7.2.2.1 approval-to-worker wiring, /health/ready, and lifespan."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.main import _check_opa_ready, create_app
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
from app.services.provisioner import OfflineMockAccessProvisioner
from app.workers.provisioning import ProvisioningWorkerRunner
from httpx import ASGITransport, AsyncClient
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


def _worker_settings(*, enabled: bool) -> Settings:
    base = get_settings()
    return Settings.model_construct(
        **{
            **base.model_dump(),
            "provisioning_worker_enabled": enabled,
            "provisioning_worker_poll_interval_seconds": 0.5,
            "provisioning_worker_batch_size": 5,
            "provisioning_worker_shutdown_grace_seconds": 25.0,
            "provisioning_worker_error_backoff_seconds": 0.5,
        }
    )


@pytest.fixture
async def int_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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


async def _seed_pending(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[ActorContext, uuid.UUID, uuid.UUID]:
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
            id=uuid7(), code=f"I-{suffix[:6]}", name=f"IDept {suffix}", is_active=True
        )
        mgr = User(
            id=uuid7(),
            email=f"imgr.{suffix}@enterpriseos.local",
            full_name="Int Manager",
            employee_code=f"IM-{suffix[:6]}",
            password_hash=pw_hash,
            is_active=True,
        )
        s.add_all([dept, mgr])
        await s.flush()

        emp = User(
            id=uuid7(),
            email=f"iemp.{suffix}@enterpriseos.local",
            full_name="Int Employee",
            employee_code=f"IE-{suffix[:6]}",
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
                justification="Integration wiring test.",
                idempotency_key=f"req-{suffix}",
            ),
        )
        assert created.approval_request_id is not None
        return mgr_ctx, created.id, created.approval_request_id


@pytest.mark.asyncio
async def test_enqueue_only_derives_from_worker_enabled_and_supports_overrides(
    int_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify H-01: disabled->sync, enabled->outbox-only->worker, plus overrides & replay."""
    # 1. Default disabled (provisioning_worker_enabled=False) -> synchronous mock path
    mgr1, req1_id, apr1_id = await _seed_pending(int_db)
    dec1_key = f"dec1-{uuid.uuid4().hex[:8]}"
    async with int_db() as s:
        svc1 = ApprovalService(
            s, opa_client=_mock_opa(), settings=_worker_settings(enabled=False)
        )
        res1 = await svc1.decide_approval(
            mgr1,
            apr1_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Disabled worker synchronous test.",
                idempotency_key=dec1_key,
            ),
        )
        assert res1.approval_request.access_request_status == "executed"
        assert res1.approval_request.grant is not None
        assert res1.approval_request.grant.is_mock is True
        ob1 = (
            await s.execute(
                select(AccessProvisioningOutbox).where(
                    AccessProvisioningOutbox.access_request_id == req1_id
                )
            )
        ).scalar_one()
        assert ob1.status == "completed"

    # 2. Worker enabled (provisioning_worker_enabled=True) -> outbox-only, no sync provisioner
    mgr2, req2_id, apr2_id = await _seed_pending(int_db)
    dec2_key = f"dec2-{uuid.uuid4().hex[:8]}"
    sync_prov_sentinel = MagicMock()
    async with int_db() as s:
        svc2 = ApprovalService(
            s,
            opa_client=_mock_opa(),
            provisioner=sync_prov_sentinel,
            settings=_worker_settings(enabled=True),
        )
        res2 = await svc2.decide_approval(
            mgr2,
            apr2_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Enabled worker async enqueue test.",
                idempotency_key=dec2_key,
            ),
        )
        assert res2.approval_request.access_request_status == "approved"
        assert res2.approval_request.grant is None
        sync_prov_sentinel.provision.assert_not_called()

        # Idempotent replay under worker enabled also skips synchronous execution
        replay2 = await svc2.decide_approval(
            mgr2,
            apr2_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Enabled worker async enqueue test.",
                idempotency_key=dec2_key,
            ),
        )
        assert replay2.replayed is True
        assert replay2.approval_request.grant is None
        sync_prov_sentinel.provision.assert_not_called()

    # Worker drains req2_id cleanly
    runner = ProvisioningWorkerRunner(
        settings=_worker_settings(enabled=True),
        session_factory=int_db,
        opa_client=_mock_opa(),
        provisioner=OfflineMockAccessProvisioner(),
        dispose_fn=AsyncMock(),
        max_cycles=1,
    )
    assert await runner.run() == 0
    async with int_db() as s:
        grants2 = (
            await s.execute(select(AccessGrant).where(AccessGrant.access_request_id == req2_id))
        ).scalars().all()
        assert len(grants2) == 1
        assert (
            await s.execute(select(AccessRequest).where(AccessRequest.id == req2_id))
        ).scalar_one().status == "executed"

    # 3. Explicit overrides: enqueue_only=True when disabled, enqueue_only=False when enabled
    mgr3, _, apr3_id = await _seed_pending(int_db)
    async with int_db() as s:
        svc3 = ApprovalService(
            s, opa_client=_mock_opa(), settings=_worker_settings(enabled=False)
        )
        res3 = await svc3.decide_approval(
            mgr3,
            apr3_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Explicit enqueue_only=True override.",
                idempotency_key=f"dec3-{uuid.uuid4().hex[:8]}",
            ),
            enqueue_only=True,
        )
        assert res3.approval_request.grant is None

    mgr4, _, apr4_id = await _seed_pending(int_db)
    async with int_db() as s:
        svc4 = ApprovalService(
            s, opa_client=_mock_opa(), settings=_worker_settings(enabled=True)
        )
        res4 = await svc4.decide_approval(
            mgr4,
            apr4_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Explicit enqueue_only=False override.",
                idempotency_key=f"dec4-{uuid.uuid4().hex[:8]}",
            ),
            enqueue_only=False,
        )
        assert res4.approval_request.grant is not None


@pytest.mark.asyncio
async def test_api_readiness_liveness_and_shutdown_disposal() -> None:
    """Verify /health/ready, /health/live independence, sanitized 503s, and shutdown."""
    app = create_app(_worker_settings(enabled=False))
    transport = ASGITransport(app=app)

    # 1. All healthy -> 200 ready
    with (
        patch("app.main._check_db_ready", new=AsyncMock(return_value="ok")),
        patch("app.main._check_redis_ready", new=AsyncMock(return_value="ok")),
        patch("app.main._check_opa_ready", new=AsyncMock(return_value="ok")),
    ):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/v1/health/ready")
            assert r.status_code == 200
            assert r.json() == {
                "status": "ready",
                "checks": {"database": "ok", "redis": "ok", "opa": "ok"},
            }

    # 2. Dependency outage -> /health/ready returns sanitized 503 while /health/live stays 200
    for failing_checks in (
        ("unavailable", "ok", "ok"),
        ("ok", "unavailable", "ok"),
        ("ok", "ok", "unavailable"),
    ):
        with (
            patch("app.main._check_db_ready", new=AsyncMock(return_value=failing_checks[0])),
            patch("app.main._check_redis_ready", new=AsyncMock(return_value=failing_checks[1])),
            patch("app.main._check_opa_ready", new=AsyncMock(return_value=failing_checks[2])),
        ):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r_ready = await client.get("/api/v1/health/ready")
                r_live = await client.get("/api/v1/health/live")
                assert r_ready.status_code == 503
                body = r_ready.json()
                assert body["status"] == "not_ready"
                assert "postgresql" not in str(body).lower()
                assert "password" not in str(body).lower()
                assert r_live.status_code == 200

    # 3. Draining / shutting down -> /health/ready returns 503 immediately
    app.state.is_shutting_down = True
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_drain = await client.get("/api/v1/health/ready")
        assert r_drain.status_code == 503
        assert r_drain.json() == {"status": "not_ready", "checks": {"shutdown": "draining"}}

    # 4. OPA readiness helper handles timeout, non-200, and malformed JSON safely
    for handler in (
        lambda _r: httpx.Response(503, text="down"),
        lambda _r: httpx.Response(200, content=b"not-json"),
        lambda _r: (_ for _ in ()).throw(httpx.ReadTimeout("timeout")),
    ):
        with patch(
            "app.main.httpx.AsyncClient",
            return_value=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        ):
            assert await _check_opa_ready("http://opa.test:8181", 100) == "unavailable"

    # 5. Lifespan shutdown sets is_shutting_down=True and always calls dispose_engine()
    app2 = create_app(_worker_settings(enabled=False))
    mock_dispose = AsyncMock()
    with (
        patch("app.main.init_redis_for_app", new=AsyncMock()),
        patch(
            "app.main.init_checkpointer_for_app",
            new=AsyncMock(side_effect=RuntimeError("checkpointer failed")),
        ),
        patch("app.main.close_checkpointer_for_app", new=AsyncMock()),
        patch("app.main.close_redis_for_app", new=AsyncMock()),
        patch("app.main.dispose_engine", new=mock_dispose),
        pytest.raises(RuntimeError, match="checkpointer failed"),
    ):
        async with app2.router.lifespan_context(app2):
            pass
    assert app2.state.is_shutting_down is True
    mock_dispose.assert_awaited_once()
