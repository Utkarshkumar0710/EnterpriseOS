"""Isolated PostgreSQL tests for WorkflowService lifecycle, idempotency, and recovery."""

from __future__ import annotations

import os
import subprocess
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from app.api.v1.assistant import LangGraphWorkflowRunner
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AuditLog,
    Conversation,
    Document,
    DocumentChunk,
    Role,
    SupportTicket,
    ToolExecution,
    User,
    UserRole,
    WorkflowExecution,
)
from app.rag.embeddings import DeterministicOfflineEmbedder
from app.schemas.assistant import AssistantMessageRequest
from app.schemas.ticket import TicketCategory, TicketCreateRequest, TicketPriority, TicketSource
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.security.passwords import hash_initial_password
from app.services.exceptions import ConflictError, NotFoundError
from app.services.ticket_service import TicketService
from app.services.workflow_service import WorkflowService
from app.workflows.checkpointer import open_checkpointer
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


def _allow_opa() -> OPAClient:
    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"result": {"allow": True, "reasons": []}})

    return OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_handler),
    )


@pytest.fixture
async def isolated_wf_db() -> AsyncIterator[dict[str, object]]:
    """Create disposable DB at head (0006) and drop after test."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_3_wf_{uuid7().hex[-8:]}"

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
        yield {"factory": factory, "rt_url": iso_rt_url}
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


async def test_workflow_service_ownership_idempotency_and_persistence(
    isolated_wf_db: dict[str, object],
) -> None:
    """Verify conversation ownership, message persistence, idempotency, and conflict rules."""
    factory = isolated_wf_db["factory"]
    rt_url = str(isolated_wf_db["rt_url"])
    assert isinstance(factory, async_sessionmaker)

    emp_id = uuid7()
    other_id = uuid7()
    role_id = uuid7()
    doc_id = uuid7()
    vg_id = uuid7()
    vec = DeterministicOfflineEmbedder().embed_text("VPN requires MFA token.")

    async with factory() as session:
        session.add_all(
            [
                Role(id=role_id, name="employee", description="Employee"),
                User(
                    id=emp_id,
                    employee_code="EMP-5310",
                    email="wf1@enterpriseos.local",
                    full_name="WF Tester",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=other_id,
                    employee_code="EMP-5311",
                    email="wf2@enterpriseos.local",
                    full_name="Other Tester",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                UserRole(user_id=emp_id, role_id=role_id),
                UserRole(user_id=other_id, role_id=role_id),
                Document(
                    id=doc_id,
                    title="VPN Guide",
                    file_name="vpn.txt",
                    storage_path="test/vpn.txt",
                    mime_type="text/plain",
                    size_bytes=50,
                    sha256="b" * 64,
                    access_level="public",
                    uploaded_by=emp_id,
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
                id=uuid7(),
                document_id=doc_id,
                chunk_index=0,
                page_number=1,
                token_count=6,
                content="VPN requires MFA token.",
                embedding=vec,
            )
        )
        await session.commit()

    emp = ActorContext(
        user_id=emp_id, role_names=frozenset({"employee"}), department_ids=frozenset()
    )
    other = ActorContext(
        user_id=other_id, role_names=frozenset({"employee"}), department_ids=frozenset()
    )
    runner = LangGraphWorkflowRunner(opa_client=_allow_opa())

    async with factory() as session, open_checkpointer(rt_url) as saver:
        svc = WorkflowService(session, checkpointer=saver, runner=runner)
        turn1 = await svc.send_message(
            emp,
            AssistantMessageRequest(
                message="Please create ticket for broken laptop keyboard and screen",
                idempotency_key="wf-msg-idem-0001",
            ),
        )
        assert turn1.status == "completed"
        assert turn1.replayed is False
        assert turn1.selected_agent == "it_support_agent"

        # Duplicate idempotency_key replays without creating a second ticket
        turn1_replay = await svc.send_message(
            emp,
            AssistantMessageRequest(
                message="Please create ticket for broken laptop keyboard and screen",
                idempotency_key="wf-msg-idem-0001",
            ),
        )
        assert turn1_replay.replayed is True
        assert turn1_replay.workflow_execution_id == turn1.workflow_execution_id

        ticket_count = (await session.execute(select(func.count(SupportTicket.id)))).scalar_one()
        assert ticket_count == 1

        # Other user cannot post to emp's conversation or read messages/workflow
        with pytest.raises(NotFoundError):
            await svc.send_message(
                other,
                AssistantMessageRequest(
                    conversation_id=turn1.conversation_id,
                    message="Hijack",
                    idempotency_key="wf-msg-hijack-01",
                ),
            )
        with pytest.raises(NotFoundError):
            await svc.list_conversation_messages(other, turn1.conversation_id)
        with pytest.raises(NotFoundError):
            await svc.get_workflow_status(other, turn1.workflow_execution_id)


async def test_workflow_service_crash_reconciliation_for_ticket_commit(
    isolated_wf_db: dict[str, object],
) -> None:
    """Verify safe reconciliation when TicketService committed but ToolExecution stayed pending."""
    factory = isolated_wf_db["factory"]
    assert isinstance(factory, async_sessionmaker)

    user_id = uuid7()
    conv_id = uuid7()
    stale_wf_id = uuid7()
    stale_ar_wf_id = uuid7()
    stale_time = datetime.now(UTC) - timedelta(minutes=15)
    actor = ActorContext(
        user_id=user_id, role_names=frozenset({"employee"}), department_ids=frozenset()
    )

    async with factory() as session:
        session.add(
            User(
                id=user_id,
                employee_code="EMP-5312",
                email="reconcile@enterpriseos.local",
                full_name="Reconcile Tester",
                password_hash=hash_initial_password(),
                is_active=True,
                must_change_password=False,
            )
        )
        await session.flush()
        session.add(Conversation(id=conv_id, user_id=user_id, title="Crash Conv"))
        await session.flush()

        # Simulate TicketService.create_ticket committing a ticket
        await TicketService(session).create_ticket(
            actor,
            TicketCreateRequest(
                title="Committed before crash",
                description="Ticket was committed before ToolExecution update.",
                category=TicketCategory.SOFTWARE,
                priority=TicketPriority.MEDIUM,
                source=TicketSource.ASSISTANT,
                idempotency_key="crash-ticket-idem-1",
            ),
        )

        # Simulate stale running workflows with pending ToolExecution rows
        session.add_all(
            [
                WorkflowExecution(
                    id=stale_wf_id,
                    conversation_id=conv_id,
                    actor_user_id=user_id,
                    status="running",
                    idempotency_key="stale-wf-1",
                    started_at=stale_time,
                ),
                WorkflowExecution(
                    id=stale_ar_wf_id,
                    conversation_id=conv_id,
                    actor_user_id=user_id,
                    status="running",
                    idempotency_key="stale-wf-2",
                    started_at=stale_time,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                ToolExecution(
                    id=uuid7(),
                    workflow_execution_id=stale_wf_id,
                    agent_name="it_support_agent",
                    tool_name="tickets.create",
                    outcome="pending",
                    idempotency_key="crash-ticket-idem-1",
                ),
                ToolExecution(
                    id=uuid7(),
                    workflow_execution_id=stale_ar_wf_id,
                    agent_name="access_request_agent",
                    tool_name="access.create_request",
                    outcome="pending",
                    idempotency_key="crash-ar-idem-missing",
                ),
            ]
        )
        await session.commit()

    async with factory() as session:
        svc = WorkflowService(session, checkpointer=None)
        result = await svc.reconcile_stale_workflows(stale_after_seconds=300)
        assert result["workflows_reconciled"] == 2
        assert result["tools_succeeded"] == 1
        assert result["tools_failed"] == 1

        # Re-running reconciliation is idempotent
        second = await svc.reconcile_stale_workflows(stale_after_seconds=300)
        assert second["workflows_reconciled"] == 0

        # Duplicate ticket was NOT created
        ticket_count = (await session.execute(select(func.count(SupportTicket.id)))).scalar_one()
        assert ticket_count == 1

        # Reconciled workflow rejects replay with ConflictError
        with pytest.raises(ConflictError):
            await svc.send_message(
                actor,
                AssistantMessageRequest(
                    message="Retry",
                    idempotency_key="stale-wf-1",
                ),
            )

        reconciled_audits = (
            await session.execute(
                select(func.count(AuditLog.id)).where(AuditLog.action == "workflow.reconciled")
            )
        ).scalar_one()
        assert reconciled_audits == 2
