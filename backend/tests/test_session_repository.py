"""Repository tests for Sub-Milestone 2.3.2.3 — SessionRepository & locking."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from app.core.config import get_settings
from app.core.database import create_db_engine
from app.core.ids import uuid7
from app.models.identity import User, UserSession
from app.repositories.session_repository import SessionRepository
from app.security.passwords import hash_initial_password
from app.security.tokens import generate_refresh_token, hash_refresh_token
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest.fixture
async def session_repo_env() -> AsyncIterator[dict[str, object]]:
    """Create a disposable runtime user and clean up test sessions afterward."""
    settings = get_settings()
    engine = create_db_engine(settings.database_url_value)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    suffix = uuid7().hex[-8:]
    user_id = uuid7()

    async with factory() as session:
        session.add(
            User(
                id=user_id,
                employee_code=f"EMP-SESS-{suffix}",
                email=f"sess.{suffix}@enterpriseos.local",
                password_hash=hash_initial_password(),
                full_name="Session Test User",
                is_active=True,
                must_change_password=False,
            )
        )
        await session.commit()

    try:
        yield {"factory": factory, "user_id": user_id}
    finally:
        async with factory() as session:
            await session.execute(delete(UserSession).where(UserSession.user_id == user_id))
            await session.execute(delete(User).where(User.id == user_id))
            await session.commit()
        await engine.dispose()


async def test_session_create_lookup_rotation_and_revocation(
    session_repo_env: dict[str, object],
) -> None:
    """Verify SessionRepository CRUD, expiration, family revocation, and user revocation."""
    factory: async_sessionmaker[AsyncSession] = session_repo_env["factory"]  # type: ignore[assignment]
    user_id: uuid.UUID = session_repo_env["user_id"]  # type: ignore[assignment]
    now = datetime.now(UTC)
    family_id = uuid7()

    t1 = generate_refresh_token()
    h1 = hash_refresh_token(t1)
    t2 = generate_refresh_token()
    h2 = hash_refresh_token(t2)

    async with factory() as session:
        repo = SessionRepository(session)
        s1 = await repo.create_session(
            user_id=user_id,
            refresh_token_hash=h1,
            family_id=family_id,
            expires_at=now + timedelta(days=7),
            user_agent="pytest-agent",
            ip_address="127.0.0.1",
        )
        assert await repo.get_active_by_id(s1.id, now=now) is not None

        # Rotate s1 -> s2
        locked = await repo.get_by_refresh_hash_for_update(h1)
        assert locked is not None and locked.id == s1.id
        s2 = await repo.create_session(
            user_id=user_id,
            refresh_token_hash=h2,
            family_id=family_id,
            expires_at=now + timedelta(days=7),
        )
        await repo.mark_replaced(locked, replaced_by_id=s2.id, revoked_at=now)
        await session.commit()

        assert await repo.get_active_by_id(s1.id, now=now) is None
        assert await repo.get_active_by_id(s2.id, now=now) is not None

        # Expired session is not active
        expired = await repo.create_session(
            user_id=user_id,
            refresh_token_hash=hash_refresh_token(generate_refresh_token()),
            family_id=uuid7(),
            expires_at=now - timedelta(seconds=1),
        )
        assert await repo.get_active_by_id(expired.id, now=now) is None

        # Revoke family revokes active s2
        revoked_count = await repo.revoke_family(family_id, revoked_at=now)
        assert revoked_count == 1
        assert await repo.get_active_by_id(s2.id, now=now) is None

        # Revoke all except one
        keep = await repo.create_session(
            user_id=user_id,
            refresh_token_hash=hash_refresh_token(generate_refresh_token()),
            family_id=uuid7(),
            expires_at=now + timedelta(days=7),
        )
        drop = await repo.create_session(
            user_id=user_id,
            refresh_token_hash=hash_refresh_token(generate_refresh_token()),
            family_id=uuid7(),
            expires_at=now + timedelta(days=7),
        )
        revoked_others = await repo.revoke_all_for_user(
            user_id, revoked_at=now, exclude_session_id=keep.id
        )
        assert revoked_others >= 1
        assert await repo.get_active_by_id(keep.id, now=now) is not None
        assert await repo.get_active_by_id(drop.id, now=now) is None
        await session.commit()
