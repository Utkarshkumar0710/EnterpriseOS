"""Isolated PostgreSQL migration 0006, checkpoint persistence, and retention tests."""

from __future__ import annotations

import os
import subprocess
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.agents.llm import MockLLMProvider
from app.agents.nodes import AgentNodes
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import Conversation, User, WorkflowExecution
from app.security.context import ActorContext
from app.security.passwords import hash_initial_password
from app.services.workflow_service import WorkflowService
from app.tools.gateway import ToolGateway
from app.workflows.checkpointer import open_checkpointer
from app.workflows.graph import build_assistant_graph, run_assistant_graph
from app.workflows.state import AssistantGraphState, build_sanitized_actor_snapshot
from sqlalchemy import func, select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import ProgrammingError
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
            f"Alembic {' '.join(args)} failed: {proc.stdout}\n{proc.stderr}"
        )


@pytest.fixture
async def isolated_checkpoint_db() -> AsyncIterator[dict[str, object]]:
    """Create disposable DB, test 0006 upgrade -> downgrade -> upgrade, and drop."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_3_cp_{uuid7().hex[-8:]}"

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
    _run_alembic(iso_mig_url, "downgrade", "0005_workflows_agents")

    mig_engine = create_db_engine(iso_mig_url)
    async with mig_engine.connect() as conn:
        tables_after_down = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
        ).scalars().all()
        for tbl in (
            "checkpoint_migrations",
            "checkpoints",
            "checkpoint_blobs",
            "checkpoint_writes",
        ):
            assert tbl not in tables_after_down
        assert "workflow_executions" in tables_after_down

    _run_alembic(iso_mig_url, "upgrade", "head")

    rt_engine = create_db_engine(iso_rt_url)
    factory = async_sessionmaker(
        bind=rt_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    try:
        yield {"factory": factory, "rt_url": iso_rt_url}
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


async def test_checkpoint_persistence_across_recreation_and_runtime_privileges(
    isolated_checkpoint_db: dict[str, object],
) -> None:
    """Verify AsyncPostgresSaver persists across close/reopen and runtime cannot DDL."""
    factory = isolated_checkpoint_db["factory"]
    rt_url = str(isolated_checkpoint_db["rt_url"])
    assert isinstance(factory, async_sessionmaker)

    # Runtime role must not be able to DROP checkpoint tables
    async with factory() as session:
        with pytest.raises(ProgrammingError):
            await session.execute(text("DROP TABLE checkpoints"))
        await session.rollback()

    actor = ActorContext(
        user_id=uuid7(),
        role_names=frozenset({"employee"}),
        department_ids=frozenset(),
    )
    wf_id = str(uuid7())

    async with factory() as session, open_checkpointer(rt_url) as saver:
        nodes = AgentNodes(
            llm=MockLLMProvider(),
            tool_gateway=ToolGateway(session, auto_commit=False),
            actor=actor,
        )
        graph = build_assistant_graph(nodes, checkpointer=saver)
        state: AssistantGraphState = {
            "conversation_id": str(uuid7()),
            "workflow_execution_id": wf_id,
            "actor_snapshot": build_sanitized_actor_snapshot(actor),
            "user_message": "hi",
            "pending_tool_calls": [],
            "tool_results": [],
            "citations": [],
            "execution_status": "running",
            "step_count": 0,
        }
        res = await run_assistant_graph(graph, state, workflow_execution_id=wf_id)
        assert res["execution_status"] == "completed"

    # Reopen fresh checkpointer and verify state survived across pool close/recreate
    async with open_checkpointer(rt_url) as saver2:
        saved = await saver2.aget_tuple({"configurable": {"thread_id": wf_id}})
        assert saved is not None
        assert saved.checkpoint["channel_values"]["execution_status"] == "completed"
        assert "password_hash" not in str(saved.checkpoint).lower()
        assert "refresh_token" not in str(saved.checkpoint).lower()
        assert "secret" not in str(saved.checkpoint).lower()


async def test_checkpoint_retention_30_day_cleanup(
    isolated_checkpoint_db: dict[str, object],
) -> None:
    """Cleanup deletes only terminal checkpoints >30 days old; active & domain rows stay."""
    factory = isolated_checkpoint_db["factory"]
    rt_url = str(isolated_checkpoint_db["rt_url"])
    assert isinstance(factory, async_sessionmaker)

    user_id = uuid7()
    conv_id = uuid7()
    old_wf_id = uuid7()
    active_wf_id = uuid7()
    old_time = datetime.now(UTC) - timedelta(days=45)

    async with factory() as session:
        session.add(
            User(
                id=user_id,
                employee_code="EMP-5301",
                email="retention@enterpriseos.local",
                full_name="Retention Tester",
                password_hash=hash_initial_password(),
                is_active=True,
                must_change_password=False,
            )
        )
        await session.flush()
        session.add(Conversation(id=conv_id, user_id=user_id, title="Retention Conv"))
        await session.flush()
        session.add_all(
            [
                WorkflowExecution(
                    id=old_wf_id,
                    conversation_id=conv_id,
                    actor_user_id=user_id,
                    status="completed",
                    idempotency_key="wf-old-45d",
                    started_at=old_time,
                    completed_at=old_time,
                ),
                WorkflowExecution(
                    id=active_wf_id,
                    conversation_id=conv_id,
                    actor_user_id=user_id,
                    status="running",
                    idempotency_key="wf-active",
                ),
            ]
        )
        await session.commit()

    # Seed checkpoints for both workflows
    actor = ActorContext(
        user_id=user_id,
        role_names=frozenset({"employee"}),
        department_ids=frozenset(),
    )
    async with factory() as session, open_checkpointer(rt_url) as saver:
        nodes = AgentNodes(
            llm=MockLLMProvider(),
            tool_gateway=ToolGateway(session, auto_commit=False),
            actor=actor,
        )
        graph = build_assistant_graph(nodes, checkpointer=saver)
        for wf in (old_wf_id, active_wf_id):
            await run_assistant_graph(
                graph,
                {
                    "conversation_id": str(conv_id),
                    "workflow_execution_id": str(wf),
                    "actor_snapshot": build_sanitized_actor_snapshot(actor),
                    "user_message": "hi",
                    "step_count": 0,
                },
                workflow_execution_id=str(wf),
            )

    async with factory() as session:
        svc = WorkflowService(session, checkpointer=None)
        summary = await svc.cleanup_expired_checkpoints(retention_days=30, batch_size=50)
        assert summary["workflows_pruned"] == 1
        assert summary["rows_deleted"] >= 1

        # Business workflow_executions & conversations remain intact
        wf_count = (
            await session.execute(select(func.count(WorkflowExecution.id)))
        ).scalar_one()
        assert wf_count == 2

    async with open_checkpointer(rt_url) as saver_check:
        assert await saver_check.aget_tuple({"configurable": {"thread_id": str(old_wf_id)}}) is None
        assert (
            await saver_check.aget_tuple({"configurable": {"thread_id": str(active_wf_id)}})
            is not None
        )
