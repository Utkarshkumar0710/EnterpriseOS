"""Isolated PostgreSQL tests for PolicyService authorization and versioning."""

from __future__ import annotations

import os
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import Role, User, UserRole
from app.schemas.knowledge import PolicyCategory, PolicyCreateRequest, PolicyUpdateRequest
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ActorContext
from app.security.passwords import hash_initial_password
from app.services.exceptions import AuthorizationError, ConflictError
from app.services.policy_service import PolicyService
from sqlalchemy import text
from sqlalchemy.engine.url import make_url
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
async def isolated_policy_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Create a disposable PostgreSQL DB for PolicyService tests."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_4_2_pol_{uuid7().hex[-8:]}"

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


@pytest.mark.asyncio
async def test_policy_crud_authorization_and_versioning(
    isolated_policy_db: async_sessionmaker[AsyncSession],
) -> None:
    """Verify admin-only policy writes, duplicate code rejection, and versioning."""
    async with isolated_policy_db() as session:
        admin_role = Role(id=uuid7(), name=ROLE_ADMIN, description="Admin")
        emp_role = Role(id=uuid7(), name=ROLE_EMPLOYEE, description="Employee")
        admin = User(
            id=uuid7(),
            employee_code="EMP-P01",
            email="pol.admin@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Policy Admin",
            is_active=True,
            must_change_password=False,
        )
        emp = User(
            id=uuid7(),
            employee_code="EMP-P02",
            email="pol.emp@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Policy Employee",
            is_active=True,
            must_change_password=False,
        )
        session.add_all([admin_role, emp_role, admin, emp])
        await session.flush()
        session.add_all(
            [
                UserRole(user_id=admin.id, role_id=admin_role.id, is_primary=True),
                UserRole(user_id=emp.id, role_id=emp_role.id, is_primary=True),
            ]
        )
        await session.commit()

        admin_actor = ActorContext(user_id=admin.id, role_names=frozenset({ROLE_ADMIN}))
        emp_actor = ActorContext(user_id=emp.id, role_names=frozenset({ROLE_EMPLOYEE}))

        svc = PolicyService(session)

        # Employee cannot create policy
        with pytest.raises(AuthorizationError):
            await svc.create_policy(
                emp_actor,
                PolicyCreateRequest(
                    code="SEC-100",
                    title="MFA Policy",
                    category=PolicyCategory.SECURITY,
                    body="MFA is mandatory.",
                ),
            )

        # Admin creates policy
        created = await svc.create_policy(
            admin_actor,
            PolicyCreateRequest(
                code="sec-100",
                title="MFA Policy",
                category=PolicyCategory.SECURITY,
                body="MFA is mandatory.",
            ),
        )
        assert created.code == "SEC-100"
        assert created.version == 1

        # Duplicate code rejected
        with pytest.raises(ConflictError):
            await svc.create_policy(
                admin_actor,
                PolicyCreateRequest(
                    code="SEC-100",
                    title="Duplicate",
                    category=PolicyCategory.SECURITY,
                    body="Dup",
                ),
            )

        # Update body increments version
        updated = await svc.update_policy(
            admin_actor,
            created.id,
            PolicyUpdateRequest(body="MFA is mandatory for all SSO logins."),
        )
        assert updated.version == 2

        # Employee can list and read policies
        listed = await svc.list_policies(emp_actor)
        assert listed.total == 1
        fetched = await svc.get_policy(emp_actor, created.id)
        assert fetched.version == 2
