"""Focused tests for Phase 3.2.1 Ticket/Notification repositories and schemas."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import Notification, SupportTicket, TicketComment, TicketEvent, User
from app.repositories import NotificationRepository, TicketRepository
from app.schemas import (
    TicketCategory,
    TicketCommentCreateRequest,
    TicketCreateRequest,
    TicketEventType,
    TicketListQuery,
    TicketPriority,
    TicketStatus,
)
from app.security.passwords import hash_initial_password
from pydantic import ValidationError
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest.fixture
async def demo_rolled_back_session() -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession on enterpriseos_demo wrapped in a rolled-back tx."""
    settings = get_settings()
    demo_url = make_url(settings.database_url_value).set(database="enterpriseos_demo")
    engine = create_db_engine(demo_url.render_as_string(hide_password=False))
    try:
        async with engine.connect() as conn:
            trans = await conn.begin()
            factory = async_sessionmaker(
                bind=conn,
                class_=AsyncSession,
                expire_on_commit=False,
                autoflush=False,
            )
            async with factory() as session:
                try:
                    yield session
                finally:
                    await trans.rollback()
    finally:
        await engine.dispose()


def test_ticket_and_comment_schemas_enforce_strict_validation() -> None:
    """Verify request schemas reject extra/privileged fields and invalid bounds."""
    with pytest.raises(ValidationError):
        TicketCreateRequest.model_validate(
            {
                "title": "Valid ticket title",
                "description": "Valid ticket description text",
                "category": "hardware",
                "requester_id": str(uuid7()),
            }
        )

    with pytest.raises(ValidationError):
        TicketCreateRequest.model_validate(
            {
                "title": "Hi",
                "description": "Valid ticket description text",
                "category": "hardware",
            }
        )

    with pytest.raises(ValidationError):
        TicketListQuery.model_validate({"limit": 101})

    with pytest.raises(ValidationError):
        TicketCommentCreateRequest.model_validate(
            {"body": "   ", "author_id": str(uuid7())}
        )

    valid = TicketCreateRequest(
        title="VPN disconnects",
        description="Corporate VPN drops every 10 minutes on Windows.",
        category=TicketCategory.NETWORK,
        priority=TicketPriority.HIGH,
    )
    assert valid.category == TicketCategory.NETWORK
    assert valid.priority == TicketPriority.HIGH


async def test_ticket_repository_scopes_internal_notes_and_idempotency(
    demo_rolled_back_session: AsyncSession,
) -> None:
    """Verify TicketRepository scoping, SQL internal-note filtering, and locking."""
    suffix = uuid7().hex[-8:]
    manager = User(
        id=uuid7(),
        employee_code=f"EMP-M-{suffix}",
        email=f"mgr.{suffix}@enterpriseos.local",
        password_hash=hash_initial_password(),
        full_name="Repo Test Manager",
        is_active=True,
    )
    report = User(
        id=uuid7(),
        employee_code=f"EMP-R-{suffix}",
        email=f"rep.{suffix}@enterpriseos.local",
        password_hash=hash_initial_password(),
        full_name="Repo Test Report",
        manager_id=manager.id,
        is_active=True,
    )
    other = User(
        id=uuid7(),
        employee_code=f"EMP-O-{suffix}",
        email=f"oth.{suffix}@enterpriseos.local",
        password_hash=hash_initial_password(),
        full_name="Repo Test Other",
        is_active=True,
    )
    demo_rolled_back_session.add_all([manager, report, other])
    await demo_rolled_back_session.flush()

    repo = TicketRepository(demo_rolled_back_session)
    t_report = await repo.create_ticket(
        SupportTicket(
            id=uuid7(),
            requester_id=report.id,
            title="Laptop battery drains rapidly",
            description="Battery drops from 100% to 10% in 20 minutes.",
            category=TicketCategory.HARDWARE,
            priority=TicketPriority.HIGH,
            status=TicketStatus.OPEN,
            idempotency_key=f"idem-{suffix}",
        )
    )
    t_other = await repo.create_ticket(
        SupportTicket(
            id=uuid7(),
            requester_id=other.id,
            title="Email alias request",
            description="Need a new alias for project communications.",
            category=TicketCategory.EMAIL,
            priority=TicketPriority.LOW,
            status=TicketStatus.OPEN,
        )
    )

    assert t_report.ticket_number > 0
    assert (await repo.get_by_id_for_update(t_report.id)) is not None
    assert (
        await repo.get_by_idempotency_key(
            requester_id=report.id, idempotency_key=f"idem-{suffix}"
        )
    ) is not None
    assert (
        await repo.get_by_idempotency_key(
            requester_id=other.id, idempotency_key=f"idem-{suffix}"
        )
    ) is None

    mgr_items, mgr_total = await repo.list_direct_report_tickets(
        manager_id=manager.id, include_own=False
    )
    assert mgr_total == 1
    assert [t.id for t in mgr_items] == [t_report.id]

    other_items, other_total = await repo.list_tickets(requester_id=other.id)
    assert other_total == 1
    assert [t.id for t in other_items] == [t_other.id]

    await repo.add_comment(
        TicketComment(
            id=uuid7(),
            ticket_id=t_report.id,
            author_id=report.id,
            body="Public user update",
            is_internal=False,
        )
    )
    await repo.add_comment(
        TicketComment(
            id=uuid7(),
            ticket_id=t_report.id,
            author_id=manager.id,
            body="Internal IT-only diagnostic note",
            is_internal=True,
        )
    )

    public_comments = await repo.list_comments(t_report.id, include_internal=False)
    assert [c.body for c in public_comments] == ["Public user update"]
    all_comments = await repo.list_comments(t_report.id, include_internal=True)
    assert len(all_comments) == 2

    await repo.add_event(
        TicketEvent(
            id=uuid7(),
            ticket_id=t_report.id,
            actor_id=report.id,
            event_type=TicketEventType.CREATED,
            to_value=TicketStatus.OPEN,
        )
    )
    await repo.add_event(
        TicketEvent(
            id=uuid7(),
            ticket_id=t_report.id,
            actor_id=report.id,
            event_type=TicketEventType.COMMENTED,
            to_value="public",
        )
    )
    await repo.add_event(
        TicketEvent(
            id=uuid7(),
            ticket_id=t_report.id,
            actor_id=manager.id,
            event_type=TicketEventType.COMMENTED,
            to_value="internal",
        )
    )
    public_events = await repo.list_events(t_report.id)
    assert [(e.event_type, e.to_value) for e in public_events] == [
        (TicketEventType.CREATED, TicketStatus.OPEN),
        (TicketEventType.COMMENTED, "public"),
    ]
    all_events = await repo.list_events(t_report.id, include_internal=True)
    assert len(all_events) == 3


async def test_notification_repository_user_scoping(
    demo_rolled_back_session: AsyncSession,
) -> None:
    """Verify NotificationRepository enforces user scoping on reads and updates."""
    suffix = uuid7().hex[-8:]
    u1 = User(
        id=uuid7(),
        employee_code=f"EMP-N1-{suffix}",
        email=f"n1.{suffix}@enterpriseos.local",
        password_hash=hash_initial_password(),
        full_name="Notif User One",
        is_active=True,
    )
    u2 = User(
        id=uuid7(),
        employee_code=f"EMP-N2-{suffix}",
        email=f"n2.{suffix}@enterpriseos.local",
        password_hash=hash_initial_password(),
        full_name="Notif User Two",
        is_active=True,
    )
    demo_rolled_back_session.add_all([u1, u2])
    await demo_rolled_back_session.flush()

    repo = NotificationRepository(demo_rolled_back_session)
    n1 = await repo.create_notification(
        Notification(
            id=uuid7(),
            user_id=u1.id,
            title="Ticket Updated",
            body="Your ticket was assigned.",
            category="ticket",
            resource_type="ticket",
            resource_id=str(uuid7()),
        )
    )
    await repo.create_notification(
        Notification(
            id=uuid7(),
            user_id=u1.id,
            title="Ticket Comment",
            body="A new comment was posted.",
            category="ticket",
        )
    )
    await repo.create_notification(
        Notification(
            id=uuid7(),
            user_id=u2.id,
            title="Other User Notif",
            body="Belongs to u2.",
            category="ticket",
        )
    )

    assert await repo.count_unread(u1.id) == 2
    assert await repo.count_unread(u2.id) == 1

    now = datetime.now(UTC)
    assert await repo.mark_as_read(notification_id=n1.id, user_id=u2.id, read_at=now) is None
    assert await repo.count_unread(u1.id) == 2

    marked = await repo.mark_as_read(notification_id=n1.id, user_id=u1.id, read_at=now)
    assert marked is not None and marked.is_read is True
    assert await repo.count_unread(u1.id) == 1

    bulk_count = await repo.mark_all_as_read(user_id=u1.id, read_at=now)
    assert bulk_count == 1
    assert await repo.count_unread(u1.id) == 0
    assert await repo.count_unread(u2.id) == 1
