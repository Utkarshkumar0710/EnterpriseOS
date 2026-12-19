"""Isolated PostgreSQL concurrency, security, and crash-recovery tests for ApprovalService."""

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
    AccessRequest,
    ApprovalDecision,
    AuditLog,
    Conversation,
    Department,
    Notification,
    Role,
    User,
    UserDepartment,
    UserRole,
    WorkflowExecution,
)
from app.schemas.access_request import AccessRequestCreateInput
from app.schemas.approval import ApprovalDecisionChoice, ApprovalDecisionCreateRequest
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.security.passwords import hash_initial_password
from app.services.access_execution_service import AccessExecutionService
from app.services.access_request_service import AccessRequestService
from app.services.approval_service import ApprovalService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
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
async def isolated_approval_svc_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create disposable DB at head (0007) and drop after tests."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_5_2_{uuid7().hex[-8:]}"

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


async def _seed_org(factory: async_sessionmaker[AsyncSession]) -> dict[str, uuid.UUID]:
    emp_id, mgr_id, other_mgr_id, adm_id = uuid7(), uuid7(), uuid7(), uuid7()
    dept_id = uuid7()
    r_emp, r_mgr, r_adm = uuid7(), uuid7(), uuid7()
    conv_id, wf_id = uuid7(), uuid7()

    async with factory() as session:
        session.add_all(
            [
                Role(id=r_emp, name="employee", description="Employee"),
                Role(id=r_mgr, name="manager", description="Manager"),
                Role(id=r_adm, name="admin", description="Admin"),
                User(
                    id=mgr_id,
                    employee_code="MGR-5521",
                    email="mgr552@enterpriseos.local",
                    full_name="Direct Manager",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=other_mgr_id,
                    employee_code="MGR-5522",
                    email="othermgr552@enterpriseos.local",
                    full_name="Other Manager",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=adm_id,
                    employee_code="ADM-5523",
                    email="adm552@enterpriseos.local",
                    full_name="Org Admin",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
            ]
        )
        await session.flush()
        session.add(
            User(
                id=emp_id,
                employee_code="EMP-5524",
                email="emp552@enterpriseos.local",
                full_name="Direct Employee",
                password_hash=hash_initial_password(),
                is_active=True,
                must_change_password=False,
                manager_id=mgr_id,
            )
        )
        await session.flush()
        session.add_all(
            [
                UserRole(user_id=emp_id, role_id=r_emp),
                UserRole(user_id=mgr_id, role_id=r_mgr),
                UserRole(user_id=other_mgr_id, role_id=r_mgr),
                UserRole(user_id=adm_id, role_id=r_adm),
                Department(id=dept_id, name="Engineering", code="ENG", head_user_id=mgr_id),
                UserDepartment(user_id=emp_id, department_id=dept_id, is_primary=True),
                Conversation(id=conv_id, user_id=emp_id, title="Access Conv"),
            ]
        )
        await session.flush()
        session.add(
            WorkflowExecution(
                id=wf_id,
                conversation_id=conv_id,
                actor_user_id=emp_id,
                status="awaiting_approval",
                selected_agent="access_request_agent",
                idempotency_key="wf-552-001",
            )
        )
        await session.commit()

    return {
        "emp_id": emp_id,
        "mgr_id": mgr_id,
        "other_mgr_id": other_mgr_id,
        "adm_id": adm_id,
        "wf_id": wf_id,
    }


async def test_approval_lifecycle_security_and_authority_revalidation(
    isolated_approval_svc_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify creation, self-approval block, manager change, OPA deny/503, and admin approval."""
    ids = await _seed_org(isolated_approval_svc_db)
    emp = ActorContext(
        user_id=ids["emp_id"], role_names=frozenset({"employee"}), department_ids=frozenset()
    )
    mgr = ActorContext(
        user_id=ids["mgr_id"], role_names=frozenset({"manager"}), department_ids=frozenset()
    )
    other_mgr = ActorContext(
        user_id=ids["other_mgr_id"],
        role_names=frozenset({"manager"}),
        department_ids=frozenset(),
    )
    adm = ActorContext(
        user_id=ids["adm_id"], role_names=frozenset({"admin"}), department_ids=frozenset()
    )

    async with isolated_approval_svc_db() as session:
        ar_svc = AccessRequestService(session, opa_client=_mock_opa(allow=True))
        created = await ar_svc.create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="github_enterprise",
                requested_access_level="read",
                justification="Need repo read access for sprint work.",
                idempotency_key="req-sec-0001",
            ),
            workflow_execution_id=ids["wf_id"],
        )
        assert created.approval_request_id is not None
        assert created.assigned_approver_id == ids["mgr_id"]
        apr_id = created.approval_request_id

        # Approver notification staged
        notif_cnt = (
            await session.execute(
                select(func.count(Notification.id)).where(
                    Notification.user_id == ids["mgr_id"],
                    Notification.category == "approval",
                )
            )
        ).scalar_one()
        assert notif_cnt == 1

        apr_svc = ApprovalService(session, opa_client=_mock_opa(allow=True))

        # Employee blocked from approval inbox/decisions
        with pytest.raises(AuthorizationError):
            await apr_svc.list_approvals(emp)
        with pytest.raises(AuthorizationError):
            await apr_svc.decide_approval(
                emp,
                apr_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Self approval attempt",
                    idempotency_key="dec-emp-self",
                ),
            )

        # Unauthorized other manager gets 404 on get and 403 on decide
        with pytest.raises(NotFoundError):
            await apr_svc.get_approval(other_mgr, apr_id)
        with pytest.raises(AuthorizationError):
            await apr_svc.decide_approval(
                other_mgr,
                apr_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Cross-team attempt",
                    idempotency_key="dec-other-mgr",
                ),
            )

        # OPA outage fails closed with 503
        apr_outage = ApprovalService(session, opa_client=_mock_opa(outage=True))
        with pytest.raises(ServiceUnavailableError):
            await apr_outage.decide_approval(
                mgr,
                apr_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Approve during OPA outage",
                    idempotency_key="dec-opa-outage",
                ),
            )

        # OPA explicit deny fails closed with 403
        apr_deny = ApprovalService(session, opa_client=_mock_opa(allow=False))
        with pytest.raises(AuthorizationError):
            await apr_deny.decide_approval(
                mgr,
                apr_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Approve during OPA deny",
                    idempotency_key="dec-opa-deny",
                ),
            )

        # Manager authority revoked (reassigned to other_mgr) -> mgr denied & loses visibility
        await session.execute(
            text("UPDATE users SET manager_id = :new_mgr WHERE id = :emp_id"),
            {"new_mgr": ids["other_mgr_id"], "emp_id": ids["emp_id"]},
        )
        await session.execute(
            text("UPDATE departments SET head_user_id = :new_mgr"),
            {"new_mgr": ids["other_mgr_id"]},
        )
        await session.commit()

        old_mgr_inbox = await apr_svc.list_approvals(mgr, status="pending")
        new_mgr_inbox = await apr_svc.list_approvals(other_mgr, status="pending")
        assert old_mgr_inbox.total == 0
        assert new_mgr_inbox.total == 1

        with pytest.raises(AuthorizationError):
            await apr_svc.decide_approval(
                mgr,
                apr_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Stale manager attempt",
                    idempotency_key="dec-stale-mgr",
                ),
            )

        # Non-self Admin can approve and execute mock grant + reconcile workflow
        res = await apr_svc.decide_approval(
            adm,
            apr_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Verified engineering need.",
                idempotency_key="dec-admin-ok-1",
            ),
        )
        assert res.replayed is False
        assert res.approval_request.status == "approved"
        assert res.approval_request.access_request_status == "executed"
        assert res.approval_request.grant is not None
        assert res.approval_request.grant.is_mock is True

        # Idempotent replay returns same result without duplicate grant
        replay = await apr_svc.decide_approval(
            adm,
            apr_id,
            ApprovalDecisionCreateRequest(
                decision=ApprovalDecisionChoice.APPROVED,
                reason="Verified engineering need.",
                idempotency_key="dec-admin-ok-1",
            ),
        )
        assert replay.replayed is True

        wf_status = (
            await session.execute(
                select(WorkflowExecution.status).where(
                    WorkflowExecution.id == ids["wf_id"]
                )
            )
        ).scalar_one()
        assert wf_status == "completed"


async def test_concurrent_approval_race_and_expiry_and_hash_mismatch(
    isolated_approval_svc_db: async_sessionmaker[AsyncSession],
) -> None:
    """Concurrent double-approval yields 1 success + 1 conflict; expiry & hash mismatch blocked."""
    ids = await _seed_org(isolated_approval_svc_db)
    emp = ActorContext(
        user_id=ids["emp_id"], role_names=frozenset({"employee"}), department_ids=frozenset()
    )
    mgr = ActorContext(
        user_id=ids["mgr_id"], role_names=frozenset({"manager"}), department_ids=frozenset()
    )
    adm = ActorContext(
        user_id=ids["adm_id"], role_names=frozenset({"admin"}), department_ids=frozenset()
    )

    async with isolated_approval_svc_db() as session:
        created = await AccessRequestService(
            session, opa_client=_mock_opa(allow=True)
        ).create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="vpn_corporate",
                requested_access_level="read",
                justification="Need VPN for remote access.",
                idempotency_key="req-race-0001",
            ),
        )
        apr_id = created.approval_request_id
        assert apr_id is not None

    async def _attempt(actor: ActorContext, key: str) -> str:
        async with isolated_approval_svc_db() as sess:
            svc = ApprovalService(sess, opa_client=_mock_opa(allow=True))
            try:
                await svc.decide_approval(
                    actor,
                    apr_id,
                    ApprovalDecisionCreateRequest(
                        decision=ApprovalDecisionChoice.APPROVED,
                        reason="Concurrent approval attempt",
                        idempotency_key=key,
                    ),
                )
                return "ok"
            except ConflictError:
                return "conflict"

    outcomes = await asyncio.gather(
        _attempt(mgr, "race-key-mgr-1"),
        _attempt(adm, "race-key-adm-1"),
    )
    assert sorted(outcomes) == ["conflict", "ok"]

    async with isolated_approval_svc_db() as session:
        grant_cnt = (await session.execute(select(func.count(AccessGrant.id)))).scalar_one()
        assert grant_cnt == 1

        # Expiry test
        created_exp = await AccessRequestService(
            session, opa_client=_mock_opa(allow=True)
        ).create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="github_enterprise",
                requested_access_level="read",
                justification="Will expire before decision.",
                idempotency_key="req-exp-0001",
            ),
        )
        past = datetime.now(UTC) - timedelta(hours=1)
        await session.execute(
            text("UPDATE approval_requests SET expires_at = :past WHERE id = :id"),
            {"past": past, "id": created_exp.approval_request_id},
        )
        await session.commit()

        apr_svc = ApprovalService(session, opa_client=_mock_opa(allow=True))
        with pytest.raises(ConflictError):
            await apr_svc.decide_approval(
                mgr,
                created_exp.approval_request_id,  # type: ignore[arg-type]
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Too late",
                    idempotency_key="dec-expired-1",
                ),
            )

        # Parameter hash mismatch test
        created_tamper = await AccessRequestService(
            session, opa_client=_mock_opa(allow=True)
        ).create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="github_enterprise",
                requested_access_level="read",
                justification="Tamper test request.",
                idempotency_key="req-tamper-0001",
            ),
        )
        await session.execute(
            text("UPDATE access_requests SET requested_access_level = 'write' WHERE id = :id"),
            {"id": created_tamper.id},
        )
        await session.commit()

        with pytest.raises(ConflictError):
            await apr_svc.decide_approval(
                mgr,
                created_tamper.approval_request_id,  # type: ignore[arg-type]
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Should reject tampered parameters",
                    idempotency_key="dec-tamper-1",
                ),
            )


async def test_provisioning_failure_and_crash_recovery_reconciliation(
    isolated_approval_svc_db: async_sessionmaker[AsyncSession],
) -> None:
    """Provisioning failure preserves ApprovalDecision; crash reconciliation creates 1 grant."""
    ids = await _seed_org(isolated_approval_svc_db)
    emp = ActorContext(
        user_id=ids["emp_id"], role_names=frozenset({"employee"}), department_ids=frozenset()
    )
    mgr = ActorContext(
        user_id=ids["mgr_id"], role_names=frozenset({"manager"}), department_ids=frozenset()
    )

    class _FailingProvisioner:
        async def provision(
            self,
            *,
            access_request_id: uuid.UUID,
            user_id: uuid.UUID,
            resource_identifier: str,
            access_level: str,
        ) -> str:
            del access_request_id, user_id, resource_identifier, access_level
            raise RuntimeError("Mock external system timeout")

    async with isolated_approval_svc_db() as session:
        created = await AccessRequestService(
            session, opa_client=_mock_opa(allow=True)
        ).create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="aws_sandbox_developer",
                requested_access_level="read",
                justification="Need sandbox for testing.",
                idempotency_key="req-fail-0001",
            ),
            workflow_execution_id=ids["wf_id"],
        )
        apr_id = created.approval_request_id
        assert apr_id is not None

        failing_svc = ApprovalService(
            session,
            opa_client=_mock_opa(allow=True),
            provisioner=_FailingProvisioner(),
        )
        with pytest.raises(ServiceUnavailableError):
            await failing_svc.decide_approval(
                mgr,
                apr_id,
                ApprovalDecisionCreateRequest(
                    decision=ApprovalDecisionChoice.APPROVED,
                    reason="Approved before provisioner failure",
                    idempotency_key="dec-prov-fail-1",
                ),
            )

        # Immutable ApprovalDecision preserved; status is execution_failed
        dec_cnt = (
            await session.execute(select(func.count(ApprovalDecision.id)))
        ).scalar_one()
        assert dec_cnt == 1
        req_status = (
            await session.execute(
                select(AccessRequest.status).where(AccessRequest.id == created.id)
            )
        ).scalar_one()
        assert req_status == "execution_failed"

        # Simulate crash during execution_pending and recover via reconcile_stuck_executions
        past = datetime.now(UTC) - timedelta(minutes=5)
        await session.execute(
            text(
                "UPDATE access_requests SET status = 'execution_pending', decided_at = :past "
                "WHERE id = :id"
            ),
            {"past": past, "id": created.id},
        )
        await session.commit()

        rec_svc = ApprovalService(session, opa_client=_mock_opa(allow=True))
        rec_summary = await rec_svc.reconcile_stuck_executions(stale_after_seconds=60)
        assert rec_summary["reconciled"] == 1

        # Re-running execution on already-granted request creates no duplicate grant
        exec_svc = AccessExecutionService(session, opa_client=_mock_opa(allow=True))
        await exec_svc.execute_approved_request(
            access_request_id=created.id, approver_actor=mgr
        )
        grant_cnt = (await session.execute(select(func.count(AccessGrant.id)))).scalar_one()
        assert grant_cnt == 1

        wf_status = (
            await session.execute(
                select(WorkflowExecution.status).where(
                    WorkflowExecution.id == ids["wf_id"]
                )
            )
        ).scalar_one()
        assert wf_status == "completed"

        audit_actions = set(
            (await session.execute(select(AuditLog.action))).scalars().all()
        )
        assert "access_grant.execution_failed" in audit_actions
        assert "access_grant.created" in audit_actions
        assert "approval.reconciled" in audit_actions


async def test_f01_tx2_opa_503_idempotent_replay_and_expire_sweeper_and_f04_integrity(
    isolated_approval_svc_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify Tx1+Tx2 OPA-503 replay recovery, expire_stale_approvals, concurrent exec, and F-04."""
    ids = await _seed_org(isolated_approval_svc_db)
    emp = ActorContext(
        user_id=ids["emp_id"], role_names=frozenset({"employee"}), department_ids=frozenset()
    )
    mgr = ActorContext(
        user_id=ids["mgr_id"], role_names=frozenset({"manager"}), department_ids=frozenset()
    )

    # OPA client that allows access.create & access.decide, then 503s on first access.execute
    execute_calls = 0

    def _split_opa_handler(req: httpx.Request) -> httpx.Response:
        nonlocal execute_calls
        import json

        body = json.loads(req.content.decode("utf-8"))
        action = body["input"]["action"]
        if action == "access.execute":
            execute_calls += 1
            if execute_calls == 1:
                raise httpx.ConnectError("OPA 503 between Tx1 and Tx2")
        return httpx.Response(
            200,
            json={"result": {"allow": True, "requires_approval": True, "reasons": []}},
        )

    split_opa = OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_split_opa_handler),
    )

    async with isolated_approval_svc_db() as session:
        created = await AccessRequestService(
            session, opa_client=split_opa
        ).create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="github_enterprise",
                requested_access_level="read",
                justification="Test Tx1 commit followed by Tx2 OPA 503.",
                idempotency_key="req-f01-0001",
            ),
            workflow_execution_id=ids["wf_id"],
        )
        apr_id = created.approval_request_id
        assert apr_id is not None

        apr_svc = ApprovalService(session, opa_client=split_opa)
        dec_payload = ApprovalDecisionCreateRequest(
            decision=ApprovalDecisionChoice.APPROVED,
            reason="Approve before Tx2 OPA outage",
            idempotency_key="dec-f01-0001",
        )
        with pytest.raises(ServiceUnavailableError):
            await apr_svc.decide_approval(mgr, apr_id, dec_payload)

        # Tx1 committed 1 decision; 0 grants created
        assert (await session.execute(select(func.count(ApprovalDecision.id)))).scalar_one() == 1
        assert (await session.execute(select(func.count(AccessGrant.id)))).scalar_one() == 0

        # Idempotent retry with SAME key after OPA recovers resumes execution once
        replayed = await apr_svc.decide_approval(mgr, apr_id, dec_payload)
        assert replayed.replayed is True
        assert replayed.approval_request.access_request_status == "executed"
        assert replayed.approval_request.grant is not None
        assert (await session.execute(select(func.count(ApprovalDecision.id)))).scalar_one() == 1
        assert (await session.execute(select(func.count(AccessGrant.id)))).scalar_one() == 1

    # Concurrent execution retries produce only 1 grant
    async with isolated_approval_svc_db() as session:
        c2 = await AccessRequestService(
            session, opa_client=_mock_opa(allow=True)
        ).create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="vpn_corporate",
                requested_access_level="read",
                justification="Concurrent execution test.",
                idempotency_key="req-conc-exec-1",
            ),
        )
        await session.execute(
            text(
                "UPDATE access_requests SET status = 'approved', decided_at = now() "
                "WHERE id = :id"
            ),
            {"id": c2.id},
        )
        await session.execute(
            text(
                "UPDATE approval_requests SET status = 'approved', decided_at = now() "
                "WHERE id = :id"
            ),
            {"id": c2.approval_request_id},
        )
        session.add(
            ApprovalDecision(
                id=uuid7(),
                approval_request_id=c2.approval_request_id,
                actor_user_id=mgr.user_id,
                decision="approved",
                reason="Pre-approved for concurrent exec test",
                parameter_hash=c2.parameter_hash,
                idempotency_key="dec-conc-exec-1",
            )
        )
        await session.commit()

    async def _run_exec() -> None:
        async with isolated_approval_svc_db() as s:
            svc = AccessExecutionService(s, opa_client=_mock_opa(allow=True))
            await svc.execute_approved_request(
                access_request_id=c2.id, approver_actor=mgr
            )

    await asyncio.gather(_run_exec(), _run_exec())
    async with isolated_approval_svc_db() as session:
        assert (
            await session.execute(
                select(func.count(AccessGrant.id)).where(AccessGrant.access_request_id == c2.id)
            )
        ).scalar_one() == 1

        # F-04: Unrelated IntegrityError propagates (not swallowed)
        c3 = await AccessRequestService(
            session, opa_client=_mock_opa(allow=True)
        ).create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="vpn_corporate",
                requested_access_level="read",
                justification="IntegrityError propagation test.",
                idempotency_key="req-int-err-1",
            ),
        )
        await session.execute(
            text(
                "UPDATE access_requests SET status = 'approved', decided_at = now() "
                "WHERE id = :id"
            ),
            {"id": c3.id},
        )
        await session.execute(
            text(
                "UPDATE approval_requests SET status = 'approved', decided_at = now() "
                "WHERE id = :id"
            ),
            {"id": c3.approval_request_id},
        )
        session.add(
            ApprovalDecision(
                id=uuid7(),
                approval_request_id=c3.approval_request_id,
                actor_user_id=mgr.user_id,
                decision="approved",
                reason="For IntegrityError test",
                parameter_hash=c3.parameter_hash,
                idempotency_key="dec-int-err-1",
            )
        )
        await session.commit()

        from sqlalchemy.exc import IntegrityError as SAIntegrityError

        exec_svc = AccessExecutionService(session, opa_client=_mock_opa(allow=True))

        async def _raise_unrelated_integrity(_grant: AccessGrant) -> AccessGrant:
            raise SAIntegrityError("INSERT", {}, Exception("ck_access_grants_access_level_valid"))

        exec_svc._approvals.create_grant = _raise_unrelated_integrity  # type: ignore[method-assign]
        with pytest.raises(SAIntegrityError):
            await exec_svc.execute_approved_request(access_request_id=c3.id, approver_actor=mgr)

        # expire_stale_approvals() batch sweeper test
        c_exp = await AccessRequestService(
            session, opa_client=_mock_opa(allow=True)
        ).create_pending_request(
            emp,
            AccessRequestCreateInput(
                resource_id="vpn_corporate",
                requested_access_level="read",
                justification="Batch expiry test.",
                idempotency_key="req-batch-exp-1",
            ),
            workflow_execution_id=ids["wf_id"],
        )
        past = datetime.now(UTC) - timedelta(hours=2)
        await session.execute(
            text("UPDATE approval_requests SET expires_at = :past WHERE id = :id"),
            {"past": past, "id": c_exp.approval_request_id},
        )
        await session.commit()

        expired_count = await ApprovalService(
            session, opa_client=_mock_opa(allow=True)
        ).expire_stale_approvals()
        assert expired_count == 1
        exp_status = (
            await session.execute(
                select(AccessRequest.status).where(AccessRequest.id == c_exp.id)
            )
        ).scalar_one()
        assert exp_status == "expired"
        assert (
            await session.execute(
                select(func.count(AuditLog.id)).where(AuditLog.action == "approval.expired")
            )
        ).scalar_one() == 1
        assert (
            await session.execute(
                select(func.count(Notification.id)).where(
                    Notification.user_id == emp.user_id,
                    Notification.title == "Access request expired",
                )
            )
        ).scalar_one() == 1
