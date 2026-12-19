"""Secure, one-time, development-only CLI for bootstrapping demo accounts.

This module exists solely because EnterpriseOS has no public registration and no
default administrator account. Normal user provisioning must go through
``POST /api/v1/users`` (``UserService.create_user``) using an authenticated
administrator JWT. Never run this script outside local development.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import dispose_engine, get_session_factory
from app.core.ids import uuid7
from app.models.identity import Department, Role, User, UserDepartment, UserRole
from app.repositories.role_repository import RoleRepository
from app.security.context import (
    INITIAL_ROLES,
    ROLE_ADMIN,
    ROLE_EMPLOYEE,
    ROLE_MANAGER,
)
from app.security.passwords import hash_password
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)

_BOOTSTRAP_LOCK_ID = 8472910341
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_CREDENTIALS_PATH = (
    Path(__file__).resolve().parents[3] / ".local-demo-credentials.txt"
)


class BootstrapError(RuntimeError):
    """Raised when bootstrap preconditions or safety checks fail."""


@dataclass(frozen=True, slots=True)
class DemoAccountSpec:
    """Definition of one synthetic local demonstration account."""

    label: str
    employee_code: str
    email: str
    full_name: str
    job_title: str
    role_name: str
    department_code: str
    must_change_password: bool
    reports_to_manager: bool = False


DEMO_DEPARTMENTS: tuple[tuple[str, str], ...] = (
    ("IT", "Information Technology"),
    ("OPS", "Enterprise Operations"),
)

DEMO_ACCOUNTS: tuple[DemoAccountSpec, ...] = (
    DemoAccountSpec(
        label="Administrator",
        employee_code="EMP-DEMO-0001",
        email="admin.demo@enterpriseos.local",
        full_name="Demo Administrator",
        job_title="Enterprise System Administrator",
        role_name=ROLE_ADMIN,
        department_code="IT",
        must_change_password=False,
    ),
    DemoAccountSpec(
        label="Manager",
        employee_code="EMP-DEMO-0002",
        email="manager.demo@enterpriseos.local",
        full_name="Demo Department Manager",
        job_title="Operations Manager",
        role_name=ROLE_MANAGER,
        department_code="OPS",
        must_change_password=False,
    ),
    DemoAccountSpec(
        label="Employee",
        employee_code="EMP-DEMO-0003",
        email="employee.demo@enterpriseos.local",
        full_name="Demo Employee",
        job_title="Operations Specialist",
        role_name=ROLE_EMPLOYEE,
        department_code="OPS",
        must_change_password=False,
        reports_to_manager=True,
    ),
    DemoAccountSpec(
        label="Forced-Password-Change Employee",
        employee_code="EMP-DEMO-0004",
        email="tempuser.demo@enterpriseos.local",
        full_name="Demo Temporary Password User",
        job_title="IT Support Analyst",
        role_name=ROLE_EMPLOYEE,
        department_code="IT",
        must_change_password=True,
        reports_to_manager=True,
    ),
)


def validate_bootstrap_environment(
    settings: Settings, *, confirmed: bool
) -> tuple[str, int | None, str]:
    """Enforce strict development-only, loopback-only, and explicit-flag checks."""
    if not confirmed:
        raise BootstrapError(
            "Refusing to run without explicit confirmation flag --confirm-local-bootstrap."
        )

    if settings.app_env != "development":
        raise BootstrapError(
            f"Refusing to run bootstrap in app_env='{settings.app_env}'. "
            "Only app_env='development' is permitted."
        )

    parsed_url = make_url(settings.database_url_value)
    host = (parsed_url.host or "").strip().lower()
    if host not in _LOOPBACK_HOSTS:
        raise BootstrapError(
            "Refusing to run bootstrap against non-loopback database host."
        )

    return host, parsed_url.port, parsed_url.database or ""


def _generate_temporary_password() -> str:
    """Return a cryptographically random temporary password (>= 20 chars)."""
    return secrets.token_urlsafe(24)


def _write_credentials_file_exclusive(
    target_path: Path,
    entries: list[tuple[str, str, str, bool]],
) -> None:
    """Exclusively create .local-demo-credentials.txt with restrictive permissions."""
    if target_path.exists():
        raise BootstrapError(
            f"Credentials file already exists at {target_path.name}; refusing to overwrite."
        )

    lines = [
        "# EnterpriseOS Local Development Demo Credentials",
        "# WARNING: Synthetic local development accounts only.",
        "# Change temporary passwords after first login. Never commit this file.",
        "",
    ]
    for label, email, password, must_change in entries:
        lines.append(f"[{label}]")
        lines.append(f"email={email}")
        lines.append(f"password={password}")
        lines.append(f"must_change_password={str(must_change).lower()}")
        lines.append("")

    content = "\n".join(lines)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(str(target_path), flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
    except Exception:
        if target_path.exists():
            target_path.unlink(missing_ok=True)
        raise

    with contextlib.suppress(OSError):
        os.chmod(target_path, 0o600)


async def run_bootstrap(
    session: AsyncSession,
    *,
    settings: Settings,
    confirmed: bool,
    credentials_path: Path = DEFAULT_CREDENTIALS_PATH,
) -> list[str]:
    """Execute one-time transactional demo bootstrap and return created emails."""
    validate_bootstrap_environment(settings, confirmed=confirmed)

    if credentials_path.exists():
        raise BootstrapError(
            f"Credentials file {credentials_path.name} already exists; "
            "remove or archive it manually before re-running after a clean reset."
        )

    try:
        # Serialize concurrent bootstrap executions at transaction scope.
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_id)"),
            {"lock_id": _BOOTSTRAP_LOCK_ID},
        )

        # Fail fast if any active administrator already exists.
        existing_admin = await session.execute(
            select(User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.name == ROLE_ADMIN, User.is_active.is_(True))
            .limit(1)
        )
        if existing_admin.scalar_one_or_none() is not None:
            raise BootstrapError(
                "An active administrator account already exists. "
                "Bootstrap is strictly one-time; use POST /api/v1/users instead."
            )

        # Fail fast on partial initialization / conflicting synthetic records.
        demo_emails = [spec.email for spec in DEMO_ACCOUNTS]
        existing_email = await session.execute(
            select(User.email).where(User.email.in_(demo_emails)).limit(1)
        )
        if existing_email.scalar_one_or_none() is not None:
            raise BootstrapError(
                "Conflicting synthetic demo email already exists (partial initialization). "
                "Inspect and clean conflicting demo rows manually before retrying."
            )

        demo_dept_codes = [code for code, _ in DEMO_DEPARTMENTS]
        existing_dept = await session.execute(
            select(Department.code).where(Department.code.in_(demo_dept_codes)).limit(1)
        )
        if existing_dept.scalar_one_or_none() is not None:
            raise BootstrapError(
                "Conflicting synthetic department code already exists (partial initialization). "
                "Inspect existing departments before retrying."
            )

        roles = await RoleRepository(session).ensure_roles(INITIAL_ROLES)
        role_map = {role.name: role for role in roles}

        audit = AuditService(session)
        await audit.log_event(
            actor_type="system",
            actor_user_id=None,
            action="bootstrap.started",
            category="system",
            outcome="success",
            details={"actor_agent": "bootstrap_demo_cli", "app_env": settings.app_env},
        )

        dept_map: dict[str, Department] = {}
        for code, name in DEMO_DEPARTMENTS:
            dept = Department(id=uuid7(), code=code, name=name, is_active=True)
            session.add(dept)
            dept_map[code] = dept
        await session.flush()

        credential_entries: list[tuple[str, str, str, bool]] = []
        created_emails: list[str] = []
        manager_user_id = None

        for spec in DEMO_ACCOUNTS:
            temp_password = _generate_temporary_password()
            user = User(
                id=uuid7(),
                employee_code=spec.employee_code,
                email=spec.email,
                password_hash=hash_password(temp_password),
                full_name=spec.full_name,
                job_title=spec.job_title,
                manager_id=manager_user_id if spec.reports_to_manager else None,
                is_active=True,
                is_service_account=False,
                must_change_password=spec.must_change_password,
            )
            session.add(user)
            await session.flush()

            if spec.role_name == ROLE_MANAGER:
                manager_user_id = user.id

            session.add(
                UserRole(
                    user_id=user.id,
                    role_id=role_map[spec.role_name].id,
                    is_primary=True,
                    assigned_by=None,
                )
            )
            session.add(
                UserDepartment(
                    id=uuid7(),
                    user_id=user.id,
                    department_id=dept_map[spec.department_code].id,
                    team_id=None,
                    is_primary=True,
                )
            )
            await session.flush()

            action = (
                "bootstrap.admin_created"
                if spec.role_name == ROLE_ADMIN
                else "bootstrap.demo_user_created"
            )
            await audit.log_event(
                actor_type="system",
                actor_user_id=None,
                action=action,
                category="admin",
                outcome="success",
                resource_type="user",
                resource_id=str(user.id),
                details={
                    "actor_agent": "bootstrap_demo_cli",
                    "employee_code": spec.employee_code,
                    "role": spec.role_name,
                    "department_code": spec.department_code,
                    "must_change_password": spec.must_change_password,
                },
            )

            credential_entries.append(
                (spec.label, spec.email, temp_password, spec.must_change_password)
            )
            created_emails.append(spec.email)

        await audit.log_event(
            actor_type="system",
            actor_user_id=None,
            action="bootstrap.completed",
            category="system",
            outcome="success",
            details={"accounts_created": len(created_emails)},
        )

        # Write credentials file exclusively before committing DB transaction.
        _write_credentials_file_exclusive(credentials_path, credential_entries)
        await session.commit()
        return created_emails
    except Exception:
        await session.rollback()
        raise


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="One-time local development demo bootstrap for EnterpriseOS."
    )
    parser.add_argument(
        "--confirm-local-bootstrap",
        action="store_true",
        help="Explicitly confirm one-time local development account initialization.",
    )
    return parser.parse_args(argv)


async def _async_main(confirmed: bool) -> int:
    settings = get_settings()
    try:
        host, port, db_name = validate_bootstrap_environment(
            settings, confirmed=confirmed
        )
    except BootstrapError as exc:
        print(f"Bootstrap refused: {exc}", file=sys.stderr)
        return 1

    print(
        f"Target environment: {settings.app_env} | "
        f"Database: {host}:{port or 5432}/{db_name}"
    )

    session_factory = get_session_factory()
    try:
        async with session_factory() as session:
            created = await run_bootstrap(
                session, settings=settings, confirmed=confirmed
            )
            print(
                f"Bootstrap completed: created {len(created)} synthetic accounts "
                f"({', '.join(created)})."
            )
            print(f"Temporary credentials written to {DEFAULT_CREDENTIALS_PATH.name}.")
            return 0
    except BootstrapError as exc:
        print(f"Bootstrap refused: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Bootstrap aborted (credential file error): {exc}", file=sys.stderr)
        return 1
    finally:
        await dispose_engine()


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for python -m app.services.bootstrap_demo."""
    args = _parse_args(argv)
    return asyncio.run(_async_main(confirmed=bool(args.confirm_local_bootstrap)))


if __name__ == "__main__":
    raise SystemExit(main())
