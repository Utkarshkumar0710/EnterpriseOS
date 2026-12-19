"""Async repository for UserSession persistence, rotation locking, and revocation."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.models.identity import UserSession
from app.repositories.base import BaseRepository


class SessionRepository(BaseRepository[UserSession]):
    """Data-access repository for refresh-token sessions (no transaction commits)."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, UserSession)

    async def get_by_refresh_hash_for_update(
        self, refresh_token_hash: str
    ) -> UserSession | None:
        """Fetch a session by refresh_token_hash with a PostgreSQL FOR UPDATE row lock."""
        stmt = (
            select(UserSession)
            .where(UserSession.refresh_token_hash == refresh_token_hash)
            .with_for_update()
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active_by_id(
        self, session_id: uuid.UUID, *, now: datetime | None = None
    ) -> UserSession | None:
        """Fetch a session only if it is unrevoked and unexpired."""
        current_time = now or datetime.now(UTC)
        stmt = select(UserSession).where(
            UserSession.id == session_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > current_time,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_session(
        self,
        *,
        user_id: uuid.UUID,
        refresh_token_hash: str,
        family_id: uuid.UUID,
        expires_at: datetime,
        user_agent: str | None = None,
        ip_address: str | None = None,
        session_id: uuid.UUID | None = None,
    ) -> UserSession:
        """Insert and flush a new UserSession row."""
        record = UserSession(
            id=session_id or uuid7(),
            user_id=user_id,
            refresh_token_hash=refresh_token_hash,
            family_id=family_id,
            user_agent=user_agent,
            ip_address=ip_address,
            expires_at=expires_at,
        )
        return await self.add(record)

    async def mark_replaced(
        self,
        session: UserSession,
        *,
        replaced_by_id: uuid.UUID,
        revoked_at: datetime | None = None,
    ) -> None:
        """Mark an existing session as rotated/replaced and flush."""
        session.replaced_by_id = replaced_by_id
        session.revoked_at = revoked_at or datetime.now(UTC)
        await self._session.flush()

    async def revoke_session(
        self, session_id: uuid.UUID, *, revoked_at: datetime | None = None
    ) -> int:
        """Revoke a single active session by ID; returns affected row count."""
        ts = revoked_at or datetime.now(UTC)
        stmt = (
            update(UserSession)
            .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=ts)
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def revoke_family(
        self, family_id: uuid.UUID, *, revoked_at: datetime | None = None
    ) -> int:
        """Revoke all active sessions belonging to a token family."""
        ts = revoked_at or datetime.now(UTC)
        stmt = (
            update(UserSession)
            .where(
                UserSession.family_id == family_id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=ts)
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def revoke_all_for_user(
        self,
        user_id: uuid.UUID,
        *,
        revoked_at: datetime | None = None,
        exclude_session_id: uuid.UUID | None = None,
    ) -> int:
        """Revoke all active sessions for a user (optionally keeping one session)."""
        ts = revoked_at or datetime.now(UTC)
        stmt = update(UserSession).where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
        if exclude_session_id is not None:
            stmt = stmt.where(UserSession.id != exclude_session_id)
        stmt = stmt.values(revoked_at=ts)
        result = await self._session.execute(stmt)
        await self._session.flush()
        return int(result.rowcount or 0)  # type: ignore[attr-defined]
