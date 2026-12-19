"""Focused tests for Phase 3.2.2 NotificationService."""

from collections.abc import AsyncIterator

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models.identity import User
from app.security.context import ROLE_EMPLOYEE, ActorContext
from app.security.passwords import hash_initial_password
from app.services import NotificationService
from app.services.exceptions import NotFoundError
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def notification_service_env() -> AsyncIterator[dict[str, object]]:
    """Provision two isolated users inside a rolled-back savepoint session."""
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
                u1 = User(
                    id=uuid7(),
                    employee_code=f"EMP-NS1-{suffix}",
                    email=f"ns1.{suffix}@enterpriseos.local",
                    password_hash=hash_initial_password(),
                    full_name="Notif Service One",
                    is_active=True,
                )
                u2 = User(
                    id=uuid7(),
                    employee_code=f"EMP-NS2-{suffix}",
                    email=f"ns2.{suffix}@enterpriseos.local",
                    password_hash=hash_initial_password(),
                    full_name="Notif Service Two",
                    is_active=True,
                )
                session.add_all([u1, u2])
                await session.commit()
                yield {
                    "session": session,
                    "u1_ctx": ActorContext(
                        user_id=u1.id, role_names=frozenset({ROLE_EMPLOYEE})
                    ),
                    "u2_ctx": ActorContext(
                        user_id=u2.id, role_names=frozenset({ROLE_EMPLOYEE})
                    ),
                }
            finally:
                await session.close()
                await trans.rollback()
    finally:
        await engine.dispose()


async def test_notification_service_ownership_and_transactional_staging(
    notification_service_env: dict[str, object],
) -> None:
    """Verify notify_user does not commit independently and ownership is enforced."""
    session: AsyncSession = notification_service_env["session"]  # type: ignore[assignment]
    u1_ctx: ActorContext = notification_service_env["u1_ctx"]  # type: ignore[assignment]
    u2_ctx: ActorContext = notification_service_env["u2_ctx"]  # type: ignore[assignment]

    svc = NotificationService(session)

    # notify_user stages in caller's transaction; rolling back discards it
    await svc.notify_user(
        user_id=u1_ctx.user_id,
        title="Uncommitted alert",
        body="Should disappear on rollback",
    )
    await session.rollback()
    assert (await svc.get_unread_count(u1_ctx)).unread_count == 0

    # Committed notifications
    n1 = await svc.notify_user(
        user_id=u1_ctx.user_id,
        title="Ticket Assigned",
        body="Ticket #101 assigned.",
        resource_id=str(uuid7()),
    )
    await svc.notify_user(
        user_id=u1_ctx.user_id,
        title="Ticket Resolved",
        body="Ticket #101 resolved.",
        resource_id=str(uuid7()),
    )
    await svc.notify_user(
        user_id=u2_ctx.user_id,
        title="Other User Alert",
        body="Belongs to u2.",
    )
    await session.commit()

    u1_list = await svc.list_notifications(u1_ctx)
    assert u1_list.total == 2
    assert u1_list.unread_count == 2

    # Cross-user access rejected
    with pytest.raises(NotFoundError):
        await svc.mark_as_read(u2_ctx, n1.id)

    marked = await svc.mark_as_read(u1_ctx, n1.id)
    assert marked.is_read is True
    assert (await svc.get_unread_count(u1_ctx)).unread_count == 1

    bulk = await svc.mark_all_as_read(u1_ctx)
    assert bulk.marked_count == 1
    assert (await svc.get_unread_count(u1_ctx)).unread_count == 0
    assert (await svc.get_unread_count(u2_ctx)).unread_count == 1
