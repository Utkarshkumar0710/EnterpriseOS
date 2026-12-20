"""Unit tests for to_psycopg_dsn asyncpg-to-psycopg3 DSN translation."""

from app.workflows.checkpointer import to_psycopg_dsn


def test_to_psycopg_dsn_strips_asyncpg_without_query_params() -> None:
    dsn = "postgresql+asyncpg://user:pass@localhost:5432/enterpriseos"
    assert to_psycopg_dsn(dsn) == "postgresql://user:pass@localhost:5432/enterpriseos"


def test_to_psycopg_dsn_strips_psycopg_without_query_params() -> None:
    dsn = "postgresql+psycopg://user:pass@localhost:5432/enterpriseos"
    assert to_psycopg_dsn(dsn) == "postgresql://user:pass@localhost:5432/enterpriseos"


def test_to_psycopg_dsn_translates_ssl_require_to_sslmode_require() -> None:
    dsn = "postgresql+asyncpg://user:pass@ep-demo.neon.tech/neondb?ssl=require"
    assert to_psycopg_dsn(dsn) == "postgresql://user:pass@ep-demo.neon.tech/neondb?sslmode=require"


def test_to_psycopg_dsn_preserves_other_query_params_with_ssl_require() -> None:
    dsn = (
        "postgresql+asyncpg://user:pass@ep-demo.neon.tech/neondb"
        "?application_name=enterpriseos&ssl=require&connect_timeout=5"
    )
    assert to_psycopg_dsn(dsn) == (
        "postgresql://user:pass@ep-demo.neon.tech/neondb"
        "?application_name=enterpriseos&sslmode=require&connect_timeout=5"
    )


def test_to_psycopg_dsn_preserves_existing_sslmode_and_other_params() -> None:
    dsn = "postgresql://user:pass@ep-demo.neon.tech/neondb?sslmode=require&connect_timeout=5"
    assert to_psycopg_dsn(dsn) == dsn


def test_to_psycopg_dsn_drops_duplicate_ssl_require_when_sslmode_present() -> None:
    dsn = "postgresql+asyncpg://user:pass@ep-demo.neon.tech/neondb?sslmode=verify-full&ssl=require"
    assert to_psycopg_dsn(dsn) == (
        "postgresql://user:pass@ep-demo.neon.tech/neondb?sslmode=verify-full"
    )
