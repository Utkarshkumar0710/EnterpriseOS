"""Isolated FastAPI integration tests for synchronous Assistant APIs."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from app.api.dependencies import get_actor_context
from app.api.v1.assistant import LangGraphWorkflowRunner, _get_workflow_service
from app.core.config import get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.main import create_app
from app.models import Role, User, UserRole
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.security.passwords import hash_initial_password
from app.services.workflow_service import WorkflowService
from app.workflows.checkpointer import open_checkpointer
from sqlalchemy import text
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
async def isolated_api_db() -> AsyncIterator[dict[str, object]]:
    """Create disposable DB at head (0006) and drop after API tests."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_3_api_{uuid7().hex[-8:]}"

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


async def test_assistant_api_roles_ownership_and_fail_closed_checkpointer(
    isolated_api_db: dict[str, object],
) -> None:
    """Verify Employee/Manager/Admin assistant flows, 404 owner isolation, 422, and 503."""
    factory = isolated_api_db["factory"]
    rt_url = str(isolated_api_db["rt_url"])
    assert isinstance(factory, async_sessionmaker)

    emp_id = uuid7()
    mgr_id = uuid7()
    adm_id = uuid7()
    r_emp, r_mgr, r_adm = uuid7(), uuid7(), uuid7()

    async with factory() as session:
        session.add_all(
            [
                Role(id=r_emp, name="employee", description="Employee"),
                Role(id=r_mgr, name="manager", description="Manager"),
                Role(id=r_adm, name="admin", description="Admin"),
                User(
                    id=emp_id,
                    employee_code="EMP-5320",
                    email="emp53@enterpriseos.local",
                    full_name="Emp 53",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=mgr_id,
                    employee_code="MGR-5321",
                    email="mgr53@enterpriseos.local",
                    full_name="Mgr 53",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=adm_id,
                    employee_code="ADM-5322",
                    email="adm53@enterpriseos.local",
                    full_name="Adm 53",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                UserRole(user_id=emp_id, role_id=r_emp),
                UserRole(user_id=mgr_id, role_id=r_mgr),
                UserRole(user_id=adm_id, role_id=r_adm),
            ]
        )
        await session.commit()

    current_actor = ActorContext(
        user_id=emp_id, role_names=frozenset({"employee"}), department_ids=frozenset()
    )

    app = create_app()

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with factory() as sess:
            yield sess

    async def _override_actor() -> ActorContext:
        return current_actor

    app.dependency_overrides[get_db_session] = _override_session
    app.dependency_overrides[get_actor_context] = _override_actor

    async with open_checkpointer(rt_url) as saver:
        from fastapi import Depends

        def _service_with_saver(
            session: AsyncSession = Depends(get_db_session),  # noqa: B008
        ) -> WorkflowService:
            return WorkflowService(
                session,
                checkpointer=saver,
                runner=LangGraphWorkflowRunner(opa_client=_allow_opa()),
            )

        app.dependency_overrides[_get_workflow_service] = _service_with_saver

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Employee creates access request
            r1 = await client.post(
                "/api/v1/assistant/messages",
                json={
                    "message": "I need access to GitHub for code reviews",
                    "idempotency_key": "api-emp-req-0001",
                },
            )
            assert r1.status_code == 200
            body1 = r1.json()
            assert body1["status"] == "awaiting_approval"
            assert body1["selected_agent"] == "access_request_agent"
            conv_id = body1["conversation_id"]
            wf_id = body1["workflow_execution_id"]

            # Owner can list conversations, messages, and workflow status
            r_convs = await client.get("/api/v1/assistant/conversations")
            assert r_convs.status_code == 200
            assert r_convs.json()["total"] == 1

            r_msgs = await client.get(f"/api/v1/assistant/conversations/{conv_id}/messages")
            assert r_msgs.status_code == 200
            assert len(r_msgs.json()["items"]) == 2

            r_wf = await client.get(f"/api/v1/assistant/workflows/{wf_id}")
            assert r_wf.status_code == 200
            assert r_wf.json()["status"] == "awaiting_approval"
            assert len(r_wf.json()["tool_executions"]) == 1

            # Validation error on short idempotency_key
            r_bad = await client.post(
                "/api/v1/assistant/messages",
                json={"message": "hello", "idempotency_key": "short"},
            )
            assert r_bad.status_code == 422

            # Manager cannot access Employee's conversation or workflow (404)
            current_actor = ActorContext(
                user_id=mgr_id, role_names=frozenset({"manager"}), department_ids=frozenset()
            )
            assert (
                await client.get(f"/api/v1/assistant/conversations/{conv_id}/messages")
            ).status_code == 404
            assert (
                await client.get(f"/api/v1/assistant/workflows/{wf_id}")
            ).status_code == 404

            # Admin can run their own assistant turn
            current_actor = ActorContext(
                user_id=adm_id, role_names=frozenset({"admin"}), department_ids=frozenset()
            )
            r_adm_turn = await client.post(
                "/api/v1/assistant/messages",
                json={
                    "message": "List available access resources",
                    "idempotency_key": "api-adm-req-0001",
                },
            )
            assert r_adm_turn.status_code == 200
            assert r_adm_turn.json()["status"] == "completed"

            # Unavailable checkpointer fails closed with 503
            def _service_no_cp(
                session: AsyncSession = Depends(get_db_session),  # noqa: B008
            ) -> WorkflowService:
                return WorkflowService(session, checkpointer=None)

            app.dependency_overrides[_get_workflow_service] = _service_no_cp
            r_503 = await client.post(
                "/api/v1/assistant/messages",
                json={
                    "message": "List available access resources",
                    "idempotency_key": "api-adm-req-0503",
                },
            )
            assert r_503.status_code == 503
            assert isinstance(uuid.UUID(conv_id), uuid.UUID)
