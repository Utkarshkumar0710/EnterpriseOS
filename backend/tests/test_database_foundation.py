"""Automated tests for Phase 2.1 database foundation, roles, and constraints."""

import time
import uuid

import pytest
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import (
    AuditLog,
    Department,
    Role,
    Team,
    User,
    UserDepartment,
    UserRole,
)
from app.repositories.base import BaseRepository
from pydantic import SecretStr
from sqlalchemy import column, select, table, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession


def test_uuid7_format_and_ordering() -> None:
    """UUIDv7 must set version 7, RFC 4122 variant, and preserve time ordering."""
    u1 = uuid7()
    time.sleep(0.002)
    u2 = uuid7()

    assert isinstance(u1, uuid.UUID)
    assert u1.version == 7
    assert u1.variant == uuid.RFC_4122
    assert u1 < u2


def test_config_requires_explicit_migration_url_and_masks_secrets() -> None:
    """Migration URL must never fall back to runtime DATABASE_URL, and secrets stay masked."""
    s = Settings(_env_file=None, migration_database_url=None)
    with pytest.raises(ValueError, match="MIGRATION_DATABASE_URL"):
        _ = s.migration_database_url_value

    masked = repr(
        Settings(
            _env_file=None,
            jwt_secret_key=SecretStr("super-secret-jwt-value-do-not-leak-32chars"),
            database_url=SecretStr("postgresql+asyncpg://u:super-secret-db-pw@127.0.0.1:5432/db"),
        )
    )
    assert "super-secret-jwt-value" not in masked
    assert "super-secret-db-pw" not in masked


async def test_runtime_role_is_restricted_non_superuser(runtime_session: AsyncSession) -> None:
    """Verify enterpriseos_runtime is non-superuser and cannot create roles, DBs, or tables."""
    row = (
        await runtime_session.execute(
            text(
                "SELECT current_user, rolsuper, rolcreatedb, rolcreaterole, rolreplication "
                "FROM pg_roles WHERE rolname = current_user"
            )
        )
    ).one()
    assert row[0] == "enterpriseos_runtime"
    assert row[1] is False  # rolsuper
    assert row[2] is False  # rolcreatedb
    assert row[3] is False  # rolcreaterole
    assert row[4] is False  # rolreplication

    with pytest.raises(ProgrammingError):
        await runtime_session.execute(
            text("CREATE TABLE public._should_fail_ddl (id int)")
        )


async def test_multi_role_and_constraints(runtime_session: AsyncSession) -> None:
    """Verify multi-role assignment, self-manager check, and primary department uniqueness."""
    suffix = uuid7().hex[:8]
    user_repo = BaseRepository(runtime_session, User)

    r_emp = Role(name=f"emp_{suffix}", description="Employee")
    r_mgr = Role(name=f"mgr_{suffix}", description="Manager")
    dept_a = Department(name=f"Eng_{suffix}", code=f"ENG_{suffix}")
    dept_b = Department(name=f"IT_{suffix}", code=f"IT_{suffix}")
    user = User(
        employee_code=f"EMP-{suffix}",
        email=f"user.{suffix}@enterpriseos.example",
        password_hash="not-a-real-hash",  # noqa: S106
        full_name="Test User",
    )
    runtime_session.add_all([r_emp, r_mgr, dept_a, dept_b, user])
    await runtime_session.flush()

    # Multi-role assignment
    runtime_session.add_all(
        [
            UserRole(user_id=user.id, role_id=r_emp.id, is_primary=True),
            UserRole(user_id=user.id, role_id=r_mgr.id, is_primary=False),
        ]
    )
    await runtime_session.flush()

    roles_res = await runtime_session.execute(
        select(UserRole).where(UserRole.user_id == user.id)
    )
    assert len(list(roles_res.scalars().all())) == 2

    fetched = await user_repo.get_by_id(user.id)
    assert fetched is not None
    assert fetched.must_change_password is True

    # Self-manager constraint
    async with runtime_session.begin_nested():
        user.manager_id = user.id
        with pytest.raises(IntegrityError):
            await runtime_session.flush()
    user.manager_id = None

    # Primary department uniqueness
    team = Team(department_id=dept_a.id, name=f"Core_{suffix}")
    runtime_session.add(team)
    await runtime_session.flush()

    runtime_session.add(
        UserDepartment(
            user_id=user.id,
            department_id=dept_a.id,
            team_id=team.id,
            is_primary=True,
        )
    )
    await runtime_session.flush()

    # Second primary department must fail
    async with runtime_session.begin_nested():
        runtime_session.add(
            UserDepartment(
                user_id=user.id,
                department_id=dept_b.id,
                is_primary=True,
            )
        )
        with pytest.raises(IntegrityError):
            await runtime_session.flush()

    # Secondary (non-primary) department succeeds
    runtime_session.add(
        UserDepartment(
            user_id=user.id,
            department_id=dept_b.id,
            is_primary=False,
        )
    )
    await runtime_session.flush()


async def test_audit_log_append_only_for_runtime_role(
    runtime_session: AsyncSession,
) -> None:
    """Runtime role can INSERT/SELECT audit_logs, but UPDATE and DELETE are denied."""
    entry = AuditLog(
        actor_type="system",
        action="phase2_1.test_insert",
        category="system",
        outcome="success",
        details={"note": "test"},
    )
    runtime_session.add(entry)
    await runtime_session.flush()
    assert entry.id is not None

    with pytest.raises(ProgrammingError):
        async with runtime_session.begin_nested():
            await runtime_session.execute(
                text("UPDATE audit_logs SET action = 'tampered' WHERE id = :id"),
                {"id": entry.id},
            )

    with pytest.raises(ProgrammingError):
        async with runtime_session.begin_nested():
            await runtime_session.execute(
                text("DELETE FROM audit_logs WHERE id = :id"),
                {"id": entry.id},
            )


async def test_future_table_default_privileges() -> None:
    """Tables created by enterpriseos_app grant runtime SELECT/INSERT/UPDATE/DELETE."""
    settings = get_settings()
    admin_engine = create_db_engine(settings.migration_database_url_value)
    runtime_engine = create_db_engine(settings.database_url_value)
    table_name = f"_test_default_priv_{uuid7().hex[:8]}"
    temp_tbl = table(table_name, column("id"))

    try:
        async with admin_engine.begin() as conn:
            await conn.execute(
                text(f"CREATE TABLE public.{table_name} (id int PRIMARY KEY)")
            )

        async with runtime_engine.begin() as conn:
            await conn.execute(temp_tbl.insert().values(id=42))
            val = await conn.scalar(select(temp_tbl.c.id).where(temp_tbl.c.id == 42))
            assert val == 42
    finally:
        async with admin_engine.begin() as conn:
            await conn.execute(text(f"DROP TABLE IF EXISTS public.{table_name}"))
        await admin_engine.dispose()
        await runtime_engine.dispose()
