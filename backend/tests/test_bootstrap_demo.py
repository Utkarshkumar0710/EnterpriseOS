"""Offline tests for one-time development bootstrap CLI (zero writes to dev DB)."""

import asyncio
import logging
import stat
import sys
from pathlib import Path
from typing import Any

import pytest
from app.core.config import Settings
from app.core.ids import uuid7
from app.models.audit import AuditLog
from app.models.identity import Department, Role, User, UserDepartment, UserRole
from app.security.passwords import verify_password
from app.services import bootstrap_demo
from app.services.bootstrap_demo import (
    BootstrapError,
    main,
    run_bootstrap,
    validate_bootstrap_environment,
)
from pydantic import SecretStr


def _dev_settings(
    db_url: str = "postgresql+asyncpg://enterpriseos_runtime:pw@127.0.0.1:5432/enterpriseos",
) -> Settings:
    return Settings(
        _env_file=None,
        app_env="development",
        database_url=SecretStr(db_url),
        jwt_secret_key=SecretStr("dev-test-jwt-secret-key-at-least-32-chars"),
    )


class _ScalarResult:
    def __init__(self, value: Any = None, items: list[Any] | None = None) -> None:
        self._value = value
        self._items = items or []

    def scalar_one_or_none(self) -> Any:
        return self._value

    def scalars(self) -> "_ScalarResult":
        return self

    def all(self) -> list[Any]:
        return list(self._items)


class _FakeAsyncSession:
    """In-memory AsyncSession double that never touches PostgreSQL."""

    def __init__(
        self,
        *,
        existing_admin: bool = False,
        existing_email: str | None = None,
        existing_dept: str | None = None,
        lock: asyncio.Lock | None = None,
    ) -> None:
        self.existing_admin = existing_admin
        self.existing_email = existing_email
        self.existing_dept = existing_dept
        self._lock = lock
        self.added: list[Any] = []
        self.executed_sql: list[str] = []
        self.committed = False
        self.rolled_back = False
        self._select_step = 0

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.committed = True
        self.existing_admin = True

    async def rollback(self) -> None:
        self.rolled_back = True
        self.added.clear()

    async def execute(self, stmt: Any, _params: Any = None) -> _ScalarResult:
        sql_str = str(stmt)
        self.executed_sql.append(sql_str)

        if "pg_advisory_xact_lock" in sql_str:
            if self._lock is not None:
                await self._lock.acquire()
            return _ScalarResult()

        if "FROM roles" in sql_str:
            return _ScalarResult(items=[])

        if "FROM users" in sql_str and "JOIN user_roles" in sql_str:
            return _ScalarResult(value=uuid7() if self.existing_admin else None)

        if "FROM users" in sql_str:
            return _ScalarResult(value=self.existing_email)

        if "FROM departments" in sql_str:
            return _ScalarResult(value=self.existing_dept)

        return _ScalarResult()


def test_environment_and_confirmation_safeguards() -> None:
    """Refuse production, test/unknown envs, missing confirmation, and non-loopback hosts."""
    dev_cfg = _dev_settings()

    with pytest.raises(BootstrapError, match="--confirm-local-bootstrap"):
        validate_bootstrap_environment(dev_cfg, confirmed=False)

    assert main([]) == 1

    prod_cfg = Settings(
        _env_file=None,
        app_env="production",
        jwt_secret_key=SecretStr("prod-secret-key-at-least-32-characters-long"),
        database_url=SecretStr("postgresql+asyncpg://u:strongpass@127.0.0.1:5432/db"),
    )
    with pytest.raises(BootstrapError, match="production"):
        validate_bootstrap_environment(prod_cfg, confirmed=True)

    test_cfg = Settings(_env_file=None, app_env="test")
    with pytest.raises(BootstrapError, match="test"):
        validate_bootstrap_environment(test_cfg, confirmed=True)

    remote_cfg = _dev_settings("postgresql+asyncpg://u:pw@db.internal.example.com:5432/enterpriseos")
    with pytest.raises(BootstrapError, match="non-loopback"):
        validate_bootstrap_environment(remote_cfg, confirmed=True)


async def test_refuses_existing_admin_email_or_department_conflicts(tmp_path: Path) -> None:
    """Refuse bootstrap when active admin, demo email, or demo department exists."""
    cfg = _dev_settings()
    creds = tmp_path / ".local-demo-credentials.txt"

    for fake_session in (
        _FakeAsyncSession(existing_admin=True),
        _FakeAsyncSession(existing_email="admin.demo@enterpriseos.local"),
        _FakeAsyncSession(existing_dept="IT"),
    ):
        with pytest.raises(BootstrapError):
            await run_bootstrap(
                fake_session,  # type: ignore[arg-type]
                settings=cfg,
                confirmed=True,
                credentials_path=creds,
            )
        assert fake_session.rolled_back is True
        assert fake_session.committed is False
        assert not creds.exists()


async def test_successful_bootstrap_credentials_audit_and_idempotency(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify accounts, roles, temp passwords, audit events, file perms, and second-run refusal."""
    caplog.set_level(logging.DEBUG)
    cfg = _dev_settings()
    creds = tmp_path / ".local-demo-credentials.txt"
    session = _FakeAsyncSession()

    created = await run_bootstrap(
        session,  # type: ignore[arg-type]
        settings=cfg,
        confirmed=True,
        credentials_path=creds,
    )

    assert created == [
        "admin.demo@enterpriseos.local",
        "manager.demo@enterpriseos.local",
        "employee.demo@enterpriseos.local",
        "tempuser.demo@enterpriseos.local",
    ]
    assert session.committed is True
    assert any("pg_advisory_xact_lock" in sql for sql in session.executed_sql)
    assert not any("UPDATE " in sql or "DELETE " in sql for sql in session.executed_sql)

    depts = [obj for obj in session.added if isinstance(obj, Department)]
    users = [obj for obj in session.added if isinstance(obj, User)]
    user_roles = [obj for obj in session.added if isinstance(obj, UserRole)]
    user_depts = [obj for obj in session.added if isinstance(obj, UserDepartment)]
    roles = {obj.id: obj.name for obj in session.added if isinstance(obj, Role)}
    audits = [obj for obj in session.added if isinstance(obj, AuditLog)]

    assert {d.code for d in depts} == {"IT", "OPS"}
    assert len(users) == 4
    assert len(user_roles) == 4
    assert len(user_depts) == 4

    user_by_email = {u.email: u for u in users}
    assert user_by_email["admin.demo@enterpriseos.local"].must_change_password is False
    assert user_by_email["manager.demo@enterpriseos.local"].must_change_password is False
    assert user_by_email["employee.demo@enterpriseos.local"].must_change_password is False
    assert user_by_email["tempuser.demo@enterpriseos.local"].must_change_password is True

    role_by_user = {ur.user_id: roles[ur.role_id] for ur in user_roles}
    assert role_by_user[user_by_email["admin.demo@enterpriseos.local"].id] == "admin"
    assert role_by_user[user_by_email["manager.demo@enterpriseos.local"].id] == "manager"
    assert role_by_user[user_by_email["employee.demo@enterpriseos.local"].id] == "employee"
    assert role_by_user[user_by_email["tempuser.demo@enterpriseos.local"].id] == "employee"

    # Verify credential file contents, uniqueness, password hashes, and no log/audit leakage
    assert creds.exists()
    content = creds.read_text(encoding="utf-8")
    assert "Change temporary passwords after first login" in content

    parsed_passwords: list[str] = []
    current_email = ""
    for line in content.splitlines():
        if line.startswith("email="):
            current_email = line.split("=", 1)[1]
        elif line.startswith("password="):
            pw = line.split("=", 1)[1]
            parsed_passwords.append(pw)
            assert len(pw) >= 20
            assert verify_password(pw, user_by_email[current_email].password_hash) is True
            assert pw not in caplog.text

    assert len(set(parsed_passwords)) == 4

    audit_actions = [a.action for a in audits]
    assert "bootstrap.started" in audit_actions
    assert "bootstrap.admin_created" in audit_actions
    assert audit_actions.count("bootstrap.demo_user_created") == 3
    assert "bootstrap.completed" in audit_actions
    for audit in audits:
        assert audit.actor_type == "system"
        assert audit.actor_user_id is None
        serialized = repr(audit.details)
        for pw in parsed_passwords:
            assert pw not in serialized

    if sys.platform != "win32":
        mode = stat.S_IMODE(creds.stat().st_mode)
        assert mode == 0o600

    # Second execution must fail and not create duplicates
    session2 = _FakeAsyncSession(existing_admin=True)
    with pytest.raises(BootstrapError):
        await run_bootstrap(
            session2,  # type: ignore[arg-type]
            settings=cfg,
            confirmed=True,
            credentials_path=creds,
        )
    assert session2.committed is False


async def test_rollback_when_credential_file_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If exclusive credential file write fails, DB transaction rolls back."""
    cfg = _dev_settings()
    creds = tmp_path / ".local-demo-credentials.txt"
    session = _FakeAsyncSession()

    def _fail_write(*_args: object, **_kwargs: object) -> None:
        raise OSError("Simulated disk write error")

    monkeypatch.setattr(bootstrap_demo, "_write_credentials_file_exclusive", _fail_write)

    with pytest.raises(OSError, match="Simulated disk write error"):
        await run_bootstrap(
            session,  # type: ignore[arg-type]
            settings=cfg,
            confirmed=True,
            credentials_path=creds,
        )
    assert session.rolled_back is True
    assert session.committed is False
    assert not creds.exists()


async def test_concurrent_bootstrap_serialization(tmp_path: Path) -> None:
    """Concurrent bootstrap invocations cannot both initialize accounts."""
    cfg = _dev_settings()
    creds = tmp_path / ".local-demo-credentials.txt"
    shared_lock = asyncio.Lock()
    state = {"admin_created": False}

    class _SharedLockSession(_FakeAsyncSession):
        async def execute(self, stmt: Any, _params: Any = None) -> _ScalarResult:
            self.existing_admin = state["admin_created"]
            return await super().execute(stmt, _params)

        async def commit(self) -> None:
            state["admin_created"] = True
            await super().commit()
            if self._lock and self._lock.locked():
                self._lock.release()

        async def rollback(self) -> None:
            await super().rollback()
            if self._lock and self._lock.locked():
                self._lock.release()

    s1 = _SharedLockSession(lock=shared_lock)
    s2 = _SharedLockSession(lock=shared_lock)

    async def _run(sess: _FakeAsyncSession) -> str:
        try:
            await run_bootstrap(
                sess,  # type: ignore[arg-type]
                settings=cfg,
                confirmed=True,
                credentials_path=creds,
            )
            return "created"
        except BootstrapError:
            return "refused"

    outcomes = await asyncio.gather(_run(s1), _run(s2))
    assert outcomes.count("created") == 1
    assert outcomes.count("refused") == 1
