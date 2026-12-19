"""API integration tests for /api/v1/notifications (Phase 3.2.3)."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine, get_db_session
from app.core.ids import uuid7
from app.main import create_app
from app.models.identity import Department, Role, User, UserDepartment, UserRole, UserSession
from app.security.context import ROLE_ADMIN, ROLE_EMPLOYEE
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
async def notifications_api_env() -> AsyncIterator[dict[str, object]]:
    """Provision isolated IT admin and two employees with real JWTs on enterpriseos_demo."""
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

                def _mk_user(tag: str, *, must_change_password: bool = False) -> User:
                    return User(
                        id=uuid7(),
                        employee_code=f"EMP-NA-{tag}-{suffix}",
                        email=f"na.{tag.lower()}.{suffix}@enterpriseos.local",
                        password_hash=hash_initial_password(),
                        full_name=f"Notif API {tag}",
                        is_active=True,
                        must_change_password=must_change_password,
                    )

                it_admin = _mk_user("IT")
                emp1 = _mk_user("E1")
                emp2 = _mk_user("E2")
                temp_u = _mk_user("TEMP", must_change_password=True)
                session.add_all([it_admin, emp1, emp2, temp_u])
                await session.flush()

                session.add_all(
                    [
                        UserRole(
                            user_id=it_admin.id, role_id=roles[ROLE_ADMIN].id, is_primary=True
                        ),
                        UserRole(
                            user_id=emp1.id, role_id=roles[ROLE_EMPLOYEE].id, is_primary=True
                        ),
                        UserRole(
                            user_id=emp2.id, role_id=roles[ROLE_EMPLOYEE].id, is_primary=True
                        ),
                        UserRole(
                            user_id=temp_u.id, role_id=roles[ROLE_EMPLOYEE].id, is_primary=True
                        ),
                        UserDepartment(
                            user_id=it_admin.id, department_id=it_dept.id, is_primary=True
                        ),
                    ]
                )

                now = datetime.now(UTC)
                headers: dict[str, dict[str, str]] = {}
                for key, usr in [
                    ("it", it_admin),
                    ("e1", emp1),
                    ("e2", emp2),
                    ("temp", temp_u),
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
                    "it_id": it_admin.id,
                }
            finally:
                await session.close()
                await trans.rollback()
    finally:
        await engine.dispose()


async def test_notifications_api_auth_ownership_and_read_flows(
    notifications_api_env: dict[str, object],
) -> None:
    """Verify notification auth, user scoping, mark-read, mark-all-read, and 404 isolation."""
    app = notifications_api_env["app"]
    headers: dict[str, dict[str, str]] = notifications_api_env["headers"]  # type: ignore[assignment]
    it_id = notifications_api_env["it_id"]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"  # type: ignore[arg-type]
    ) as client:
        assert (await client.get("/api/v1/notifications")).status_code == 401
        assert (
            await client.get("/api/v1/notifications/unread-count", headers=headers["temp"])
        ).status_code == 403
        assert (
            await client.patch(
                "/api/v1/notifications/not-a-uuid/read", headers=headers["e1"]
            )
        ).status_code == 422

        # Create ticket for emp1 & emp2, then assign/comment as IT Admin to trigger notifications
        t1 = (
            await client.post(
                "/api/v1/tickets",
                headers=headers["e1"],
                json={
                    "title": "Monitor flickering",
                    "description": "External monitor flickers at 60Hz.",
                    "category": "hardware",
                },
            )
        ).json()["id"]
        t2 = (
            await client.post(
                "/api/v1/tickets",
                headers=headers["e2"],
                json={
                    "title": "Keyboard issue",
                    "description": "Spacebar key sticks intermittently.",
                    "category": "hardware",
                },
            )
        ).json()["id"]

        await client.patch(
            f"/api/v1/tickets/{t1}/assign",
            headers=headers["it"],
            json={"assignee_id": str(it_id)},
        )
        await client.post(
            f"/api/v1/tickets/{t1}/comments",
            headers=headers["it"],
            json={"body": "We are checking your cable."},
        )
        await client.patch(
            f"/api/v1/tickets/{t2}/assign",
            headers=headers["it"],
            json={"assignee_id": str(it_id)},
        )

        # Verify counts and isolation
        e1_count = await client.get(
            "/api/v1/notifications/unread-count", headers=headers["e1"]
        )
        assert e1_count.status_code == 200
        assert e1_count.json()["unread_count"] == 2

        e2_count = await client.get(
            "/api/v1/notifications/unread-count", headers=headers["e2"]
        )
        assert e2_count.json()["unread_count"] == 1

        e1_list = (
            await client.get("/api/v1/notifications", headers=headers["e1"])
        ).json()
        assert e1_list["total"] == 2
        n1_id = e1_list["items"][0]["id"]

        # Cross-user mark-read returns 404 and leaves e1 unread count intact
        assert (
            await client.patch(
                f"/api/v1/notifications/{n1_id}/read", headers=headers["e2"]
            )
        ).status_code == 404
        assert (
            await client.get(
                "/api/v1/notifications/unread-count", headers=headers["e1"]
            )
        ).json()["unread_count"] == 2

        # Owner marks one as read
        read_res = await client.patch(
            f"/api/v1/notifications/{n1_id}/read", headers=headers["e1"]
        )
        assert read_res.status_code == 200
        assert read_res.json()["is_read"] is True
        assert (
            await client.get(
                "/api/v1/notifications/unread-count", headers=headers["e1"]
            )
        ).json()["unread_count"] == 1

        # Owner marks all as read; e2 remains unaffected
        all_res = await client.post(
            "/api/v1/notifications/read-all", headers=headers["e1"]
        )
        assert all_res.status_code == 200
        assert all_res.json()["marked_count"] == 1
        assert (
            await client.get(
                "/api/v1/notifications/unread-count", headers=headers["e1"]
            )
        ).json()["unread_count"] == 0
        assert (
            await client.get(
                "/api/v1/notifications/unread-count", headers=headers["e2"]
            )
        ).json()["unread_count"] == 1
