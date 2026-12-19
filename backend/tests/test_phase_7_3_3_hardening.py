"""Phase 7.3.3 tests: file-based secrets, DB pool config, mock boundary, digest pinning."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.core.config import Settings
from app.services.provisioner import OfflineMockAccessProvisioner

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_file_based_secrets_load_and_validate_production(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)

    jwt_file = tmp_path / "jwt_secret_key"
    db_file = tmp_path / "database_url"
    redis_file = tmp_path / "redis_url"

    jwt_file.write_text("a_very_strong_random_jwt_secret_key_over_32_chars\n", encoding="utf-8")
    db_file.write_text(
        "postgresql+asyncpg://enterpriseos_runtime:strong_pw@db:5432/enterpriseos\n",
        encoding="utf-8",
    )
    redis_file.write_text("redis://:strong_redis_pw@redis:6379/0\n", encoding="utf-8")

    cfg = Settings(
        app_env="production",
        jwt_secret_key_file=jwt_file,
        database_url_file=db_file,
        redis_url_file=redis_file,
    )
    assert (
        cfg.jwt_secret_key.get_secret_value()
        == "a_very_strong_random_jwt_secret_key_over_32_chars"
    )
    assert "strong_pw" in cfg.database_url_value
    assert cfg.redis_url == "redis://:strong_redis_pw@redis:6379/0"

    # Automatic discovery via secrets_dir
    cfg_dir = Settings(app_env="production", secrets_dir=tmp_path)
    assert (
        cfg_dir.jwt_secret_key.get_secret_value()
        == "a_very_strong_random_jwt_secret_key_over_32_chars"
    )


def test_file_based_secrets_reject_missing_empty_or_directory(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist"
    with pytest.raises(ValueError, match="does not exist"):
        Settings(jwt_secret_key_file=missing)

    empty = tmp_path / "empty_secret"
    empty.write_text("   \n", encoding="utf-8")
    with pytest.raises(ValueError, match="must not be empty"):
        Settings(database_url_file=empty)

    with pytest.raises(ValueError, match="not a regular file"):
        Settings(redis_url_file=tmp_path)


def test_db_pool_sizes_and_mock_provisioner_markers() -> None:
    cfg = Settings(db_pool_size=8, db_max_overflow=16)
    assert cfg.db_pool_size == 8
    assert cfg.db_max_overflow == 16

    provisioner = OfflineMockAccessProvisioner()
    assert provisioner.is_mock is True
    assert provisioner.provider_name == "offline_mock"


def test_docker_files_and_prod_compose_pinned_and_use_secret_files() -> None:
    backend_df = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    frontend_df = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    compose_prod = (
        REPO_ROOT / "infrastructure" / "docker" / "docker-compose.prod.yml"
    ).read_text(encoding="utf-8")

    assert "python:3.12-slim-bookworm@sha256:" in backend_df
    assert "node:22-alpine@sha256:" in frontend_df
    assert "nginxinc/nginx-unprivileged:1.27-alpine@sha256:" in frontend_df

    assert "pgvector/pgvector:0.8.0-pg16@sha256:" in compose_prod
    assert "redis:7.4-alpine@sha256:" in compose_prod
    assert "openpolicyagent/opa:1.0.0@sha256:" in compose_prod

    assert "JWT_SECRET_KEY_FILE: /run/secrets/jwt_secret_key" in compose_prod
    assert "DATABASE_URL_FILE: /run/secrets/database_url" in compose_prod
    assert "REDIS_URL_FILE: /run/secrets/redis_url" in compose_prod
    assert "JWT_SECRET_KEY: ${JWT_SECRET_KEY" not in compose_prod
    assert "DATABASE_URL: ${DATABASE_URL" not in compose_prod
    assert "REDIS_URL: ${REDIS_URL" not in compose_prod
