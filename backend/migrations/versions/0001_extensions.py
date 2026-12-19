"""Enable required PostgreSQL extensions (vector, citext, pgcrypto).

Revision ID: 0001_extensions
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001_extensions"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Ensure required extensions exist (idempotent)."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext;")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")


def downgrade() -> None:
    """No-op downgrade: extensions may be shared across schemas/init-db."""
    pass
