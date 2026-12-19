"""Isolated database and migration tests for Phase 3.1 IT Service Desk foundation."""

import os
import subprocess
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models import Notification, SupportTicket, TicketComment, TicketEvent, User
from app.security.passwords import hash_initial_password
from sqlalchemy import select, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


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
        raise RuntimeError(
            f"Alembic {' '.join(args)} failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}"
        )


@pytest.fixture
async def isolated_tickets_db() -> AsyncIterator[dict[str, object]]:
    """Create a disposable PostgreSQL DB, test up/down/up, and drop it afterward."""
    settings = get_settings()
    base_mig = make_url(settings.migration_database_url_value)
    base_rt = make_url(settings.database_url_value)
    db_name = f"enterpriseos_test_3_1_{uuid7().hex[-8:]}"

    maint_engine = create_db_engine(
        base_mig.set(database="postgres").render_as_string(hide_password=False)
    )
    async with maint_engine.connect() as conn:
        conn_ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn_ac.execute(text(f"CREATE DATABASE {db_name} OWNER enterpriseos_app"))
        await conn_ac.execute(
            text(f"GRANT CONNECT ON DATABASE {db_name} TO enterpriseos_runtime")
        )

    iso_mig_url = base_mig.set(database=db_name).render_as_string(hide_password=False)
    iso_rt_url = base_rt.set(database=db_name).render_as_string(hide_password=False)

    # 1. Upgrade head -> Downgrade 0002 -> Upgrade head
    _run_alembic(iso_mig_url, "upgrade", "head")
    _run_alembic(iso_mig_url, "downgrade", "0002_identity_org")

    mig_engine = create_db_engine(iso_mig_url)
    async with mig_engine.connect() as conn:
        tables_after_down = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
            )
        ).scalars().all()
        assert "support_tickets" not in tables_after_down
        assert "ticket_comments" not in tables_after_down
        assert "ticket_events" not in tables_after_down
        assert "notifications" not in tables_after_down
        # Phase 2 tables preserved
        assert "users" in tables_after_down
        assert "audit_logs" in tables_after_down

    _run_alembic(iso_mig_url, "upgrade", "head")

    rt_engine = create_db_engine(iso_rt_url)
    factory = async_sessionmaker(
        bind=rt_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )

    try:
        yield {
            "mig_engine": mig_engine,
            "rt_engine": rt_engine,
            "factory": factory,
            "db_name": db_name,
        }
    finally:
        await rt_engine.dispose()
        await mig_engine.dispose()
        async with maint_engine.connect() as conn:
            conn_ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn_ac.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db AND pid <> pg_backend_pid()"
                ),
                {"db": db_name},
            )
            await conn_ac.execute(text(f"DROP DATABASE IF EXISTS {db_name}"))
        await maint_engine.dispose()


async def test_migration_indexes_constraints_and_permissions(
    isolated_tickets_db: dict[str, object],
) -> None:
    """Verify tables, indexes, trigger, and runtime privileges in isolated DB."""
    mig_engine = isolated_tickets_db["mig_engine"]
    rt_engine = isolated_tickets_db["rt_engine"]

    async with mig_engine.connect() as conn:  # type: ignore[attr-defined]
        tables = set(
            (
                await conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                )
            )
            .scalars()
            .all()
        )
        assert {
            "support_tickets",
            "ticket_comments",
            "ticket_events",
            "notifications",
        }.issubset(tables)

        indexes = set(
            (
                await conn.execute(
                    text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
                )
            )
            .scalars()
            .all()
        )
        assert {
            "ix_support_tickets_requester_status",
            "ix_support_tickets_assignee_status",
            "ix_support_tickets_status_priority_created",
            "ix_ticket_comments_ticket_created",
            "ix_ticket_events_ticket_created",
            "ix_notifications_user_read_created",
        }.issubset(indexes)

        triggers = set(
            (
                await conn.execute(
                    text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")
                )
            )
            .scalars()
            .all()
        )
        assert "trg_ticket_events_immutable" in triggers

        event_privs = sorted(
            (
                await conn.execute(
                    text(
                        "SELECT privilege_type FROM information_schema.role_table_grants "
                        "WHERE grantee = 'enterpriseos_runtime' AND table_name = 'ticket_events'"
                    )
                )
            )
            .scalars()
            .all()
        )
        assert event_privs == ["INSERT", "SELECT"]

    async with rt_engine.connect() as conn:  # type: ignore[attr-defined]
        with pytest.raises(ProgrammingError):
            async with conn.begin_nested():
                await conn.execute(text("CREATE TABLE public._fail_ticket_ddl (id int)"))


async def test_ticket_models_constraints_and_append_only_events(
    isolated_tickets_db: dict[str, object],
) -> None:
    """Verify UUIDv7 PKs, relationships, CHECK constraints, and ticket_events immutability."""
    factory: async_sessionmaker[AsyncSession] = isolated_tickets_db["factory"]  # type: ignore[assignment]

    async with factory() as session:
        requester = User(
            id=uuid7(),
            employee_code="EMP-TKT-0001",
            email="requester@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="Ticket Requester",
            is_active=True,
            must_change_password=False,
        )
        assignee = User(
            id=uuid7(),
            employee_code="EMP-TKT-0002",
            email="assignee@enterpriseos.local",
            password_hash=hash_initial_password(),
            full_name="IT Assignee",
            is_active=True,
            must_change_password=False,
        )
        session.add_all([requester, assignee])
        await session.flush()

        t1 = SupportTicket(
            id=uuid7(),
            requester_id=requester.id,
            assignee_id=assignee.id,
            title="Laptop VPN disconnects intermittently",
            description="VPN drops every 15 minutes on Windows 11 client.",
            category="network",
            priority="high",
            status="assigned",
            source="web",
            idempotency_key="idem-key-001",
        )
        t2 = SupportTicket(
            id=uuid7(),
            requester_id=requester.id,
            title="Request JetBrains license renewal",
            description="Annual IDE license expires next Friday.",
            category="software",
            priority="medium",
            status="open",
            source="assistant",
        )
        session.add_all([t1, t2])
        await session.flush()

        assert isinstance(t1.id, uuid.UUID) and t1.id.version == 7
        assert t1.ticket_number != t2.ticket_number

        c1 = TicketComment(
            id=uuid7(),
            ticket_id=t1.id,
            author_id=assignee.id,
            body="Investigating VPN gateway logs.",
            is_internal=True,
        )
        e1 = TicketEvent(
            id=uuid7(),
            ticket_id=t1.id,
            actor_id=requester.id,
            event_type="created",
            from_value=None,
            to_value="open",
        )
        n1 = Notification(
            id=uuid7(),
            user_id=requester.id,
            title="Ticket assigned",
            body="Your ticket has been assigned to IT.",
            category="ticket",
            resource_type="support_ticket",
            resource_id=str(t1.id),
        )
        session.add_all([c1, e1, n1])
        await session.commit()

        # Verify relationships
        loaded = (
            await session.execute(select(SupportTicket).where(SupportTicket.id == t1.id))
        ).scalar_one()
        assert loaded.requester_id == requester.id
        assert loaded.assignee_id == assignee.id

        # Invalid category rejected
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                session.add(
                    SupportTicket(
                        id=uuid7(),
                        requester_id=requester.id,
                        title="Valid title here",
                        description="Valid description of at least ten chars.",
                        category="invalid_cat",
                        priority="low",
                        status="open",
                    )
                )
                await session.flush()

        # Invalid priority rejected
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                session.add(
                    SupportTicket(
                        id=uuid7(),
                        requester_id=requester.id,
                        title="Valid title here",
                        description="Valid description of at least ten chars.",
                        category="other",
                        priority="urgent_invalid",
                        status="open",
                    )
                )
                await session.flush()

        # Invalid status rejected
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                session.add(
                    SupportTicket(
                        id=uuid7(),
                        requester_id=requester.id,
                        title="Valid title here",
                        description="Valid description of at least ten chars.",
                        category="other",
                        priority="low",
                        status="archived_invalid",
                    )
                )
                await session.flush()

        # Short title / description rejected
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                session.add(
                    SupportTicket(
                        id=uuid7(),
                        requester_id=requester.id,
                        title="Bad",
                        description="Valid description of at least ten chars.",
                        category="other",
                        priority="low",
                        status="open",
                    )
                )
                await session.flush()

        # Nonexistent requester FK rejected
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                session.add(
                    SupportTicket(
                        id=uuid7(),
                        requester_id=uuid7(),
                        title="Valid title here",
                        description="Valid description of at least ten chars.",
                        category="other",
                        priority="low",
                        status="open",
                    )
                )
                await session.flush()

        # ticket_events UPDATE, DELETE, and TRUNCATE denied for enterpriseos_runtime
        with pytest.raises(ProgrammingError):
            async with session.begin_nested():
                await session.execute(
                    text("UPDATE ticket_events SET to_value = 'tampered' WHERE id = :id"),
                    {"id": e1.id},
                )

        with pytest.raises(ProgrammingError):
            async with session.begin_nested():
                await session.execute(
                    text("DELETE FROM ticket_events WHERE id = :id"),
                    {"id": e1.id},
                )

        with pytest.raises(ProgrammingError):
            async with session.begin_nested():
                await session.execute(text("TRUNCATE TABLE ticket_events"))
