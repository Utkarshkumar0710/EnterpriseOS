"""Isolated database, migration, and repository tests for Phase 5.1 workflow foundation."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AccessRequest,
    Conversation,
    Message,
    ToolExecution,
    User,
    WorkflowExecution,
)
from app.repositories import (
    AccessRequestRepository,
    ConversationRepository,
    WorkflowRepository,
)
from app.security.passwords import hash_initial_password
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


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
        raise RuntimeError(
            f"Alembic {' '.join(args)} failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}"
        )


@pytest.fixture
async def isolated_workflow_db() -> AsyncIterator[dict[str, object]]:
    """Create a disposable PostgreSQL DB, verify up/down/up for 0005, and drop it."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_1_{uuid7().hex[-8:]}"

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

    _run_alembic(iso_mig_url, "upgrade", "head")
    _run_alembic(iso_mig_url, "downgrade", "0004_knowledge")

    mig_engine = create_db_engine(iso_mig_url)
    async with mig_engine.connect() as conn:
        tables_after_down = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
            )
        ).scalars().all()
        for tbl in (
            "conversations",
            "messages",
            "workflow_executions",
            "tool_executions",
            "access_requests",
        ):
            assert tbl not in tables_after_down
        # Phase 2, 3, and 4 tables preserved
        for kept in ("users", "audit_logs", "support_tickets", "ticket_events", "documents"):
            assert kept in tables_after_down

    _run_alembic(iso_mig_url, "upgrade", "head")

    rt_engine = create_db_engine(iso_rt_url)
    factory = async_sessionmaker(
        bind=rt_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )

    try:
        yield {
            "mig_engine": mig_engine,
            "rt_engine": rt_engine,
            "factory": factory,
            "db_name": db_name,
        }
    finally:
        await rt_engine.dispose()
        await mig_engine.dispose()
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


@pytest.mark.asyncio
async def test_workflow_schema_indexes_and_runtime_permissions(
    isolated_workflow_db: dict[str, object],
) -> None:
    """Verify 0005 tables, constraints, indexes, runtime grants, and append-only tables."""
    rt_engine = isolated_workflow_db["rt_engine"]
    async with rt_engine.connect() as conn:  # type: ignore[attr-defined]
        tables = set(
            (
                await conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                )
            )
            .scalars()
            .all()
        )
        assert {
            "conversations",
            "messages",
            "workflow_executions",
            "tool_executions",
            "access_requests",
        }.issubset(tables)

        indexes = set(
            (
                await conn.execute(
                    text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
                )
            )
            .scalars()
            .all()
        )
        assert {
            "ix_conversations_user_updated",
            "ix_messages_conversation_created",
            "ix_workflow_executions_conversation_started",
            "ix_workflow_executions_actor_status",
            "uq_workflow_executions_actor_idempotency",
            "ix_tool_executions_workflow_created",
            "ix_tool_executions_tool_outcome",
            "uq_tool_executions_workflow_idempotency",
            "ix_access_requests_requester_status",
            "uq_access_requests_requester_idempotency",
        }.issubset(indexes)

        privs = (
            await conn.execute(
                text(
                    "SELECT table_name, string_agg(privilege_type, ',' ORDER BY privilege_type) "
                    "FROM information_schema.table_privileges "
                    "WHERE grantee = 'enterpriseos_runtime' AND table_schema = 'public' "
                    "AND table_name IN ('conversations','messages','workflow_executions',"
                    "'tool_executions','access_requests') "
                    "GROUP BY table_name"
                )
            )
        ).all()
        priv_map = {row[0]: row[1] for row in privs}
        for tbl in (
            "conversations",
            "messages",
            "workflow_executions",
            "tool_executions",
            "access_requests",
        ):
            assert priv_map[tbl] == "DELETE,INSERT,SELECT,UPDATE"

        # audit_logs and ticket_events immutability remains intact
        with pytest.raises(ProgrammingError):
            await conn.execute(text("DELETE FROM audit_logs"))
        await conn.rollback()
        with pytest.raises(ProgrammingError):
            await conn.execute(text("UPDATE ticket_events SET event_type = 'x'"))
        await conn.rollback()


@pytest.mark.asyncio
async def test_workflow_repositories_ownership_idempotency_and_constraints(
    isolated_workflow_db: dict[str, object],
) -> None:
    """Verify conversation ownership, workflow/tool idempotency, and pending access requests."""
    factory: async_sessionmaker[AsyncSession] = isolated_workflow_db["factory"]  # type: ignore[assignment]

    async with factory() as session:
        owner = User(
            id=uuid7(),
            employee_code="EMP-501",
            email="wf.owner@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Workflow Owner",
            is_active=True,
            must_change_password=False,
        )
        other = User(
            id=uuid7(),
            employee_code="EMP-502",
            email="wf.other@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Other User",
            is_active=True,
            must_change_password=False,
        )
        session.add_all([owner, other])
        await session.flush()
        owner_id = owner.id
        other_id = other.id

        conv_repo = ConversationRepository(session)
        wf_repo = WorkflowRepository(session)
        ar_repo = AccessRequestRepository(session)

        # 1. Conversation & Message ownership
        conv = await conv_repo.create_conversation(
            Conversation(id=uuid7(), user_id=owner_id, title="MFA Question")
        )
        conv_id = conv.id
        assert isinstance(conv_id, uuid.UUID) and conv_id.version == 7
        assert await conv_repo.get_for_owner(conv.id, owner_user_id=other_id) is None
        assert (
            await conv_repo.add_message_for_owner(
                conv.id, owner_user_id=other_id, role="user", content="Hijack"
            )
            is None
        )
        assert await conv_repo.list_messages_for_owner(conv.id, owner_user_id=other_id) is None

        m1 = await conv_repo.add_message_for_owner(
            conv.id, owner_user_id=owner_id, role="user", content="How do I enable MFA?"
        )
        m2 = await conv_repo.add_message_for_owner(
            conv.id,
            owner_user_id=owner_id,
            role="assistant",
            content="Follow the Security Handbook.",
            citations_json=[{"document_title": "Security Handbook", "page_number": 1}],
        )
        assert m1 is not None and m2 is not None
        msgs = await conv_repo.list_messages_for_owner(conv.id, owner_user_id=owner_id)
        assert msgs is not None and [m.id for m in msgs] == [m1.id, m2.id]

        # 2. WorkflowExecution & ToolExecution idempotency + state updates
        wf = await wf_repo.create_execution(
            WorkflowExecution(
                id=uuid7(),
                conversation_id=conv.id,
                actor_user_id=owner_id,
                status="running",
                selected_agent="knowledge_agent",
                idempotency_key="wf-idem-001",
            )
        )
        assert (
            await wf_repo.get_by_idempotency(owner_id, "wf-idem-001")
        ) is not None
        assert await wf_repo.get_for_actor(wf.id, actor_user_id=other_id) is None

        tool_exec = await wf_repo.create_tool_execution(
            ToolExecution(
                id=uuid7(),
                workflow_execution_id=wf.id,
                agent_name="knowledge_agent",
                tool_name="knowledge.query",
                outcome="pending",
                idempotency_key="tool-step-1",
            )
        )
        updated_tool = await wf_repo.update_tool_outcome(
            tool_exec.id,
            outcome="succeeded",
            latency_ms=12.5,
            completed_at=datetime.now(UTC),
            metadata_json={"hit_count": 2},
        )
        assert updated_tool is not None and updated_tool.outcome == "succeeded"

        updated_wf = await wf_repo.update_execution_state(
            wf.id,
            actor_user_id=owner_id,
            status="completed",
            completed_at=datetime.now(UTC),
        )
        assert updated_wf is not None and updated_wf.status == "completed"

        # 3. Pending AccessRequest
        ar = await ar_repo.create_pending_request(
            AccessRequest(
                id=uuid7(),
                requester_user_id=owner_id,
                resource_identifier="github:org/enterpriseos",
                requested_access_level="read",
                business_justification="Need read access for onboarding.",
                idempotency_key="ar-idem-001",
            )
        )
        assert ar.status == "pending"
        assert await ar_repo.get_for_requester(ar.id, requester_user_id=other_id) is None
        items, total = await ar_repo.list_for_requester(owner_id)
        assert total == 1 and items[0].id == ar.id
        await session.commit()

        # 4. Constraint enforcement: invalid message role, duplicate workflow idempotency,
        # non-pending access request status
        session.add(
            Message(
                id=uuid7(),
                conversation_id=conv_id,
                role="hacker",
                content="Invalid role",
            )
        )
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()

        session.add(
            WorkflowExecution(
                id=uuid7(),
                conversation_id=conv_id,
                actor_user_id=owner_id,
                status="pending",
                idempotency_key="wf-idem-001",
            )
        )
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()

        session.add(
            AccessRequest(
                id=uuid7(),
                requester_user_id=owner_id,
                resource_identifier="prod-db",
                requested_access_level="admin",
                business_justification="Self-approve attempt",
                status="hacked",
                idempotency_key="ar-idem-002",
            )
        )
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()
