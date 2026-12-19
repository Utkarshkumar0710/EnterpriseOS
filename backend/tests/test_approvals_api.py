"""Isolated FastAPI integration tests for /api/v1/access-requests and /api/v1/approvals."""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from app.api.dependencies import get_actor_context, get_authenticated_actor
from app.api.v1.access_requests import _get_access_request_service
from app.api.v1.approvals import _get_approval_service
from app.core.config import get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.main import create_app
from app.models import Role, User, UserRole
from app.security.context import ActorContext
from app.security.opa_client import OPAClient
from app.security.passwords import hash_initial_password
from app.services.access_request_service import AccessRequestService
from app.services.approval_service import ApprovalService
from fastapi import Depends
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
    def _handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"result": {"allow": True, "requires_approval": True, "reasons": []}},
        )

    return OPAClient(
        opa_url="http://opa.test:8181",
        timeout_ms=500,
        transport=httpx.MockTransport(_handler),
    )


@pytest.fixture
async def isolated_approvals_api_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create disposable DB at head (0007) and drop after API tests."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_5_5_api_{uuid7().hex[-8:]}"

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


async def test_access_requests_and_approvals_api_rbac_and_lifecycle(
    isolated_approvals_api_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify Employee/Manager/Admin endpoints, 403/404/422 isolation, and approval execution."""
    emp_id, other_emp_id, mgr_id, adm_id = uuid7(), uuid7(), uuid7(), uuid7()
    r_emp, r_mgr, r_adm = uuid7(), uuid7(), uuid7()

    async with isolated_approvals_api_db() as session:
        session.add_all(
            [
                Role(id=r_emp, name="employee", description="Employee"),
                Role(id=r_mgr, name="manager", description="Manager"),
                Role(id=r_adm, name="admin", description="Admin"),
                User(
                    id=mgr_id,
                    employee_code="MGR-5531",
                    email="mgr553@enterpriseos.local",
                    full_name="API Manager",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
                User(
                    id=adm_id,
                    employee_code="ADM-5532",
                    email="adm553@enterpriseos.local",
                    full_name="API Admin",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                User(
                    id=emp_id,
                    employee_code="EMP-5533",
                    email="emp553@enterpriseos.local",
                    full_name="API Employee",
                    password_hash=hash_initial_password(),
                    is_active=True,
                    must_change_password=False,
                    manager_id=mgr_id,
                ),
                User(
                    id=other_emp_id,
                    employee_code="EMP-5534",
                    email="other553@enterpriseos.local",
                    full_name="Other Employee",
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
                UserRole(user_id=other_emp_id, role_id=r_emp),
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
        async with isolated_approvals_api_db() as sess:
            yield sess

    async def _override_actor() -> ActorContext:
        return current_actor

    def _override_ar_svc(
        session: AsyncSession = Depends(get_db_session),  # noqa: B008
    ) -> AccessRequestService:
        return AccessRequestService(session, opa_client=_allow_opa())

    def _override_apr_svc(
        session: AsyncSession = Depends(get_db_session),  # noqa: B008
    ) -> ApprovalService:
        return ApprovalService(session, opa_client=_allow_opa())

    app.dependency_overrides[get_db_session] = _override_session
    app.dependency_overrides[get_actor_context] = _override_actor
    app.dependency_overrides[_get_access_request_service] = _override_ar_svc
    app.dependency_overrides[_get_approval_service] = _override_apr_svc

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Employee creates access request
        r_create = await client.post(
            "/api/v1/access-requests",
            json={
                "resource_id": "github_enterprise",
                "requested_access_level": "read",
                "justification": "Need repository access for code reviews.",
                "idempotency_key": "api-ar-create-0001",
            },
        )
        assert r_create.status_code == 201
        created = r_create.json()
        req_id = created["id"]
        apr_id = created["approval_request_id"]
        assert created["assigned_approver_id"] == str(mgr_id)

        # 2. Employee receives 403 on /api/v1/approvals
        assert (await client.get("/api/v1/approvals")).status_code == 403
        assert (await client.get(f"/api/v1/approvals/{apr_id}")).status_code == 403

        # 3. Other employee gets 404 on Employee's access request
        current_actor = ActorContext(
            user_id=other_emp_id,
            role_names=frozenset({"employee"}),
            department_ids=frozenset(),
        )
        assert (await client.get(f"/api/v1/access-requests/{req_id}")).status_code == 404

        # 4. Manager lists approvals, inspects detail, and approves
        current_actor = ActorContext(
            user_id=mgr_id, role_names=frozenset({"manager"}), department_ids=frozenset()
        )
        r_inbox = await client.get("/api/v1/approvals?status=pending")
        assert r_inbox.status_code == 200
        assert r_inbox.json()["total"] == 1

        # Validation error on short reason
        r_422 = await client.post(
            f"/api/v1/approvals/{apr_id}/decision",
            json={"decision": "approved", "reason": "ok", "idempotency_key": "api-dec-1234"},
        )
        assert r_422.status_code == 422

        r_decide = await client.post(
            f"/api/v1/approvals/{apr_id}/decision",
            json={
                "decision": "approved",
                "reason": "Confirmed direct report engineering requirement.",
                "idempotency_key": "api-dec-mgr-0001",
            },
        )
        assert r_decide.status_code == 200
        dec_body = r_decide.json()
        assert dec_body["replayed"] is False
        assert dec_body["approval_request"]["access_request_status"] == "executed"
        assert dec_body["approval_request"]["grant"]["is_mock"] is True

        # 5. Admin can view org-wide access requests & approval detail
        current_actor = ActorContext(
            user_id=adm_id, role_names=frozenset({"admin"}), department_ids=frozenset()
        )
        r_adm_reqs = await client.get("/api/v1/access-requests")
        assert r_adm_reqs.status_code == 200
        assert r_adm_reqs.json()["total"] == 1

        r_detail = await client.get(f"/api/v1/access-requests/{req_id}")
        assert r_detail.status_code == 200
        assert r_detail.json()["decision"]["decision"] == "approved"
        assert isinstance(uuid.UUID(req_id), uuid.UUID)

        # 6. must_change_password=True user blocked with 403 by real get_actor_context
        app.dependency_overrides.pop(get_actor_context, None)
        app.dependency_overrides[get_authenticated_actor] = lambda: ActorContext(
            user_id=mgr_id,
            role_names=frozenset({"manager"}),
            department_ids=frozenset(),
            must_change_password=True,
        )
        assert (await client.get("/api/v1/approvals")).status_code == 403
        assert (await client.get("/api/v1/access-requests")).status_code == 403

        # 7. Unauthenticated requests return 401
        app.dependency_overrides.pop(get_authenticated_actor, None)
        assert (await client.get("/api/v1/approvals")).status_code == 401
        assert (await client.get("/api/v1/access-requests")).status_code == 401
        assert (
            await client.post(
                f"/api/v1/approvals/{apr_id}/decision",
                json={
                    "decision": "approved",
                    "reason": "unauth",
                    "idempotency_key": "unauth-key-1",
                },
            )
        ).status_code == 401
