"""Comprehensive service, authorization, lifecycle, and audit tests for Phase 3.2.2."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models.audit import AuditLog
from app.models.identity import Department, Role, User, UserDepartment, UserRole
from app.models.notifications import Notification
from app.models.tickets import SupportTicket, TicketComment, TicketEvent
from app.schemas import (
    TicketAssignRequest,
    TicketCategory,
    TicketCommentCreateRequest,
    TicketCreateRequest,
    TicketListQuery,
    TicketPriority,
    TicketPriorityUpdateRequest,
    TicketStatus,
    TicketStatusUpdateRequest,
)
from app.security.context import (
    ROLE_ADMIN,
    ROLE_EMPLOYEE,
    ROLE_MANAGER,
    ActorContext,
)
from app.security.passwords import hash_initial_password
from app.services import TicketAuthorizationService, TicketService
from app.services.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from sqlalchemy import select
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def ticket_service_env() -> AsyncIterator[dict[str, object]]:
    """Provision isolated users/roles/departments in a rolled-back savepoint session."""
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
                    name=f"HR-{suffix}",
                    code=f"HR{suffix.upper()}",
                    is_active=True,
                )
                session.add(hr_dept)
                await session.flush()

                def _mk_user(
                    tag: str, *, manager_id: uuid.UUID | None = None, is_active: bool = True
                ) -> User:
                    return User(
                        id=uuid7(),
                        employee_code=f"EMP-{tag}-{suffix}",
                        email=f"{tag.lower()}.{suffix}@enterpriseos.local",
                        password_hash=hash_initial_password(),
                        full_name=f"Test {tag}",
                        manager_id=manager_id,
                        is_active=is_active,
                        must_change_password=False,
                    )

                it_admin_1 = _mk_user("IT1")
                it_admin_2 = _mk_user("IT2")
                non_it_admin = _mk_user("NOIT")
                inactive_it_admin = _mk_user("INACT", is_active=False)
                manager = _mk_user("MGR")
                session.add_all([it_admin_1, it_admin_2, non_it_admin, inactive_it_admin, manager])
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
                ]
                dept_links = [
                    (it_admin_1.id, it_dept.id),
                    (it_admin_2.id, it_dept.id),
                    (inactive_it_admin.id, it_dept.id),
                    (non_it_admin.id, hr_dept.id),
                    (manager.id, hr_dept.id),
                    (report.id, hr_dept.id),
                    (other_emp.id, hr_dept.id),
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
                await session.commit()

                yield {
                    "session": session,
                    "it_dept": it_dept,
                    "it_admin_1": it_admin_1,
                    "it_admin_2": it_admin_2,
                    "non_it_admin": non_it_admin,
                    "inactive_it_admin": inactive_it_admin,
                    "manager": manager,
                    "report": report,
                    "other_emp": other_emp,
                    "it_admin_1_ctx": ActorContext(
                        user_id=it_admin_1.id,
                        role_names=frozenset({ROLE_ADMIN}),
                        department_ids=frozenset({it_dept.id}),
                    ),
                    "it_admin_2_ctx": ActorContext(
                        user_id=it_admin_2.id,
                        role_names=frozenset({ROLE_ADMIN}),
                        department_ids=frozenset({it_dept.id}),
                    ),
                    # Forged/stale contexts claiming admin & IT dept
                    "non_it_admin_ctx": ActorContext(
                        user_id=non_it_admin.id,
                        role_names=frozenset({ROLE_ADMIN}),
                        department_ids=frozenset({it_dept.id}),
                    ),
                    "inactive_it_admin_ctx": ActorContext(
                        user_id=inactive_it_admin.id,
                        role_names=frozenset({ROLE_ADMIN}),
                        department_ids=frozenset({it_dept.id}),
                    ),
                    "manager_ctx": ActorContext(
                        user_id=manager.id,
                        role_names=frozenset({ROLE_MANAGER}),
                        department_ids=frozenset({hr_dept.id}),
                    ),
                    "report_ctx": ActorContext(
                        user_id=report.id,
                        role_names=frozenset({ROLE_EMPLOYEE}),
                        department_ids=frozenset({hr_dept.id}),
                    ),
                    "other_emp_ctx": ActorContext(
                        user_id=other_emp.id,
                        role_names=frozenset({ROLE_EMPLOYEE}),
                        department_ids=frozenset({hr_dept.id}),
                    ),
                }
            finally:
                await session.close()
                await trans.rollback()
    finally:
        await engine.dispose()


async def test_authorization_idor_manager_scope_and_live_it_admin_checks(
    ticket_service_env: dict[str, object],
) -> None:
    """Verify RBAC, IDOR prevention, manager read-only scope, and live DB IT-admin checks."""
    session: AsyncSession = ticket_service_env["session"]  # type: ignore[assignment]
    svc = TicketService(session)
    report_ctx: ActorContext = ticket_service_env["report_ctx"]  # type: ignore[assignment]
    other_ctx: ActorContext = ticket_service_env["other_emp_ctx"]  # type: ignore[assignment]
    mgr_ctx: ActorContext = ticket_service_env["manager_ctx"]  # type: ignore[assignment]
    it1_ctx: ActorContext = ticket_service_env["it_admin_1_ctx"]  # type: ignore[assignment]
    non_it_ctx: ActorContext = ticket_service_env["non_it_admin_ctx"]  # type: ignore[assignment]
    inactive_ctx: ActorContext = ticket_service_env["inactive_it_admin_ctx"]  # type: ignore[assignment]

    t_rep = await svc.create_ticket(
        report_ctx,
        TicketCreateRequest(
            title="Report VPN issue",
            description="VPN fails with TLS handshake timeout.",
            category=TicketCategory.NETWORK,
            priority=TicketPriority.HIGH,
        ),
    )
    t_oth = await svc.create_ticket(
        other_ctx,
        TicketCreateRequest(
            title="Other employee printer issue",
            description="Floor 3 printer is offline since morning.",
            category=TicketCategory.HARDWARE,
        ),
    )

    # Employee IDOR prevention
    with pytest.raises(AuthorizationError):
        await svc.get_ticket(other_ctx, t_rep.id)
    with pytest.raises(AuthorizationError):
        await svc.add_comment(
            other_ctx, t_rep.id, TicketCommentCreateRequest(body="Hijack attempt")
        )

    # Manager sees report's ticket, NOT other employee's ticket, and is read-only on report's ticket
    mgr_list = await svc.list_tickets(mgr_ctx, TicketListQuery())
    assert [i.id for i in mgr_list.items] == [t_rep.id]
    mgr_view = await svc.get_ticket(mgr_ctx, t_rep.id)
    assert mgr_view.id == t_rep.id
    with pytest.raises(AuthorizationError):
        await svc.get_ticket(mgr_ctx, t_oth.id)
    with pytest.raises(AuthorizationError):
        await svc.add_comment(
            mgr_ctx, t_rep.id, TicketCommentCreateRequest(body="Manager comment")
        )

    # Inactive or non-IT admin rejected despite ActorContext claims
    for bad_admin_ctx in (non_it_ctx, inactive_ctx, mgr_ctx, report_ctx):
        with pytest.raises(AuthorizationError):
            await svc.update_priority(
                bad_admin_ctx,
                t_rep.id,
                TicketPriorityUpdateRequest(priority=TicketPriority.CRITICAL),
            )

    # Active IT Admin sees all tickets
    it_list = await svc.list_tickets(it1_ctx, TicketListQuery())
    assert {t_rep.id, t_oth.id}.issubset({i.id for i in it_list.items})


async def test_internal_notes_isolated_from_employees_and_managers(
    ticket_service_env: dict[str, object],
) -> None:
    """Verify internal notes are IT-admin only and never leaked to requester or manager."""
    session: AsyncSession = ticket_service_env["session"]  # type: ignore[assignment]
    svc = TicketService(session)
    report_ctx: ActorContext = ticket_service_env["report_ctx"]  # type: ignore[assignment]
    mgr_ctx: ActorContext = ticket_service_env["manager_ctx"]  # type: ignore[assignment]
    it1_ctx: ActorContext = ticket_service_env["it_admin_1_ctx"]  # type: ignore[assignment]

    ticket = await svc.create_ticket(
        report_ctx,
        TicketCreateRequest(
            title="SSO login loop",
            description="Browser redirects continuously during SSO login.",
            category=TicketCategory.ACCOUNT_ACCESS,
        ),
    )

    with pytest.raises(AuthorizationError):
        await svc.add_comment(
            report_ctx,
            ticket.id,
            TicketCommentCreateRequest(body="Trying internal", is_internal=True),
        )
    with pytest.raises(AuthorizationError):
        await svc.add_comment(
            mgr_ctx,
            ticket.id,
            TicketCommentCreateRequest(body="Mgr internal", is_internal=True),
        )

    await svc.add_comment(
        report_ctx,
        ticket.id,
        TicketCommentCreateRequest(body="Public update from employee", is_internal=False),
    )
    internal_note = "INTERNAL: Reset user SAML cache"
    await svc.add_comment(
        it1_ctx,
        ticket.id,
        TicketCommentCreateRequest(body=internal_note, is_internal=True),
    )

    assert [c.body for c in (await svc.get_ticket(report_ctx, ticket.id)).comments] == [
        "Public update from employee"
    ]
    assert [c.body for c in (await svc.get_ticket(mgr_ctx, ticket.id)).comments] == [
        "Public update from employee"
    ]
    assert len((await svc.get_ticket(it1_ctx, ticket.id)).comments) == 2

    # Ensure internal note body is NOT leaked in audit_logs or notifications
    audits = (
        await session.execute(
            select(AuditLog).where(AuditLog.resource_id == str(ticket.id))
        )
    ).scalars().all()
    for entry in audits:
        assert internal_note not in str(entry.details)
    notifs = (
        await session.execute(
            select(Notification).where(Notification.resource_id == str(ticket.id))
        )
    ).scalars().all()
    assert notifs == []


async def test_lifecycle_assignment_and_requester_transitions(
    ticket_service_env: dict[str, object],
) -> None:
    """Verify approved lifecycle, assignment restrictions, and invalid transitions."""
    session: AsyncSession = ticket_service_env["session"]  # type: ignore[assignment]
    svc = TicketService(session)
    report_ctx: ActorContext = ticket_service_env["report_ctx"]  # type: ignore[assignment]
    it1_ctx: ActorContext = ticket_service_env["it_admin_1_ctx"]  # type: ignore[assignment]
    it2: User = ticket_service_env["it_admin_2"]  # type: ignore[assignment]
    non_it: User = ticket_service_env["non_it_admin"]  # type: ignore[assignment]
    inactive_it: User = ticket_service_env["inactive_it_admin"]  # type: ignore[assignment]

    ticket = await svc.create_ticket(
        report_ctx,
        TicketCreateRequest(
            title="Workstation disk full",
            description="C drive has less than 500MB free space.",
            category=TicketCategory.HARDWARE,
        ),
    )

    # Invalid direct transition open -> closed
    with pytest.raises(ValidationError):
        await svc.transition_status(
            it1_ctx, ticket.id, TicketStatusUpdateRequest(status=TicketStatus.CLOSED)
        )

    # Assignment restrictions: non-IT admin, inactive IT admin, missing user
    with pytest.raises(ValidationError):
        await svc.assign_ticket(
            it1_ctx, ticket.id, TicketAssignRequest(assignee_id=non_it.id)
        )
    with pytest.raises(ValidationError):
        await svc.assign_ticket(
            it1_ctx, ticket.id, TicketAssignRequest(assignee_id=inactive_it.id)
        )
    with pytest.raises(NotFoundError):
        await svc.assign_ticket(
            it1_ctx, ticket.id, TicketAssignRequest(assignee_id=uuid7())
        )

    # Valid assignment moves open -> assigned
    assigned = await svc.assign_ticket(
        it1_ctx, ticket.id, TicketAssignRequest(assignee_id=it2.id)
    )
    assert assigned.status == TicketStatus.ASSIGNED
    assert assigned.assignee is not None and assigned.assignee.id == it2.id

    # IT Admin moves assigned -> in_progress -> waiting_for_employee
    in_prog = await svc.transition_status(
        it1_ctx, ticket.id, TicketStatusUpdateRequest(status=TicketStatus.IN_PROGRESS)
    )
    assert in_prog.status == TicketStatus.IN_PROGRESS

    waiting = await svc.transition_status(
        it1_ctx,
        ticket.id,
        TicketStatusUpdateRequest(status=TicketStatus.WAITING_FOR_EMPLOYEE),
    )
    assert waiting.status == TicketStatus.WAITING_FOR_EMPLOYEE

    # Requester allowed: waiting_for_employee -> in_progress
    resumed = await svc.transition_status(
        report_ctx, ticket.id, TicketStatusUpdateRequest(status=TicketStatus.IN_PROGRESS)
    )
    assert resumed.status == TicketStatus.IN_PROGRESS

    # Requester forbidden from resolving directly
    with pytest.raises(AuthorizationError):
        await svc.transition_status(
            report_ctx, ticket.id, TicketStatusUpdateRequest(status=TicketStatus.RESOLVED)
        )

    # IT Admin resolves (sets resolved_at)
    resolved = await svc.transition_status(
        it1_ctx, ticket.id, TicketStatusUpdateRequest(status=TicketStatus.RESOLVED)
    )
    assert resolved.status == TicketStatus.RESOLVED
    assert resolved.resolved_at is not None

    # resolved -> in_progress is strictly forbidden
    with pytest.raises(ValidationError):
        await svc.transition_status(
            it1_ctx, ticket.id, TicketStatusUpdateRequest(status=TicketStatus.IN_PROGRESS)
        )

    # Requester allowed: resolved -> closed (sets closed_at)
    closed = await svc.transition_status(
        report_ctx, ticket.id, TicketStatusUpdateRequest(status=TicketStatus.CLOSED)
    )
    assert closed.status == TicketStatus.CLOSED
    assert closed.closed_at is not None

    # closed is terminal
    with pytest.raises(ValidationError):
        await svc.transition_status(
            it1_ctx, ticket.id, TicketStatusUpdateRequest(status=TicketStatus.IN_PROGRESS)
        )


async def test_idempotency_concurrency_and_audit_rollback(
    ticket_service_env: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify idempotency, FOR UPDATE concurrency safety, and atomic audit rollback."""
    session: AsyncSession = ticket_service_env["session"]  # type: ignore[assignment]
    svc = TicketService(session)
    report_ctx: ActorContext = ticket_service_env["report_ctx"]  # type: ignore[assignment]
    other_ctx: ActorContext = ticket_service_env["other_emp_ctx"]  # type: ignore[assignment]
    it1_ctx: ActorContext = ticket_service_env["it_admin_1_ctx"]  # type: ignore[assignment]
    it2: User = ticket_service_env["it_admin_2"]  # type: ignore[assignment]
    it2_id = it2.id

    key = f"req-key-{uuid7().hex[-8:]}"
    req = TicketCreateRequest(
        title="Idempotent ticket request",
        description="Testing duplicate request handling on create.",
        category=TicketCategory.SOFTWARE,
        idempotency_key=key,
    )
    t1 = await svc.create_ticket(report_ctx, req)
    t2 = await svc.create_ticket(report_ctx, req)
    assert t1.id == t2.id
    assert len(t2.events) == 1

    with pytest.raises(ConflictError):
        await svc.create_ticket(other_ctx, req)

    # Concurrent transition check via asyncio.gather (only valid single progression allowed)
    await svc.assign_ticket(it1_ctx, t1.id, TicketAssignRequest(assignee_id=it2.id))
    results = await asyncio.gather(
        svc.transition_status(
            it1_ctx, t1.id, TicketStatusUpdateRequest(status=TicketStatus.IN_PROGRESS)
        ),
        svc.transition_status(
            it1_ctx, t1.id, TicketStatusUpdateRequest(status=TicketStatus.IN_PROGRESS)
        ),
        return_exceptions=True,
    )
    successes = [r for r in results if not isinstance(r, BaseException)]
    failures = [r for r in results if isinstance(r, ValidationError)]
    assert len(successes) == 1
    assert len(failures) == 1

    # Audit failure rolls back ticket creation atomically
    async def _boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Simulated audit write failure")

    monkeypatch.setattr(svc._audit, "log_event", _boom)
    with pytest.raises(RuntimeError, match="Simulated audit write failure"):
        await svc.create_ticket(
            report_ctx,
            TicketCreateRequest(
                title="Rollback ticket",
                description="Must be rolled back if audit fails.",
                category=TicketCategory.OTHER,
            ),
        )
    await session.rollback()
    persisted = (
        await session.execute(
            select(SupportTicket).where(SupportTicket.title == "Rollback ticket")
        )
    ).scalar_one_or_none()
    assert persisted is None
    assert await TicketAuthorizationService(session).is_active_it_admin(it2_id)
    assert (
        await session.execute(
            select(TicketComment).where(TicketComment.ticket_id == t1.id)
        )
    ).scalars().all() == []
    assert (
        len(
            (
                await session.execute(
                    select(TicketEvent).where(TicketEvent.ticket_id == t1.id)
                )
            )
            .scalars()
            .all()
        )
        == 4
    )
