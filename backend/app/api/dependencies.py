"""FastAPI authentication dependencies for JWT Bearer and forced-password-change enforcement."""

from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.security.context import ActorContext
from app.services.auth_service import AuthService
from app.services.exceptions import AuthenticationError, AuthorizationError


async def get_authenticated_actor(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> ActorContext:
    """Verify Authorization: Bearer JWT and active PostgreSQL session/user.

    Allows users with ``must_change_password=True`` so they can reach
    ``/auth/me``, ``/auth/logout``, and ``/auth/change-password``.
    """
    if not authorization:
        raise AuthenticationError("Authentication is required to access this resource.")

    parts = authorization.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise AuthenticationError("Invalid authorization header format.")

    return await AuthService(session).resolve_actor_from_access_token(parts[1])


async def get_actor_context(
    actor: Annotated[ActorContext, Depends(get_authenticated_actor)],
) -> ActorContext:
    """Require an authenticated actor who has completed any forced password change."""
    if actor.must_change_password:
        raise AuthorizationError(
            "Password change is required before accessing this resource."
        )
    return actor
