"""Authentication, session rotation, lockout, and password-change service."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.ids import uuid7
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserResponse
from app.security.context import ActorContext
from app.security.jwt import create_access_token, decode_access_token
from app.security.passwords import (
    hash_password,
    validate_password_strength,
    verify_and_upgrade_password,
    verify_dummy_password,
    verify_password,
)
from app.security.tokens import generate_refresh_token, hash_refresh_token
from app.services._user_mapper import to_user_response
from app.services.audit_service import AuditService
from app.services.exceptions import AuthenticationError, ValidationError


@dataclass(frozen=True, slots=True)
class AuthTokensResult:
    """In-memory authentication result (never log or persist plaintext tokens)."""

    access_token: str
    refresh_token: str
    expires_in: int
    session_id: uuid.UUID
    user: UserResponse
    token_type: str = "bearer"  # noqa: S105


class AuthService:
    """Service owning authentication, lockout, refresh rotation, and password changes."""

    def __init__(
        self, session: AsyncSession, *, settings: Settings | None = None
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._users = UserRepository(session)
        self._sessions = SessionRepository(session)
        self._audit = AuditService(session)

    async def authenticate(
        self,
        *,
        email: str,
        password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthTokensResult:
        """Authenticate user credentials, enforce lockout, and issue token pair."""
        now = datetime.now(UTC)
        normalized_email = email.strip().lower()
        user = await self._users.get_by_email(normalized_email)

        if user is None:
            verify_dummy_password(password)
            await self._audit.log_event(
                actor_type="system",
                actor_user_id=None,
                action="auth.login_failure",
                category="auth",
                outcome="failure",
                details={"reason": "invalid_credentials"},
            )
            await self._session.commit()
            raise AuthenticationError("Invalid credentials.")

        if not user.is_active or user.is_service_account:
            await self._audit.log_event(
                actor_user_id=user.id,
                action="auth.login_failure",
                category="auth",
                outcome="denied",
                resource_type="user",
                resource_id=str(user.id),
                details={"reason": "account_unavailable"},
            )
            await self._session.commit()
            raise AuthenticationError("Invalid credentials.")

        if user.locked_until is not None and user.locked_until > now:
            await self._audit.log_event(
                actor_user_id=user.id,
                action="auth.login_failure",
                category="auth",
                outcome="denied",
                resource_type="user",
                resource_id=str(user.id),
                details={"reason": "account_locked"},
            )
            await self._session.commit()
            raise AuthenticationError("Invalid credentials.")

        ok, upgraded_hash = verify_and_upgrade_password(password, user.password_hash)
        if not ok:
            user.failed_login_count += 1
            if user.failed_login_count >= self._settings.auth_lockout_max_attempts:
                user.locked_until = now + timedelta(
                    minutes=self._settings.auth_lockout_duration_minutes
                )
                await self._audit.log_event(
                    actor_user_id=user.id,
                    action="auth.account_locked",
                    category="security",
                    outcome="denied",
                    resource_type="user",
                    resource_id=str(user.id),
                    details={"failed_login_count": user.failed_login_count},
                )
            await self._audit.log_event(
                actor_user_id=user.id,
                action="auth.login_failure",
                category="auth",
                outcome="failure",
                resource_type="user",
                resource_id=str(user.id),
                details={"reason": "invalid_credentials"},
            )
            await self._session.commit()
            raise AuthenticationError("Invalid credentials.")

        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        if upgraded_hash is not None:
            user.password_hash = upgraded_hash
            await self._audit.log_event(
                actor_user_id=user.id,
                action="auth.password_rehashed",
                category="security",
                outcome="success",
                resource_type="user",
                resource_id=str(user.id),
                details={"algorithm": "argon2id"},
            )

        refresh_token = generate_refresh_token()
        session_row = await self._sessions.create_session(
            user_id=user.id,
            refresh_token_hash=hash_refresh_token(refresh_token),
            family_id=uuid7(),
            expires_at=now + timedelta(days=self._settings.refresh_token_expire_days),
            user_agent=user_agent,
            ip_address=ip_address,
        )
        access_token = create_access_token(
            user_id=user.id,
            session_id=session_row.id,
            settings=self._settings,
            now=now,
        )

        await self._audit.log_event(
            actor_user_id=user.id,
            action="auth.session_created",
            category="auth",
            outcome="success",
            resource_type="user_session",
            resource_id=str(session_row.id),
            details={"family_id": str(session_row.family_id)},
        )
        await self._audit.log_event(
            actor_user_id=user.id,
            action="auth.login_success",
            category="auth",
            outcome="success",
            resource_type="user",
            resource_id=str(user.id),
            details={"session_id": str(session_row.id)},
        )
        await self._session.commit()

        loaded_user = await self._users.get_by_id_with_relations(user.id)
        if loaded_user is None:
            raise AuthenticationError("Authenticated user could not be loaded.")

        return AuthTokensResult(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=self._settings.access_token_expire_minutes * 60,
            session_id=session_row.id,
            user=to_user_response(loaded_user),
        )

    async def refresh_session(
        self,
        *,
        refresh_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthTokensResult:
        """Atomically rotate a refresh token and revoke the family on detected reuse."""
        if not refresh_token:
            raise AuthenticationError("Invalid refresh token.")

        now = datetime.now(UTC)
        token_hash = hash_refresh_token(refresh_token)
        locked = await self._sessions.get_by_refresh_hash_for_update(token_hash)
        if locked is None:
            raise AuthenticationError("Invalid refresh token.")

        if locked.revoked_at is not None or locked.replaced_by_id is not None:
            revoked_count = await self._sessions.revoke_family(
                locked.family_id, revoked_at=now
            )
            await self._audit.log_event(
                actor_user_id=locked.user_id,
                action="auth.token_reuse_detected",
                category="security",
                outcome="denied",
                resource_type="user_session",
                resource_id=str(locked.id),
                details={
                    "family_id": str(locked.family_id),
                    "revoked_sessions": revoked_count,
                },
            )
            await self._session.commit()
            raise AuthenticationError("Refresh token reuse detected; session family revoked.")

        if locked.expires_at <= now:
            await self._sessions.revoke_session(locked.id, revoked_at=now)
            await self._audit.log_event(
                actor_user_id=locked.user_id,
                action="auth.token_refresh_expired",
                category="auth",
                outcome="denied",
                resource_type="user_session",
                resource_id=str(locked.id),
            )
            await self._session.commit()
            raise AuthenticationError("Refresh token has expired.")

        user = await self._users.get_by_id_with_relations(locked.user_id)
        if (
            user is None
            or not user.is_active
            or user.is_service_account
            or (user.locked_until is not None and user.locked_until > now)
        ):
            await self._sessions.revoke_family(locked.family_id, revoked_at=now)
            await self._session.commit()
            raise AuthenticationError("Account is not active.")

        new_refresh_token = generate_refresh_token()
        new_session = await self._sessions.create_session(
            user_id=user.id,
            refresh_token_hash=hash_refresh_token(new_refresh_token),
            family_id=locked.family_id,
            expires_at=now + timedelta(days=self._settings.refresh_token_expire_days),
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self._sessions.mark_replaced(
            locked, replaced_by_id=new_session.id, revoked_at=now
        )
        access_token = create_access_token(
            user_id=user.id,
            session_id=new_session.id,
            settings=self._settings,
            now=now,
        )

        await self._audit.log_event(
            actor_user_id=user.id,
            action="auth.token_refreshed",
            category="auth",
            outcome="success",
            resource_type="user_session",
            resource_id=str(new_session.id),
            details={"family_id": str(locked.family_id)},
        )
        await self._session.commit()

        return AuthTokensResult(
            access_token=access_token,
            refresh_token=new_refresh_token,
            expires_in=self._settings.access_token_expire_minutes * 60,
            session_id=new_session.id,
            user=to_user_response(user),
        )

    async def logout(self, *, actor_user_id: uuid.UUID, session_id: uuid.UUID) -> None:
        """Revoke the caller's current session."""
        revoked = await self._sessions.revoke_session(session_id)
        await self._audit.log_event(
            actor_user_id=actor_user_id,
            action="auth.logout",
            category="auth",
            outcome="success",
            resource_type="user_session",
            resource_id=str(session_id),
            details={"revoked": bool(revoked)},
        )
        await self._session.commit()

    async def logout_all(self, *, actor_user_id: uuid.UUID) -> int:
        """Revoke all active sessions for the caller."""
        revoked_count = await self._sessions.revoke_all_for_user(actor_user_id)
        await self._audit.log_event(
            actor_user_id=actor_user_id,
            action="auth.logout_all",
            category="auth",
            outcome="success",
            resource_type="user",
            resource_id=str(actor_user_id),
            details={"revoked_sessions": revoked_count},
        )
        await self._session.commit()
        return revoked_count

    async def change_password(
        self,
        *,
        actor_user_id: uuid.UUID,
        current_password: str,
        new_password: str,
        current_session_id: uuid.UUID | None = None,
    ) -> None:
        """Verify current password, enforce 12+ char policy, and revoke other sessions."""
        user = await self._users.get_by_id(actor_user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Account is not active.")

        if not verify_password(current_password, user.password_hash):
            await self._audit.log_event(
                actor_user_id=user.id,
                action="auth.password_change_failed",
                category="security",
                outcome="failure",
                resource_type="user",
                resource_id=str(user.id),
            )
            await self._session.commit()
            raise AuthenticationError("Current password is incorrect.")

        try:
            validate_password_strength(new_password)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        if new_password == current_password:
            raise ValidationError(
                "New password must differ from the current password."
            )

        now = datetime.now(UTC)
        user.password_hash = hash_password(new_password)
        user.must_change_password = False
        user.password_changed_at = now
        await self._session.flush()

        revoked_others = await self._sessions.revoke_all_for_user(
            user.id, revoked_at=now, exclude_session_id=current_session_id
        )
        await self._audit.log_event(
            actor_user_id=user.id,
            action="auth.password_changed",
            category="security",
            outcome="success",
            resource_type="user",
            resource_id=str(user.id),
            details={"revoked_other_sessions": revoked_others},
        )
        await self._session.commit()

    async def resolve_actor_from_access_token(self, token: str) -> ActorContext:
        """Verify an access JWT, validate its DB session/user, and build ActorContext."""
        claims = decode_access_token(token, settings=self._settings)
        now = datetime.now(UTC)

        db_session = await self._sessions.get_active_by_id(claims.session_id, now=now)
        if db_session is None or db_session.user_id != claims.user_id:
            raise AuthenticationError("Session is invalid, expired, or revoked.")

        user = await self._users.get_by_id_with_relations(claims.user_id)
        if (
            user is None
            or not user.is_active
            or user.is_service_account
            or (user.locked_until is not None and user.locked_until > now)
        ):
            raise AuthenticationError("Account is not active.")

        role_names = frozenset(ur.role.name for ur in user.user_roles)
        department_ids = frozenset(dm.department_id for dm in user.department_memberships)

        return ActorContext(
            user_id=user.id,
            role_names=role_names,
            department_ids=department_ids,
            is_service_account=user.is_service_account,
            session_id=db_session.id,
            must_change_password=user.must_change_password,
        )
