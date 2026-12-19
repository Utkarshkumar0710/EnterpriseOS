"""Authentication API endpoints (/api/v1/auth)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_actor_context, get_authenticated_actor
from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.redis import get_redis_client
from app.schemas.auth import (
    AuthTokenResponse,
    ChangePasswordRequest,
    LoginRequest,
    LogoutAllResponse,
    MessageResponse,
    RefreshRequest,
)
from app.schemas.user import UserResponse
from app.security.client_ip import resolve_client_ip
from app.security.context import ActorContext
from app.security.rate_limit import (
    enforce_login_rate_limit,
    enforce_password_change_rate_limit,
    enforce_refresh_rate_limit,
)
from app.services.auth_service import AuthService
from app.services.exceptions import AuthenticationError
from app.services.user_service import UserService

router = APIRouter(prefix="/auth", tags=["auth"])

ActorDep = Annotated[ActorContext, Depends(get_actor_context)]
AuthActorDep = Annotated[ActorContext, Depends(get_authenticated_actor)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
RedisDep = Annotated[Redis, Depends(get_redis_client)]


def _resolve_request_ip(request: Request) -> str:
    settings = get_settings()
    peer_ip = request.client.host if request.client is not None else None
    return resolve_client_ip(
        peer_ip,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        x_real_ip=request.headers.get("x-real-ip"),
        trusted_proxy_cidrs=settings.trusted_proxy_cidrs,
    )


@router.post("/login", response_model=AuthTokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: SessionDep,
    redis_client: RedisDep,
) -> AuthTokenResponse:
    """Authenticate credentials and issue access + refresh tokens."""
    settings = get_settings()
    client_ip = _resolve_request_ip(request)
    await enforce_login_rate_limit(
        redis_client,
        client_ip=client_ip,
        email=payload.email,
        settings=settings,
    )
    user_agent = request.headers.get("user-agent")
    result = await AuthService(session, settings=settings).authenticate(
        email=payload.email,
        password=payload.password,
        ip_address=None if client_ip == "unknown" else client_ip,
        user_agent=user_agent,
    )
    return AuthTokenResponse(
        access_token=result.access_token,
        refresh_token=result.refresh_token,
        token_type=result.token_type,
        expires_in=result.expires_in,
        user=result.user,
    )


@router.post("/refresh", response_model=AuthTokenResponse)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    session: SessionDep,
    redis_client: RedisDep,
) -> AuthTokenResponse:
    """Rotate a refresh token and issue a fresh token pair."""
    settings = get_settings()
    client_ip = _resolve_request_ip(request)
    await enforce_refresh_rate_limit(
        redis_client,
        client_ip=client_ip,
        settings=settings,
    )
    user_agent = request.headers.get("user-agent")
    result = await AuthService(session, settings=settings).refresh_session(
        refresh_token=payload.refresh_token,
        ip_address=None if client_ip == "unknown" else client_ip,
        user_agent=user_agent,
    )
    return AuthTokenResponse(
        access_token=result.access_token,
        refresh_token=result.refresh_token,
        token_type=result.token_type,
        expires_in=result.expires_in,
        user=result.user,
    )


@router.post("/logout", response_model=MessageResponse)
async def logout(
    actor: AuthActorDep,
    session: SessionDep,
) -> MessageResponse:
    """Revoke the authenticated caller's current session."""
    if actor.session_id is None:
        raise AuthenticationError("Active session context is required.")
    await AuthService(session).logout(
        actor_user_id=actor.user_id,
        session_id=actor.session_id,
    )
    return MessageResponse(message="Logged out successfully.")


@router.post("/logout-all", response_model=LogoutAllResponse)
async def logout_all(
    actor: ActorDep,
    session: SessionDep,
) -> LogoutAllResponse:
    """Revoke all active sessions belonging to the authenticated caller."""
    revoked_count = await AuthService(session).logout_all(
        actor_user_id=actor.user_id
    )
    return LogoutAllResponse(
        message="All active sessions revoked.",
        revoked_sessions=revoked_count,
    )


@router.get("/me", response_model=UserResponse)
async def get_me(
    actor: AuthActorDep,
    session: SessionDep,
) -> UserResponse:
    """Return the authenticated caller's sanitized profile."""
    return await UserService(session).get_user(actor, actor.user_id)


@router.post("/change-password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    actor: AuthActorDep,
    session: SessionDep,
    redis_client: RedisDep,
) -> MessageResponse:
    """Change the authenticated caller's password and revoke other sessions."""
    settings = get_settings()
    await enforce_password_change_rate_limit(
        redis_client,
        user_id=actor.user_id,
        client_ip=_resolve_request_ip(request),
        settings=settings,
    )
    await AuthService(session).change_password(
        actor_user_id=actor.user_id,
        current_password=payload.current_password,
        new_password=payload.new_password,
        current_session_id=actor.session_id,
    )
    return MessageResponse(message="Password updated successfully.")
