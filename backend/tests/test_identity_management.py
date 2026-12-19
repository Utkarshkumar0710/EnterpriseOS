"""Integration and security tests for Phase 2.2 Identity & User Management."""

import uuid
from collections.abc import AsyncIterator

import pytest
from app.api.dependencies import get_actor_context
from app.core.config import get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.main import create_app
from app.models.audit import AuditLog
from app.models.identity import Department, Team, User, UserDepartment, UserRole
from app.repositories.audit_repository import AuditRepository
from app.security.context import (
    ROLE_ADMIN,
    ROLE_EMPLOYEE,
    ROLE_MANAGER,
    ActorContext,
)
from app.security.passwords import hash_initial_password
from app.services.role_service import RoleService
from app.services.user_service import UserService
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest.fixture
async def identity_env() -> AsyncIterator[dict[str, object]]:
    """Provision isolated test departments, teams, roles, and admin/non-admin actors."""
    settings = get_settings()
    engine = create_db_engine(settings.database_url_value)
    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    suffix = uuid7().hex[-8:]
    created_user_ids: list[uuid.UUID] = []

    async with session_factory() as session:
        await RoleService(session).ensure_initial_roles()

        dept_it = Department(
            id=uuid7(),
            name=f"IT-{suffix}",
            code=f"IT{suffix.upper()}",
            is_active=True,
        )
        dept_hr = Department(
            id=uuid7(),
            name=f"HR-{suffix}",
            code=f"HR{suffix.upper()}",
            is_active=True,
        )
        session.add_all([dept_it, dept_hr])
        await session.flush()

        team_sec = Team(
            id=uuid7(),
            department_id=dept_it.id,
            name=f"Security-{suffix}",
            is_active=True,
        )
        team_rec = Team(
            id=uuid7(),
            department_id=dept_hr.id,
            name=f"Recruiting-{suffix}",
            is_active=True,
        )
        session.add_all([team_sec, team_rec])
        await session.flush()

        admin_user = User(
            id=uuid7(),
            employee_code=f"EMP-ADM-{suffix}",
            email=f"admin.{suffix}@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Test Admin",
            is_active=True,
            must_change_password=False,
        )
        employee_user = User(
            id=uuid7(),
            employee_code=f"EMP-USR-{suffix}",
            email=f"employee.{suffix}@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Test Employee",
            is_active=True,
            must_change_password=True,
        )
        session.add_all([admin_user, employee_user])
        await session.commit()
        created_user_ids.extend([admin_user.id, employee_user.id])

    app = create_app()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db_session] = _override_db

    try:
        yield {
            "app": app,
            "session_factory": session_factory,
            "suffix": suffix,
            "dept_it": dept_it,
            "dept_hr": dept_hr,
            "team_sec": team_sec,
            "team_rec": team_rec,
            "admin_actor": ActorContext(
                user_id=admin_user.id,
                role_names=frozenset({ROLE_ADMIN}),
                department_ids=frozenset({dept_it.id}),
            ),
            "employee_actor": ActorContext(
                user_id=employee_user.id,
                role_names=frozenset({ROLE_EMPLOYEE}),
                department_ids=frozenset({dept_it.id}),
            ),
            "created_user_ids": created_user_ids,
        }
    finally:
        # Clean up operational test rows without touching unrelated records.
        # Note: audit_logs is append-only for enterpriseos_runtime; its actor_user_id FK
        # uses ON DELETE RESTRICT, so test users referenced by audit_logs remain or
        # are cleaned only if unreferenced.
        async with session_factory() as session:
            referenced_ids = set(
                (
                    await session.execute(
                        select(AuditLog.actor_user_id).where(
                            AuditLog.actor_user_id.in_(created_user_ids)
                        )
                    )
                )
                .scalars()
                .all()
            )
            deletable = [uid for uid in created_user_ids if uid not in referenced_ids]
            if deletable:
                await session.execute(
                    delete(UserDepartment).where(UserDepartment.user_id.in_(deletable))
                )
                await session.execute(delete(UserRole).where(UserRole.user_id.in_(deletable)))
                await session.execute(delete(User).where(User.id.in_(deletable)))
                await session.commit()
        await engine.dispose()


async def test_unauthenticated_requests_fail_closed(
    identity_env: dict[str, object],
) -> None:
    """All identity endpoints must return 401 when ActorContext is not provided."""
    app = identity_env["app"]
    app.dependency_overrides.pop(get_actor_context, None)  # type: ignore[attr-defined]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        for method, path in (
            ("GET", "/api/v1/users"),
            ("POST", "/api/v1/users"),
            ("GET", "/api/v1/roles"),
            ("GET", "/api/v1/departments"),
        ):
            resp = await client.request(method, path)
            assert resp.status_code == 401


async def test_admin_create_user_validation_and_sanitization(
    identity_env: dict[str, object],
) -> None:
    """Verify admin provisioning, unique EMP codes, duplicate email, and field sanitization."""
    app = identity_env["app"]
    admin_actor: ActorContext = identity_env["admin_actor"]  # type: ignore[assignment]
    employee_actor: ActorContext = identity_env["employee_actor"]  # type: ignore[assignment]
    dept_it: Department = identity_env["dept_it"]  # type: ignore[assignment]
    team_sec: Team = identity_env["team_sec"]  # type: ignore[assignment]
    suffix: str = identity_env["suffix"]  # type: ignore[assignment]
    created_ids: list[uuid.UUID] = identity_env["created_user_ids"]  # type: ignore[assignment]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # Non-admin cannot create accounts
        app.dependency_overrides[get_actor_context] = lambda: employee_actor  # type: ignore[attr-defined]
        forbidden = await client.post(
            "/api/v1/users",
            json={
                "email": f"blocked.{suffix}@enterpriseos.local",
                "full_name": "Blocked User",
                "role_names": [ROLE_EMPLOYEE],
                "primary_role": ROLE_EMPLOYEE,
                "department_id": str(dept_it.id),
            },
        )
        assert forbidden.status_code == 403

        # Extra privileged fields must be rejected by Pydantic extra="forbid"
        app.dependency_overrides[get_actor_context] = lambda: admin_actor  # type: ignore[attr-defined]
        rejected_extra = await client.post(
            "/api/v1/users",
            json={
                "email": f"extra.{suffix}@enterpriseos.local",
                "full_name": "Extra Field",
                "role_names": [ROLE_EMPLOYEE],
                "primary_role": ROLE_EMPLOYEE,
                "department_id": str(dept_it.id),
                "password_hash": "spoofed",
            },
        )
        assert rejected_extra.status_code == 422

        # Valid admin creation
        create_resp = await client.post(
            "/api/v1/users",
            json={
                "email": f"Alice.{suffix}@EnterpriseOS.local",
                "full_name": "Alice Mercer",
                "job_title": "Security Analyst",
                "role_names": [ROLE_EMPLOYEE, ROLE_MANAGER],
                "primary_role": ROLE_MANAGER,
                "department_id": str(dept_it.id),
                "team_id": str(team_sec.id),
            },
        )
        assert create_resp.status_code == 201
        body = create_resp.json()
        created_ids.append(uuid.UUID(body["id"]))
        assert body["employee_code"].startswith("EMP-")
        assert body["email"] == f"alice.{suffix}@enterpriseos.local"
        assert body["is_active"] is True
        assert body["must_change_password"] is True
        assert "password_hash" not in body
        assert "refresh_token_hash" not in body
        assert {r["name"]: r["is_primary"] for r in body["roles"]} == {
            ROLE_EMPLOYEE: False,
            ROLE_MANAGER: True,
        }

        # Case-insensitive duplicate email rejected
        dup_resp = await client.post(
            "/api/v1/users",
            json={
                "email": f"ALICE.{suffix}@enterpriseos.local",
                "full_name": "Duplicate Alice",
                "role_names": [ROLE_EMPLOYEE],
                "primary_role": ROLE_EMPLOYEE,
                "department_id": str(dept_it.id),
            },
        )
        assert dup_resp.status_code == 409

        # Second valid user gets a distinct employee_code
        second_resp = await client.post(
            "/api/v1/users",
            json={
                "email": f"bob.{suffix}@enterpriseos.local",
                "full_name": "Bob Stone",
                "role_names": [ROLE_EMPLOYEE],
                "primary_role": ROLE_EMPLOYEE,
                "department_id": str(dept_it.id),
            },
        )
        assert second_resp.status_code == 201
        second_body = second_resp.json()
        created_ids.append(uuid.UUID(second_body["id"]))
        assert second_body["employee_code"] != body["employee_code"]

        # Pagination & filtering
        list_resp = await client.get(
            "/api/v1/users",
            params={
                "q": f"alice.{suffix}",
                "department_id": str(dept_it.id),
                "limit": 10,
                "offset": 0,
            },
        )
        assert list_resp.status_code == 200
        list_body = list_resp.json()
        assert list_body["total"] == 1
        assert list_body["items"][0]["id"] == body["id"]
        assert "password_hash" not in list_body["items"][0]


async def test_role_escalation_and_department_team_guards(
    identity_env: dict[str, object],
) -> None:
    """Verify self-escalation rejection, non-admin role rejection, and dept/team checks."""
    app = identity_env["app"]
    admin_actor: ActorContext = identity_env["admin_actor"]  # type: ignore[assignment]
    employee_actor: ActorContext = identity_env["employee_actor"]  # type: ignore[assignment]
    dept_it: Department = identity_env["dept_it"]  # type: ignore[assignment]
    dept_hr: Department = identity_env["dept_hr"]  # type: ignore[assignment]
    team_rec: Team = identity_env["team_rec"]  # type: ignore[assignment]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # Non-admin cannot assign admin role (or any role)
        app.dependency_overrides[get_actor_context] = lambda: employee_actor  # type: ignore[attr-defined]
        non_admin_role = await client.put(
            f"/api/v1/users/{employee_actor.user_id}/roles",
            json={"role_names": [ROLE_EMPLOYEE, ROLE_ADMIN], "primary_role": ROLE_ADMIN},
        )
        assert non_admin_role.status_code == 403

        # Even an admin-shaped actor cannot self-escalate to a role they don't hold
        escalating_actor = ActorContext(
            user_id=employee_actor.user_id,
            role_names=frozenset({ROLE_ADMIN}),
            department_ids=frozenset({dept_it.id}),
        )
        # Test self-assignment of a role not in actor.role_names
        app.dependency_overrides[get_actor_context] = lambda: escalating_actor  # type: ignore[attr-defined]
        self_esc = await client.put(
            f"/api/v1/users/{employee_actor.user_id}/roles",
            json={"role_names": [ROLE_ADMIN, ROLE_MANAGER], "primary_role": ROLE_ADMIN},
        )
        assert self_esc.status_code == 403

        # Valid admin updates employee_actor's roles to multi-role
        app.dependency_overrides[get_actor_context] = lambda: admin_actor  # type: ignore[attr-defined]
        ok_roles = await client.put(
            f"/api/v1/users/{employee_actor.user_id}/roles",
            json={"role_names": [ROLE_EMPLOYEE, ROLE_MANAGER], "primary_role": ROLE_MANAGER},
        )
        assert ok_roles.status_code == 200
        assert {r["name"]: r["is_primary"] for r in ok_roles.json()["roles"]} == {
            ROLE_EMPLOYEE: False,
            ROLE_MANAGER: True,
        }

        # Department/team mismatch rejected (dept_it + team_rec from dept_hr)
        mismatch = await client.put(
            f"/api/v1/users/{employee_actor.user_id}/departments",
            json={
                "memberships": [
                    {
                        "department_id": str(dept_it.id),
                        "team_id": str(team_rec.id),
                        "is_primary": True,
                    }
                ]
            },
        )
        assert mismatch.status_code == 422

        # Multiple primary departments rejected by schema validation
        two_primaries = await client.put(
            f"/api/v1/users/{employee_actor.user_id}/departments",
            json={
                "memberships": [
                    {"department_id": str(dept_it.id), "is_primary": True},
                    {"department_id": str(dept_hr.id), "is_primary": True},
                ]
            },
        )
        assert two_primaries.status_code == 422

        # Valid primary + secondary department assignment
        ok_depts = await client.put(
            f"/api/v1/users/{employee_actor.user_id}/departments",
            json={
                "memberships": [
                    {"department_id": str(dept_it.id), "is_primary": True},
                    {
                        "department_id": str(dept_hr.id),
                        "team_id": str(team_rec.id),
                        "is_primary": False,
                    },
                ]
            },
        )
        assert ok_depts.status_code == 200
        assert sum(1 for d in ok_depts.json()["departments"] if d["is_primary"]) == 1


async def test_manager_cycles_and_account_lifecycle_and_audit(
    identity_env: dict[str, object],
) -> None:
    """Verify manager cycle/inactive checks, activation/deactivation, and audit logs."""
    app = identity_env["app"]
    admin_actor: ActorContext = identity_env["admin_actor"]  # type: ignore[assignment]
    dept_it: Department = identity_env["dept_it"]  # type: ignore[assignment]
    suffix: str = identity_env["suffix"]  # type: ignore[assignment]
    session_factory: async_sessionmaker[AsyncSession] = identity_env["session_factory"]  # type: ignore[assignment]
    created_ids: list[uuid.UUID] = identity_env["created_user_ids"]  # type: ignore[assignment]

    app.dependency_overrides[get_actor_context] = lambda: admin_actor  # type: ignore[attr-defined]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # Self-deactivation rejected
        self_deact = await client.post(f"/api/v1/users/{admin_actor.user_id}/deactivate")
        assert self_deact.status_code == 422

        # Create user A and user B (B reports to A)
        resp_a = await client.post(
            "/api/v1/users",
            json={
                "email": f"mgr.a.{suffix}@enterpriseos.local",
                "full_name": "Manager A",
                "role_names": [ROLE_MANAGER],
                "primary_role": ROLE_MANAGER,
                "department_id": str(dept_it.id),
            },
        )
        assert resp_a.status_code == 201
        user_a_id = resp_a.json()["id"]
        created_ids.append(uuid.UUID(user_a_id))

        resp_b = await client.post(
            "/api/v1/users",
            json={
                "email": f"emp.b.{suffix}@enterpriseos.local",
                "full_name": "Employee B",
                "manager_id": user_a_id,
                "role_names": [ROLE_EMPLOYEE],
                "primary_role": ROLE_EMPLOYEE,
                "department_id": str(dept_it.id),
            },
        )
        assert resp_b.status_code == 201
        user_b_id = resp_b.json()["id"]
        created_ids.append(uuid.UUID(user_b_id))

        # Self-manager rejected
        self_mgr = await client.patch(
            f"/api/v1/users/{user_a_id}",
            json={"manager_id": user_a_id},
        )
        assert self_mgr.status_code == 422

        # Reporting cycle (A -> B -> A) rejected
        cycle_mgr = await client.patch(
            f"/api/v1/users/{user_a_id}",
            json={"manager_id": user_b_id},
        )
        assert cycle_mgr.status_code == 422

        # Deactivate user A
        deact = await client.post(f"/api/v1/users/{user_a_id}/deactivate")
        assert deact.status_code == 200
        assert deact.json()["is_active"] is False
        assert deact.json()["deactivated_at"] is not None
        assert deact.json()["deactivated_by"] == str(admin_actor.user_id)

        # Inactive manager rejected when creating new user C
        inactive_mgr = await client.post(
            "/api/v1/users",
            json={
                "email": f"emp.c.{suffix}@enterpriseos.local",
                "full_name": "Employee C",
                "manager_id": user_a_id,
                "role_names": [ROLE_EMPLOYEE],
                "primary_role": ROLE_EMPLOYEE,
                "department_id": str(dept_it.id),
            },
        )
        assert inactive_mgr.status_code == 422

        # Reactivate user A
        react = await client.post(f"/api/v1/users/{user_a_id}/activate")
        assert react.status_code == 200
        assert react.json()["is_active"] is True
        assert react.json()["deactivated_at"] is None
        assert react.json()["deactivated_by"] is None

    # Verify audit events were recorded
    async with session_factory() as session:
        actions = (
            await session.execute(
                select(AuditLog.action).where(
                    AuditLog.resource_type == "user",
                    AuditLog.resource_id == user_a_id,
                )
            )
        ).scalars().all()
        assert "user.created" in actions
        assert "user.deactivated" in actions
        assert "user.activated" in actions


async def test_transaction_rollback_when_audit_fails(
    identity_env: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If AuditLog persistence fails, the entire user creation transaction must roll back."""
    admin_actor: ActorContext = identity_env["admin_actor"]  # type: ignore[assignment]
    dept_it: Department = identity_env["dept_it"]  # type: ignore[assignment]
    suffix: str = identity_env["suffix"]  # type: ignore[assignment]
    session_factory: async_sessionmaker[AsyncSession] = identity_env["session_factory"]  # type: ignore[assignment]

    async def _boom(self: AuditRepository, entry: AuditLog) -> AuditLog:
        raise RuntimeError("Simulated audit write failure")

    monkeypatch.setattr(AuditRepository, "record", _boom)

    from app.schemas.user import UserCreateRequest

    target_email = f"rollback.{suffix}@enterpriseos.local"
    async with session_factory() as session:
        service = UserService(session)
        with pytest.raises(RuntimeError, match="Simulated audit write failure"):
            await service.create_user(
                admin_actor,
                UserCreateRequest(
                    email=target_email,
                    full_name="Rollback User",
                    role_names=[ROLE_EMPLOYEE],
                    primary_role=ROLE_EMPLOYEE,
                    department_id=dept_it.id,
                ),
            )
        await session.rollback()

    async with session_factory() as session:
        persisted = (
            await session.execute(select(User).where(User.email == target_email))
        ).scalar_one_or_none()
        assert persisted is None
