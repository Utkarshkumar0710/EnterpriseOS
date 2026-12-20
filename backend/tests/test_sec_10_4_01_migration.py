"""Isolated disposable-DB tests for SEC-10.4-01 migration 0009_revoke_decision_mutations."""

from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from sqlalchemy import text
from sqlalchemy.engine.url import make_url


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
        raise RuntimeError(f"Alembic failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}")


@pytest.mark.asyncio
async def test_sec_10_4_01_migration_0009_upgrade_downgrade_and_privileges() -> None:
    """Verify 0009 revokes UPDATE/DELETE on approval_decisions and downgrades cleanly."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    db_name = f"enterpriseos_test_11_0009_{uuid.uuid4().hex[:8]}"

    admin_engine = create_db_engine(
        base_mig.set(database="postgres").render_as_string(hide_password=False)
    )
    async with admin_engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    await admin_engine.dispose()

    mig_url = base_mig.set(database=db_name).render_as_string(hide_password=False)
    mig_engine = create_db_engine(mig_url)
    try:
        # 1. Migrate to 0008 and confirm pre-0009 grants include UPDATE/DELETE
        _run_alembic(mig_url, "upgrade", "0008_access_provisioning_outbox")
        async with mig_engine.connect() as conn:
            pre_privs = list(
                (
                    await conn.execute(
                        text(
                            "SELECT privilege_type FROM information_schema.role_table_grants "
                            "WHERE table_name = 'approval_decisions' "
                            "AND grantee = 'enterpriseos_runtime' ORDER BY privilege_type"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert "DELETE" in pre_privs and "UPDATE" in pre_privs

        # 2. Upgrade to 0009 and confirm ONLY INSERT, SELECT remain
        _run_alembic(mig_url, "upgrade", "0009_revoke_decision_mutations")
        async with mig_engine.connect() as conn:
            post_privs = list(
                (
                    await conn.execute(
                        text(
                            "SELECT privilege_type FROM information_schema.role_table_grants "
                            "WHERE table_name = 'approval_decisions' "
                            "AND grantee = 'enterpriseos_runtime' ORDER BY privilege_type"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert post_privs == ["INSERT", "SELECT"], f"Unexpected grants: {post_privs}"

        # 3. Downgrade to 0008 and re-upgrade to 0009 cleanly
        _run_alembic(mig_url, "downgrade", "0008_access_provisioning_outbox")
        _run_alembic(mig_url, "upgrade", "0009_revoke_decision_mutations")
        async with mig_engine.connect() as conn:
            rev = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
            assert rev == "0009_revoke_decision_mutations"
    finally:
        await mig_engine.dispose()
        drop_engine = create_db_engine(
            base_mig.set(database="postgres").render_as_string(hide_password=False)
        )
        async with drop_engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db AND pid <> pg_backend_pid()"
                ),
                {"db": db_name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
        await drop_engine.dispose()
