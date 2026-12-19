"""Focused configuration tests for Phase 2.3.1 authentication & Redis settings."""

import pytest
from app.core.config import Settings
from pydantic import SecretStr, ValidationError


def test_auth_defaults_and_secret_masking() -> None:
    """Verify approved JWT, lockout, and Redis defaults and SecretStr masking."""
    settings = Settings(
        _env_file=None,
        jwt_secret_key=SecretStr("test-secret-value-at-least-32-characters-long"),
    )
    assert settings.jwt_issuer == "enterpriseos"
    assert settings.jwt_audience == "enterpriseos-api"
    assert settings.jwt_algorithm == "HS256"
    assert settings.access_token_expire_minutes == 15
    assert settings.refresh_token_expire_days == 7
    assert settings.auth_lockout_max_attempts == 5
    assert settings.auth_lockout_duration_minutes == 15
    assert settings.redis_url.startswith("redis://")
    assert "test-secret-value-at-least-32-characters-long" not in repr(settings)


@pytest.mark.parametrize(
    "overrides",
    [
        {"jwt_algorithm": "none"},
        {"jwt_algorithm": "RS256"},
        {"access_token_expire_minutes": 0},
        {"access_token_expire_minutes": -5},
        {"refresh_token_expire_days": 0},
        {"auth_lockout_max_attempts": 0},
        {"auth_lockout_duration_minutes": -1},
        {"jwt_issuer": "   "},
        {"jwt_audience": ""},
        {"redis_url": "http://127.0.0.1:6379/0"},
    ],
)
def test_invalid_auth_and_redis_settings_rejected(overrides: dict[str, object]) -> None:
    """Reject insecure JWT algorithms, non-positive lifetimes/lockouts, and bad URLs."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_production_rejects_weak_or_placeholder_jwt_secret() -> None:
    """Production mode must reject placeholder or short JWT_SECRET_KEY values."""
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key=SecretStr("CHANGE_ME_MIN_32_CHARS_RANDOM_SECRET"),
            database_url=SecretStr("postgresql+asyncpg://u:strongpass@127.0.0.1:5432/db"),
        )

    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key=SecretStr("too-short"),
            database_url=SecretStr("postgresql+asyncpg://u:strongpass@127.0.0.1:5432/db"),
        )
