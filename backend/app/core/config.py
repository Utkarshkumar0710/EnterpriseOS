"""Application settings loaded from environment variables (Phase 1.1 foundation)."""

import ipaddress
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_CANDIDATE_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
ROOT_ENV_FILE: Path | None = _CANDIDATE_ENV_FILE if _CANDIDATE_ENV_FILE.is_file() else None


def _read_secret_file(path: Path, *, field_label: str) -> str:
    """Read a mounted secret file safely without ever logging or exposing its contents."""
    try:
        if not path.exists():
            raise ValueError(f"Secret file for {field_label} does not exist.")
        if not path.is_file():
            raise ValueError(f"Secret path for {field_label} is not a regular file.")
        raw = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ValueError(f"Secret file for {field_label} is unreadable.") from exc
    if not raw:
        raise ValueError(f"Secret file for {field_label} must not be empty.")
    return raw


class Settings(BaseSettings):
    """Typed runtime configuration. Secrets must be supplied via environment."""

    model_config = SettingsConfigDict(
        env_file=ROOT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "EnterpriseOS"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # Placeholders only; no real secrets hardcoded
    secrets_dir: Path = Field(default=Path("/run/secrets"))
    jwt_secret_key_file: Path | None = None
    database_url_file: Path | None = None
    redis_url_file: Path | None = None

    jwt_secret_key: SecretStr = SecretStr("CHANGE_ME_MIN_32_CHARS_RANDOM_SECRET")
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = Field(default="enterpriseos", min_length=1)
    jwt_audience: str = Field(default="enterpriseos-api", min_length=1)
    access_token_expire_minutes: int = Field(default=15, gt=0)
    refresh_token_expire_days: int = Field(default=7, gt=0)
    auth_lockout_max_attempts: int = Field(default=5, gt=0)
    auth_lockout_duration_minutes: int = Field(default=15, gt=0)

    database_url: SecretStr = SecretStr(
        "postgresql+asyncpg://enterpriseos_runtime:CHANGE_ME@127.0.0.1:5432/enterpriseos"
    )
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=50)
    migration_database_url: SecretStr | None = None
    db_runtime_password: SecretStr | None = None
    redis_url: str = Field(default="redis://127.0.0.1:6379/0", min_length=1)
    redis_timeout_seconds: float = Field(default=1.0, gt=0.0)
    rate_limit_login_ip_limit: int = Field(default=10, gt=0)
    rate_limit_login_email_limit: int = Field(default=5, gt=0)
    rate_limit_refresh_ip_limit: int = Field(default=20, gt=0)
    rate_limit_kb_query_limit: int = Field(default=30, gt=0)
    rate_limit_kb_upload_limit: int = Field(default=10, gt=0)
    rate_limit_password_change_limit: int = Field(default=5, gt=0)
    rate_limit_assistant_message_limit: int = Field(default=20, gt=0)
    rate_limit_ticket_write_limit: int = Field(default=20, gt=0)
    rate_limit_approval_decision_limit: int = Field(default=30, gt=0)
    rate_limit_window_seconds: int = Field(default=60, gt=0)
    trusted_proxy_cidrs: list[str] = Field(default_factory=list)
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    opa_url: str = "http://opa:8181"
    opa_timeout_ms: int = Field(default=500, ge=100, le=10000)

    llm_provider: str = "mock"
    llm_model: str = "mock-enterprise-v1"
    llm_api_key: SecretStr | None = None
    ollama_base_url: str = "http://127.0.0.1:11434"
    llm_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    assistant_context_window_messages: int = Field(default=10, ge=1, le=50)
    assistant_context_max_chars: int = Field(default=12000, ge=500, le=64000)

    workflow_max_steps: int = Field(default=8, ge=1, le=20)
    workflow_node_timeout_seconds: float = Field(default=15.0, gt=0.0)
    workflow_stale_after_seconds: int = Field(default=300, ge=30)
    checkpoint_pool_min_size: int = Field(default=1, ge=1, le=10)
    checkpoint_pool_max_size: int = Field(default=5, ge=1, le=20)
    checkpoint_retention_days: int = Field(default=30, ge=1, le=365)
    access_request_ttl_hours: int = Field(default=72, ge=1, le=720)
    provisioning_lease_duration_seconds: int = Field(default=60, ge=60, le=3600)
    provisioning_timeout_seconds: float = Field(default=15.0, gt=0.0, le=15.0)
    provisioning_retry_base_seconds: float = Field(default=5.0, gt=0.0)
    provisioning_retry_max_seconds: float = Field(default=300.0, gt=0.0)
    provisioning_execution_deadline_hours: int = Field(default=24, ge=1, le=720)
    provisioning_worker_enabled: bool = False
    provisioning_worker_poll_interval_seconds: float = Field(default=2.0, ge=0.5, le=60.0)
    provisioning_worker_batch_size: int = Field(default=10, ge=1, le=50)
    provisioning_worker_shutdown_grace_seconds: float = Field(default=25.0, ge=15.0, le=55.0)
    provisioning_worker_error_backoff_seconds: float = Field(default=5.0, ge=0.5, le=60.0)

    embedding_provider: str = "local"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: int = 384

    knowledge_storage_dir: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[2] / "var" / "knowledge_storage"
    )
    eval_results_dir: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[2] / "var" / "evals_results"
    )
    knowledge_max_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    rag_chunk_target_tokens: int = Field(default=400, gt=0)
    rag_chunk_overlap_tokens: int = Field(default=64, ge=0)
    rag_default_top_k: int = Field(default=5, gt=0, le=50)
    rag_min_similarity_score: float = Field(default=0.25, ge=0.0, le=1.0)
    rag_max_context_tokens: int = Field(default=2400, gt=0)

    @property
    def database_url_value(self) -> str:
        """Return the raw runtime database URL for SQLAlchemy engine creation."""
        return self.database_url.get_secret_value()

    @property
    def migration_database_url_value(self) -> str:
        """Return the raw migration database URL. Never falls back to runtime DATABASE_URL."""
        if self.migration_database_url is None:
            raise ValueError(
                "MIGRATION_DATABASE_URL must be explicitly set for Alembic migrations."
            )
        value = self.migration_database_url.get_secret_value().strip()
        if not value:
            raise ValueError("MIGRATION_DATABASE_URL must not be empty.")
        return value

    @property
    def db_runtime_password_value(self) -> str:
        """Return the restricted runtime DB role password for migration provisioning."""
        if self.db_runtime_password is None:
            raise ValueError(
                "DB_RUNTIME_PASSWORD must be explicitly set to provision enterpriseos_runtime."
            )
        value = self.db_runtime_password.get_secret_value()
        if not value:
            raise ValueError("DB_RUNTIME_PASSWORD must not be empty.")
        return value

    @model_validator(mode="before")
    @classmethod
    def load_file_secrets(cls, data: Any) -> Any:
        """Load JWT_SECRET_KEY, DATABASE_URL, and REDIS_URL from mounted secret files."""
        if not isinstance(data, dict):
            return data

        updated = dict(data)
        raw_dir = updated.get("secrets_dir") or os.environ.get("SECRETS_DIR") or "/run/secrets"
        secrets_dir = Path(str(raw_dir))

        for field_name, file_field_name, default_filename in (
            ("jwt_secret_key", "jwt_secret_key_file", "jwt_secret_key"),
            ("database_url", "database_url_file", "database_url"),
            ("redis_url", "redis_url_file", "redis_url"),
        ):
            explicit_file = updated.get(file_field_name) or os.environ.get(
                file_field_name.upper()
            )
            if explicit_file is not None and str(explicit_file).strip():
                updated[field_name] = _read_secret_file(
                    Path(str(explicit_file).strip()),
                    field_label=field_name.upper(),
                )
                continue

            direct_val = updated.get(field_name) or os.environ.get(field_name.upper(), "").strip()
            direct_str = (
                direct_val.get_secret_value()
                if isinstance(direct_val, SecretStr)
                else str(direct_val or "")
            ).strip()
            has_real_direct_value = bool(direct_str) and "CHANGE_ME" not in direct_str.upper()
            if not has_real_direct_value:
                candidate = secrets_dir / default_filename
                if candidate.exists():
                    updated[field_name] = _read_secret_file(
                        candidate,
                        field_label=field_name.upper(),
                    )

        return updated

    @model_validator(mode="after")
    def validate_auth_and_redis_settings(self) -> Self:
        """Validate JWT, lockout, and Redis configuration across all environments."""
        if not self.jwt_issuer.strip():
            raise ValueError("jwt_issuer must not be blank.")
        if not self.jwt_audience.strip():
            raise ValueError("jwt_audience must not be blank.")
        if not (
            self.redis_url.startswith("redis://") or self.redis_url.startswith("rediss://")
        ):
            raise ValueError("redis_url must use the redis:// or rediss:// scheme.")
        for origin in self.cors_allowed_origins:
            cleaned = origin.strip()
            if cleaned == "*" or "*" in cleaned:
                raise ValueError("Wildcard CORS origins are not permitted.")
        if self.provisioning_lease_duration_seconds < 60:
            raise ValueError("provisioning_lease_duration_seconds must be at least 60.")
        if self.provisioning_timeout_seconds > 15.0:
            raise ValueError("provisioning_timeout_seconds must be at most 15.0.")
        if self.provisioning_lease_duration_seconds < 3 * self.provisioning_timeout_seconds:
            raise ValueError(
                "provisioning_lease_duration_seconds must be at least 3x "
                "provisioning_timeout_seconds."
            )
        if self.provisioning_retry_max_seconds < self.provisioning_retry_base_seconds:
            raise ValueError(
                "provisioning_retry_max_seconds must be >= provisioning_retry_base_seconds."
            )
        if self.provisioning_worker_shutdown_grace_seconds < self.provisioning_timeout_seconds:
            raise ValueError(
                "provisioning_worker_shutdown_grace_seconds must be >= "
                "provisioning_timeout_seconds."
            )
        if (
            self.provisioning_worker_shutdown_grace_seconds
            >= self.provisioning_lease_duration_seconds
        ):
            raise ValueError(
                "provisioning_worker_shutdown_grace_seconds must be < "
                "provisioning_lease_duration_seconds."
            )
            if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
                raise ValueError("CORS origins must use http:// or https://.")
        for cidr in self.trusted_proxy_cidrs:
            try:
                ipaddress.ip_network(cidr.strip(), strict=False)
            except ValueError as exc:
                raise ValueError(f"Invalid trusted proxy CIDR: {cidr}") from exc
        return self

    @model_validator(mode="after")
    def validate_production_secrets(self) -> Self:
        """Reject placeholder or weak secrets when running in production."""
        if self.app_env != "production":
            return self

        jwt_secret = self.jwt_secret_key.get_secret_value()
        if not jwt_secret or len(jwt_secret) < 32 or "CHANGE_ME" in jwt_secret.upper():
            raise ValueError(
                "Invalid JWT_SECRET_KEY for production: must be at least 32 characters "
                "and must not use placeholder values."
            )

        db_url = self.database_url.get_secret_value()
        if "CHANGE_ME" in db_url.upper():
            raise ValueError(
                "Invalid DATABASE_URL for production: must not use placeholder credentials."
            )

        if self.migration_database_url is not None and "CHANGE_ME" in (
            self.migration_database_url.get_secret_value().upper()
        ):
            raise ValueError(
                "Invalid MIGRATION_DATABASE_URL for production: "
                "must not use placeholder credentials."
            )

        if self.db_runtime_password is not None and "CHANGE_ME" in (
            self.db_runtime_password.get_secret_value().upper()
        ):
            raise ValueError(
                "Invalid DB_RUNTIME_PASSWORD for production: must not use placeholder credentials."
            )

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
