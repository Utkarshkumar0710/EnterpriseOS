"""Comprehensive isolated security & integration tests for ToolGateway (Phase 5.2)."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AccessRequest,
    AuditLog,
    Conversation,
    Department,
    Document,
    DocumentChunk,
    Role,
    SupportTicket,
    TicketComment,
    TicketEvent,
    ToolExecution,
    User,
    UserDepartment,
    UserRole,
    WorkflowExecution,
)
from app.rag.embeddings import DeterministicOfflineEmbedder
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.security.passwords import hash_initial_password
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    ServiceUnavailableError,
    ValidationError,
)
from app.tools.gateway import ToolGateway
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


def _mock_opa(*, allow: bool = True, fail_transport: bool = False) -> OPAClient:
    def _handler(_request: httpx.Request) -> httpx.Response:
        if fail_transport:
            raise httpx.ConnectError("OPA unreachable")
        return httpx.Response(
            200,
            json={
                "result": {
                    "allow": allow,
                    "reasons": [] if allow else ["Denied by test OPA policy."],
                }
            },
        )

    return OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_handler),
    )


@pytest.fixture
async def isolated_gateway_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create an isolated PostgreSQL DB at head and drop it after tests."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_2_gw_{uuid7().hex[-8:]}"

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


async def _seed_actors_and_data(
    factory: async_sessionmaker[AsyncSession],
) -> dict[str, uuid.UUID]:
    emp_id = uuid7()
    mgr_id = uuid7()
    other_emp_id = uuid7()
    it_admin_id = uuid7()
    dept_it_id = uuid7()
    role_emp_id = uuid7()
    role_mgr_id = uuid7()
    role_adm_id = uuid7()
    wf_emp_id = uuid7()
    wf_mgr_id = uuid7()
    wf_other_id = uuid7()
    conv_emp_id = uuid7()
    conv_mgr_id = uuid7()
    conv_other_id = uuid7()
    doc_id = uuid7()
    vg_id = uuid7()
    chunk_id = uuid7()

    embedder = DeterministicOfflineEmbedder()
    vec = embedder.embed_text("VPN access requires MFA token authentication.")

    async with factory() as session:
        session.add_all(
            [
                Role(id=role_emp_id, name="employee", description="Employee"),
                Role(id=role_mgr_id, name="manager", description="Manager"),
                Role(id=role_adm_id, name="admin", description="Admin"),
                Department(id=dept_it_id, name="IT", code="IT"),
                User(
                    id=mgr_id,
                    employee_code="MGR-5201",
                    email="mgr52@enterpriseos.local",
                    full_name="Gateway Manager",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=emp_id,
                    employee_code="EMP-5202",
                    email="emp52@enterpriseos.local",
                    full_name="Gateway Employee",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                    manager_id=mgr_id,
                ),
                User(
                    id=other_emp_id,
                    employee_code="EMP-5203",
                    email="other52@enterpriseos.local",
                    full_name="Other Employee",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=it_admin_id,
                    employee_code="ADM-5204",
                    email="admin52@enterpriseos.local",
                    full_name="Gateway IT Admin",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
            ]
        )
        await session.flush()

        session.add_all(
            [
                UserRole(user_id=mgr_id, role_id=role_mgr_id),
                UserRole(user_id=emp_id, role_id=role_emp_id),
                UserRole(user_id=other_emp_id, role_id=role_emp_id),
                UserRole(user_id=it_admin_id, role_id=role_adm_id),
                UserDepartment(user_id=it_admin_id, department_id=dept_it_id, is_primary=True),
                Conversation(id=conv_emp_id, user_id=emp_id, title="Emp Conv"),
                Conversation(id=conv_mgr_id, user_id=mgr_id, title="Mgr Conv"),
                Conversation(id=conv_other_id, user_id=other_emp_id, title="Other Conv"),
            ]
        )
        await session.flush()

        session.add_all(
            [
                WorkflowExecution(
                    id=wf_emp_id,
                    conversation_id=conv_emp_id,
                    actor_user_id=emp_id,
                    status="running",
                    idempotency_key="wf-emp-5201",
                ),
                WorkflowExecution(
                    id=wf_mgr_id,
                    conversation_id=conv_mgr_id,
                    actor_user_id=mgr_id,
                    status="running",
                    idempotency_key="wf-mgr-5201",
                ),
                WorkflowExecution(
                    id=wf_other_id,
                    conversation_id=conv_other_id,
                    actor_user_id=other_emp_id,
                    status="running",
                    idempotency_key="wf-other-5201",
                ),
                Document(
                    id=doc_id,
                    title="VPN Security Policy",
                    file_name="vpn_policy.txt",
                    storage_path="test/vpn_policy.txt",
                    mime_type="text/plain",
                    size_bytes=120,
                    sha256="a" * 64,
                    access_level="public",
                    uploaded_by=it_admin_id,
                    status="ready",
                    version=1,
                    version_group_id=vg_id,
                    is_latest=True,
                ),
            ]
        )
        await session.flush()
        session.add(
            DocumentChunk(
                id=chunk_id,
                document_id=doc_id,
                chunk_index=0,
                page_number=1,
                token_count=8,
                content="VPN access requires MFA token authentication.",
                embedding=vec,
            )
        )
        await session.commit()

    return {
        "emp_id": emp_id,
        "mgr_id": mgr_id,
        "other_emp_id": other_emp_id,
        "it_admin_id": it_admin_id,
        "wf_emp_id": wf_emp_id,
        "wf_mgr_id": wf_mgr_id,
        "wf_other_id": wf_other_id,
        "doc_id": doc_id,
    }


async def test_gateway_allowlists_forged_identity_and_opa_failures(
    isolated_gateway_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify allowlist enforcement, forged identity rejection, OPA deny (403) & outage (503)."""
    ids = await _seed_actors_and_data(isolated_gateway_db)
    emp = ActorContext(
        user_id=ids["emp_id"],
        role_names=frozenset({"employee"}),
        department_ids=frozenset(),
    )

    async with isolated_gateway_db() as session:
        gw_allow = ToolGateway(session, opa_client=_mock_opa(allow=True))

        # 1. Cross-agent tool invocation rejected
        with pytest.raises(AuthorizationError):
            await gw_allow.execute(
                actor=emp,
                workflow_execution_id=ids["wf_emp_id"],
                agent_name="knowledge_agent",
                tool_name="tickets.create",
                arguments={
                    "title": "Laptop broken",
                    "description": "Screen does not power on.",
                    "category": "hardware",
                },
                idempotency_key="gw-allowlist-001",
            )

        # 2. Forbidden approval/grant tools rejected
        for forbidden_tool in ("access.grant", "access.approve"):
            with pytest.raises(AuthorizationError):
                await gw_allow.execute(
                    actor=emp,
                    workflow_execution_id=ids["wf_emp_id"],
                    agent_name="access_request_agent",
                    tool_name=forbidden_tool,
                    arguments={},
                    idempotency_key=f"gw-forbid-{forbidden_tool}",
                )

        # 3. Forged identity fields rejected
        for forged_key in ("user_id", "roles", "role_names", "department_ids", "requester_user_id"):
            with pytest.raises(AuthorizationError):
                await gw_allow.execute(
                    actor=emp,
                    workflow_execution_id=ids["wf_emp_id"],
                    agent_name="knowledge_agent",
                    tool_name="knowledge.query",
                    arguments={"query": "VPN policy", forged_key: str(uuid7())},
                    idempotency_key=f"gw-forged-{forged_key}",
                )

        # 4. Invalid input rejected
        with pytest.raises(ValidationError):
            await gw_allow.execute(
                actor=emp,
                workflow_execution_id=ids["wf_emp_id"],
                agent_name="knowledge_agent",
                tool_name="knowledge.query",
                arguments={"query": "x"},
                idempotency_key="gw-invalid-input-001",
            )

        # 5. OPA explicit denial blocks execution and records denied audit/tool_execution
        gw_deny = ToolGateway(session, opa_client=_mock_opa(allow=False))
        with pytest.raises(AuthorizationError) as deny_exc:
            await gw_deny.execute(
                actor=emp,
                workflow_execution_id=ids["wf_emp_id"],
                agent_name="it_support_agent",
                tool_name="tickets.create",
                arguments={
                    "title": "Blocked ticket",
                    "description": "Should not be created when OPA denies.",
                    "category": "software",
                },
                idempotency_key="gw-opa-deny-001",
            )
        assert deny_exc.value.status_code == 403

        # 6. OPA outage fails closed with 503
        gw_outage = ToolGateway(session, opa_client=_mock_opa(fail_transport=True))
        with pytest.raises(ServiceUnavailableError) as outage_exc:
            await gw_outage.execute(
                actor=emp,
                workflow_execution_id=ids["wf_emp_id"],
                agent_name="knowledge_agent",
                tool_name="knowledge.query",
                arguments={"query": "VPN MFA policy"},
                idempotency_key="gw-opa-outage-001",
            )
        assert outage_exc.value.status_code == 503

        ticket_count = (
            await session.execute(select(func.count(SupportTicket.id)))
        ).scalar_one()
        assert ticket_count == 0

        denied_tools = (
            await session.execute(
                select(func.count(ToolExecution.id)).where(ToolExecution.outcome == "denied")
            )
        ).scalar_one()
        assert denied_tools == 2

        denied_audits = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.category == "tool",
                    AuditLog.outcome == "denied",
                )
            )
        ).scalar_one()
        assert denied_audits == 2


async def test_gateway_end_to_end_tools_idempotency_and_rbac_isolation(
    isolated_gateway_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify live service execution, idempotency replay, manager visibility, and hidden notes."""
    ids = await _seed_actors_and_data(isolated_gateway_db)
    emp = ActorContext(
        user_id=ids["emp_id"],
        role_names=frozenset({"employee"}),
        department_ids=frozenset(),
    )
    mgr = ActorContext(
        user_id=ids["mgr_id"],
        role_names=frozenset({"manager"}),
        department_ids=frozenset(),
    )
    other_emp = ActorContext(
        user_id=ids["other_emp_id"],
        role_names=frozenset({"employee"}),
        department_ids=frozenset(),
    )

    async with isolated_gateway_db() as session:
        gw = ToolGateway(session, opa_client=_mock_opa(allow=True))

        # 1. knowledge.query
        kb_res = await gw.execute(
            actor=emp,
            workflow_execution_id=ids["wf_emp_id"],
            agent_name="knowledge_agent",
            tool_name="knowledge.query",
            arguments={"query": "VPN access MFA token"},
            idempotency_key="gw-kb-0001",
        )
        assert kb_res.replayed is False
        assert kb_res.latency_ms >= 0.0
        assert "citations" in kb_res.output

        # 2. tickets.create + idempotency replay
        create_args = {
            "title": "Cannot connect to corporate VPN",
            "description": "VPN client returns authentication timeout on login.",
            "category": "network",
            "priority": "high",
        }
        t_first = await gw.execute(
            actor=emp,
            workflow_execution_id=ids["wf_emp_id"],
            agent_name="it_support_agent",
            tool_name="tickets.create",
            arguments=create_args,
            idempotency_key="gw-ticket-create-0001",
        )
        t_replay = await gw.execute(
            actor=emp,
            workflow_execution_id=ids["wf_emp_id"],
            agent_name="it_support_agent",
            tool_name="tickets.create",
            arguments=create_args,
            idempotency_key="gw-ticket-create-0001",
        )
        assert t_first.replayed is False
        assert t_replay.replayed is True
        assert t_first.output["id"] == t_replay.output["id"]
        ticket_id = uuid.UUID(t_first.output["id"])

        ticket_count = (
            await session.execute(select(func.count(SupportTicket.id)))
        ).scalar_one()
        assert ticket_count == 1

        # Add an internal IT admin comment + internal event directly to test isolation
        session.add(
            TicketComment(
                id=uuid7(),
                ticket_id=ticket_id,
                author_id=ids["it_admin_id"],
                body="INTERNAL_SECRET_DIAGNOSTIC",
                is_internal=True,
            )
        )
        session.add(
            TicketEvent(
                id=uuid7(),
                ticket_id=ticket_id,
                actor_id=ids["it_admin_id"],
                event_type="commented",
                to_value="internal",
            )
        )
        await session.commit()

        # 3. Other employee cannot read emp's ticket (service-level RBAC enforced + audited failure)
        with pytest.raises(AuthorizationError):
            await gw.execute(
                actor=other_emp,
                workflow_execution_id=ids["wf_other_id"],
                agent_name="it_support_agent",
                tool_name="tickets.get_own",
                arguments={"ticket_id": str(ticket_id)},
                idempotency_key="gw-other-get-0001",
            )

        # 4. Failed idempotency key cannot be re-executed
        with pytest.raises(ConflictError):
            await gw.execute(
                actor=other_emp,
                workflow_execution_id=ids["wf_other_id"],
                agent_name="it_support_agent",
                tool_name="tickets.get_own",
                arguments={"ticket_id": str(ticket_id)},
                idempotency_key="gw-other-get-0001",
            )

        # 5. Manager CAN list and view direct report's ticket, but internal notes/events are hidden
        mgr_list = await gw.execute(
            actor=mgr,
            workflow_execution_id=ids["wf_mgr_id"],
            agent_name="it_support_agent",
            tool_name="tickets.list_own",
            arguments={"limit": 10, "offset": 0},
            idempotency_key="gw-mgr-list-0001",
        )
        assert mgr_list.output["total"] == 1

        mgr_detail = await gw.execute(
            actor=mgr,
            workflow_execution_id=ids["wf_mgr_id"],
            agent_name="it_support_agent",
            tool_name="tickets.get_own",
            arguments={"ticket_id": str(ticket_id)},
            idempotency_key="gw-mgr-get-0001",
        )
        assert mgr_detail.output["comments"] == []
        assert all(ev["to_value"] != "internal" for ev in mgr_detail.output["events"])

        # 6. access.list_resources & access.create_request + idempotency
        res_list = await gw.execute(
            actor=emp,
            workflow_execution_id=ids["wf_emp_id"],
            agent_name="access_request_agent",
            tool_name="access.list_resources",
            arguments={},
            idempotency_key="gw-ar-list-0001",
        )
        assert res_list.output["total"] >= 3

        ar_args = {
            "resource_id": "vpn_corporate",
            "requested_access_level": "read",
            "justification": "Need VPN access to work remotely next week.",
        }
        ar_first = await gw.execute(
            actor=emp,
            workflow_execution_id=ids["wf_emp_id"],
            agent_name="access_request_agent",
            tool_name="access.create_request",
            arguments=ar_args,
            idempotency_key="gw-ar-create-0001",
        )
        ar_replay = await gw.execute(
            actor=emp,
            workflow_execution_id=ids["wf_emp_id"],
            agent_name="access_request_agent",
            tool_name="access.create_request",
            arguments=ar_args,
            idempotency_key="gw-ar-create-0001",
        )
        assert ar_first.output["id"] == ar_replay.output["id"]
        assert ar_first.output["status"] == "pending"

        ar_count = (
            await session.execute(select(func.count(AccessRequest.id)))
        ).scalar_one()
        assert ar_count == 1

        # Verify success & failure audit logs recorded
        success_audits = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.category == "tool",
                    AuditLog.outcome == "success",
                )
            )
        ).scalar_one()
        assert success_audits >= 6

        failure_audits = (
            await session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.category == "tool",
                    AuditLog.outcome == "failure",
                )
            )
        ).scalar_one()
        assert failure_audits == 1
