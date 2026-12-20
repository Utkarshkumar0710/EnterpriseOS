"""Phase 11 (SEC-10.4-01): Revoke UPDATE and DELETE on approval_decisions from runtime role.

Revision ID: 0009_revoke_approval_decision_mutations
Revises: 0008_access_provisioning_outbox
Create Date: 2026-12-20
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009_revoke_decision_mutations"
down_revision: str | None = "0008_access_provisioning_outbox"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Enforce least-privilege SELECT, INSERT only on approval_decisions for runtime role."""
    op.execute("REVOKE ALL ON TABLE approval_decisions FROM PUBLIC, enterpriseos_runtime;")
    op.execute("GRANT SELECT, INSERT ON TABLE approval_decisions TO enterpriseos_runtime;")


def downgrade() -> None:
    """Restore pre-0009 default-privilege table grants on approval_decisions."""
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE approval_decisions "
        "TO enterpriseos_runtime;"
    )
