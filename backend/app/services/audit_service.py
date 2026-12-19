"""Transactional audit logging service (no sensitive credential values)."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.repositories.audit_repository import AuditRepository

_REDACTED_KEYS = frozenset(
    {
        "access_token",
        "api_key",
        "authorization",
        "cookie",
        "jwt",
        "password",
        "password_hash",
        "refresh_token",
        "refresh_token_hash",
        "secret",
        "token",
    }
)


def _sanitize_details(details: dict[str, Any] | None) -> dict[str, Any] | None:
    if details is None:
        return None
    sanitized: dict[str, Any] = {}
    for key, value in details.items():
        if key.lower() in _REDACTED_KEYS:
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, dict):
            sanitized[key] = _sanitize_details(value)
        else:
            sanitized[key] = value
    return sanitized


class AuditService:
    """Writes structured audit records inside the caller's database transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._repo = AuditRepository(session)

    async def log_event(
        self,
        *,
        actor_user_id: uuid.UUID | None,
        action: str,
        category: str,
        outcome: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
        actor_type: str = "user",
    ) -> AuditLog:
        """Stage and flush an AuditLog row in the active transaction."""
        entry = AuditLog(
            actor_type=actor_type,
            actor_user_id=actor_user_id,
            action=action,
            category=category,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            details=_sanitize_details(details),
        )
        return await self._repo.record(entry)
