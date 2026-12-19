"""API integration tests for /api/v1/tickets (Phase 3.2.3)."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.main import create_app
from app.models.identity import Department, Role, User, UserDepartment, UserRole, UserSession
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE, ROLE_MANAGER
from app.security.jwt import create_access_token
from app.security.passwords import hash_initial_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession


def _auth_header(user_id: uuid.UUID, session_id: uuid.UUID) -> dict[str, str]:
    token = create_access_token(
        user_id=user_id, session_id=session_id, settings=get_settings()
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def tickets_api_env() -> AsyncIterator[dict[str, object]]:
    """Provision isolated users, real JWT sessions, and FastAPI app on enterpriseos_demo."""
    settings = get_settings()
    demo_url = make_url(settings.database_url_value).set(database="enterpriseos_demo")
    engine = create_db_engine(demo_url.render_as_string(hide_password=False))
    try:
        async with engine.connect() as conn:
            trans = await conn.begin()
            session = AsyncSession(
                bind=conn,
                join_transaction_mode="create_savepoint",
                expire_on_commit=False,
                autoflush=False,
            )
            try:
                suffix = uuid7().hex[-8:]
                roles = {
                    r.name: r
                    for r in (await session.execute(select(Role))).scalars().all()
                }
                it_dept = (
                    await session.execute(
                        select(Department).where(Department.code == "IT")
                    )
                ).scalar_one()
                hr_dept = Department(
                    id=uuid7(),
                    name=f"HR-API-{suffix}",
                    code=f"HRAPI{suffix.upper()}",
                    is_active=True,
                )
                session.add(hr_dept)
                await session.flush()

                def _mk_user(
                    tag: str,
                    *,
                    manager_id: uuid.UUID | None = None,
                    is_active: bool = True,
                    must_change_password: bool = False,
                ) -> User:
                    return User(
                        id=uuid7(),
                        employee_code=f"EMP-TA-{tag}-{suffix}",
                        email=f"ta.{tag.lower()}.{suffix}@enterpriseos.local",
                        password_hash=hash_initial_password(),
                        full_name=f"API {tag}",
                        manager_id=manager_id,
                        is_active=is_active,
                        must_change_password=must_change_password,
                    )

                it_admin_1 = _mk_user("IT1")
                it_admin_2 = _mk_user("IT2")
                non_it_admin = _mk_user("NOIT")
                inactive_it_admin = _mk_user("INACT", is_active=False)
                manager = _mk_user("MGR")
                temp_user = _mk_user("TEMP", must_change_password=True)
                session.add_all(
                    [it_admin_1, it_admin_2, non_it_admin, inactive_it_admin, manager, temp_user]
                )
                await session.flush()

                report = _mk_user("REP", manager_id=manager.id)
                other_emp = _mk_user("OTH")
                session.add_all([report, other_emp])
                await session.flush()

                role_links = [
                    (it_admin_1.id, roles[ROLE_ADMIN].id),
                    (it_admin_2.id, roles[ROLE_ADMIN].id),
                    (non_it_admin.id, roles[ROLE_ADMIN].id),
                    (inactive_it_admin.id, roles[ROLE_ADMIN].id),
                    (manager.id, roles[ROLE_MANAGER].id),
                    (report.id, roles[ROLE_EMPLOYEE].id),
                    (other_emp.id, roles[ROLE_EMPLOYEE].id),
                    (temp_user.id, roles[ROLE_EMPLOYEE].id),
                ]
                dept_links = [
                    (it_admin_1.id, it_dept.id),
                    (it_admin_2.id, it_dept.id),
                    (inactive_it_admin.id, it_dept.id),
                    (non_it_admin.id, hr_dept.id),
                    (manager.id, hr_dept.id),
                    (report.id, hr_dept.id),
                    (other_emp.id, hr_dept.id),
                    (temp_user.id, hr_dept.id),
                ]
                session.add_all(
                    [
                        *[
                            UserRole(user_id=uid, role_id=rid, is_primary=True)
                            for uid, rid in role_links
                        ],
                        *[
                            UserDepartment(
                                user_id=uid, department_id=did, is_primary=True
                            )
                            for uid, did in dept_links
                        ],
                    ]
                )

                now = datetime.now(UTC)
                headers: dict[str, dict[str, str]] = {}
                for key, usr in [
                    ("it1", it_admin_1),
                    ("it2", it_admin_2),
                    ("non_it", non_it_admin),
                    ("mgr", manager),
                    ("rep", report),
                    ("oth", other_emp),
                    ("temp", temp_user),
                ]:
                    sid = uuid7()
                    session.add(
                        UserSession(
                            id=sid,
                            user_id=usr.id,
                            family_id=uuid7(),
                            refresh_token_hash=hash_refresh_token(
                                generate_refresh_token()
                            ),
                            expires_at=now + timedelta(days=1),
                        )
                    )
                    headers[key] = _auth_header(usr.id, sid)
                await session.commit()

                app = create_app()

                async def _override_db() -> AsyncIterator[AsyncSession]:
                    yield session

                app.dependency_overrides[get_db_session] = _override_db

                yield {
                    "app": app,
                    "headers": headers,
                    "it2_id": it_admin_2.id,
                    "non_it_id": non_it_admin.id,
                    "inactive_it_id": inactive_it_admin.id,
                }
            finally:
                await session.close()
                await trans.rollback()
    finally:
        await engine.dispose()


async def test_tickets_api_authentication_and_validation_gates(
    tickets_api_env: dict[str, object],
) -> None:
    """Verify 401 on missing/invalid JWT, 403 on forced password change, and 422 on bad input."""
    app = tickets_api_env["app"]
    headers: dict[str, dict[str, str]] = tickets_api_env["headers"]  # type: ignore[assignment]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        assert (await client.get("/api/v1/tickets")).status_code == 401
        assert (
            await client.get(
                "/api/v1/tickets",
                headers={"Authorization": "Bearer invalid.jwt.token"},
            )
        ).status_code == 401
        assert (
            await client.get("/api/v1/tickets", headers=headers["temp"])
        ).status_code == 403
        assert (
            await client.get("/api/v1/tickets/not-a-uuid", headers=headers["rep"])
        ).status_code == 422
        assert (
            await client.post(
                "/api/v1/tickets",
                headers=headers["rep"],
                json={
                    "title": "Valid ticket title",
                    "description": "Valid ticket description text",
                    "category": "software",
                    "requester_id": str(uuid7()),
                },
            )
        ).status_code == 422


async def test_tickets_api_roles_internal_notes_and_lifecycle(
    tickets_api_env: dict[str, object],
) -> None:
    """Verify Employee, Manager, IT-Admin flows, internal note isolation, and lifecycle."""
    app = tickets_api_env["app"]
    headers: dict[str, dict[str, str]] = tickets_api_env["headers"]  # type: ignore[assignment]
    it2_id = tickets_api_env["it2_id"]
    non_it_id = tickets_api_env["non_it_id"]
    inactive_it_id = tickets_api_env["inactive_it_id"]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        # Employee creates ticket
        create_res = await client.post(
            "/api/v1/tickets",
            headers=headers["rep"],
            json={
                "title": "Laptop WiFi drops",
                "description": "WiFi disconnects whenever resuming from sleep.",
                "category": "network",
                "priority": "high",
            },
        )
        assert create_res.status_code == 201
        ticket_id = create_res.json()["id"]
        assert create_res.json()["status"] == "open"

        # Employee lists own tickets & views own ticket
        rep_list = await client.get("/api/v1/tickets", headers=headers["rep"])
        assert len(rep_list.json()["items"]) == 1
        assert (
            await client.get(f"/api/v1/tickets/{ticket_id}", headers=headers["rep"])
        ).status_code == 200

        # Another employee cannot view or comment (IDOR -> 403)
        assert (
            await client.get(f"/api/v1/tickets/{ticket_id}", headers=headers["oth"])
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/tickets/{ticket_id}/comments",
                headers=headers["oth"],
                json={"body": "Unauthorized comment"},
            )
        ).status_code == 403

        # Employee can add public comment, cannot add internal note
        pub_res = await client.post(
            f"/api/v1/tickets/{ticket_id}/comments",
            headers=headers["rep"],
            json={"body": "Tried rebooting adapter."},
        )
        assert pub_res.status_code == 201
        assert (
            await client.post(
                f"/api/v1/tickets/{ticket_id}/comments",
                headers=headers["rep"],
                json={"body": "Internal attempt", "is_internal": True},
            )
        ).status_code == 403

        # Manager sees direct report's ticket, cannot comment or run IT-admin actions
        mgr_list = await client.get("/api/v1/tickets", headers=headers["mgr"])
        assert len(mgr_list.json()["items"]) == 1
        assert (
            await client.get(f"/api/v1/tickets/{ticket_id}", headers=headers["mgr"])
        ).status_code == 200
        assert (
            await client.post(
                f"/api/v1/tickets/{ticket_id}/comments",
                headers=headers["mgr"],
                json={"body": "Manager comment"},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/tickets/{ticket_id}/priority",
                headers=headers["mgr"],
                json={"priority": "critical"},
            )
        ).status_code == 403

        # Non-IT admin rejected from IT-admin actions
        assert (
            await client.patch(
                f"/api/v1/tickets/{ticket_id}/priority",
                headers=headers["non_it"],
                json={"priority": "critical"},
            )
        ).status_code == 403

        # IT Admin assignment restrictions & valid assignment
        assert (
            await client.patch(
                f"/api/v1/tickets/{ticket_id}/assign",
                headers=headers["it1"],
                json={"assignee_id": str(non_it_id)},
            )
        ).status_code == 422
        assert (
            await client.patch(
                f"/api/v1/tickets/{ticket_id}/assign",
                headers=headers["it1"],
                json={"assignee_id": str(inactive_it_id)},
            )
        ).status_code == 422

        assign_res = await client.patch(
            f"/api/v1/tickets/{ticket_id}/assign",
            headers=headers["it1"],
            json={"assignee_id": str(it2_id)},
        )
        assert assign_res.status_code == 200
        assert assign_res.json()["status"] == "assigned"

        # IT Admin priority & internal note
        prio_res = await client.patch(
            f"/api/v1/tickets/{ticket_id}/priority",
            headers=headers["it1"],
            json={"priority": "critical"},
        )
        assert prio_res.status_code == 200
        assert prio_res.json()["priority"] == "critical"

        internal_body = "INTERNAL: Replace Intel AX210 driver"
        note_res = await client.post(
            f"/api/v1/tickets/{ticket_id}/comments",
            headers=headers["it1"],
            json={"body": internal_body, "is_internal": True},
        )
        assert note_res.status_code == 201
        assert note_res.json()["is_internal"] is True

        # Internal note visible to IT Admin, NEVER visible to Employee or Manager
        it_detail = (
            await client.get(f"/api/v1/tickets/{ticket_id}", headers=headers["it1"])
        ).json()
        assert len(it_detail["comments"]) == 2
        rep_detail = (
            await client.get(f"/api/v1/tickets/{ticket_id}", headers=headers["rep"])
        ).json()
        mgr_detail = (
            await client.get(f"/api/v1/tickets/{ticket_id}", headers=headers["mgr"])
        ).json()
        assert len(rep_detail["comments"]) == 1
        assert len(mgr_detail["comments"]) == 1
        assert internal_body not in str(rep_detail)
        assert internal_body not in str(mgr_detail)
        assert any(
            e["event_type"] == "commented" and e["to_value"] == "internal"
            for e in it_detail["events"]
        )
        assert not any(
            e["event_type"] == "commented" and e["to_value"] == "internal"
            for e in rep_detail["events"]
        )
        assert not any(
            e["event_type"] == "commented" and e["to_value"] == "internal"
            for e in mgr_detail["events"]
        )

        # Lifecycle transitions & invalid transitions
        assert (
            await client.patch(
                f"/api/v1/tickets/{ticket_id}/status",
                headers=headers["it1"],
                json={"status": "closed"},
            )
        ).status_code == 422

        for actor_key, next_status in [
            ("it1", "in_progress"),
            ("it1", "waiting_for_employee"),
            ("rep", "in_progress"),
            ("it1", "resolved"),
            ("rep", "closed"),
        ]:
            res = await client.patch(
                f"/api/v1/tickets/{ticket_id}/status",
                headers=headers[actor_key],
                json={"status": next_status},
            )
            assert res.status_code == 200
            assert res.json()["status"] == next_status

        # Events endpoint: Employee & Manager exclude internal-comment events; IT Admin sees all
        events_res = await client.get(
            f"/api/v1/tickets/{ticket_id}/events", headers=headers["rep"]
        )
        assert events_res.status_code == 200
        assert not any(
            e["event_type"] == "commented" and e["to_value"] == "internal"
            for e in events_res.json()
        )
        mgr_events_res = await client.get(
            f"/api/v1/tickets/{ticket_id}/events", headers=headers["mgr"]
        )
        assert mgr_events_res.status_code == 200
        assert not any(
            e["event_type"] == "commented" and e["to_value"] == "internal"
            for e in mgr_events_res.json()
        )
        it_events_res = await client.get(
            f"/api/v1/tickets/{ticket_id}/events", headers=headers["it1"]
        )
        assert it_events_res.status_code == 200
        assert any(
            e["event_type"] == "commented" and e["to_value"] == "internal"
            for e in it_events_res.json()
        )
        assert (
            await client.get(
                f"/api/v1/tickets/{ticket_id}/events", headers=headers["oth"]
            )
        ).status_code == 403
