"""Strict Pydantic v2 schemas for Authentication API endpoints."""

from pydantic import Field

from app.schemas.common import StrictRequestModel, StrictResponseModel
from app.schemas.user import UserResponse, ValidatedEmail


class LoginRequest(StrictRequestModel):
    """Credentials payload for POST /api/v1/auth/login."""

    email: ValidatedEmail
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(StrictRequestModel):
    """Refresh-token payload for POST /api/v1/auth/refresh."""

    refresh_token: str = Field(min_length=1, max_length=512)


class ChangePasswordRequest(StrictRequestModel):
    """Password-change payload for POST /api/v1/auth/change-password."""

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class AuthTokenResponse(StrictResponseModel):
    """Token pair and sanitized user profile returned by login and refresh."""

    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int
    user: UserResponse


class MessageResponse(StrictResponseModel):
    """Generic status message response."""

    message: str


class LogoutAllResponse(StrictResponseModel):
    """Summary of revoked sessions for POST /api/v1/auth/logout-all."""

    message: str
    revoked_sessions: int
