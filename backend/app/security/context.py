"""Verified request actor context and system role constants."""

import uuid
from dataclasses import dataclass
from datetime import datetime

ROLE_EMPLOYEE = "employee"
ROLE_MANAGER = "manager"
ROLE_ADMIN = "admin"

PROVISIONING_WORKER_USER_ID = uuid.UUID("00000000-0000-7000-8000-000000000000")

INITIAL_ROLES: tuple[tuple[str, str], ...] = (
    (ROLE_EMPLOYEE, "Standard employee with self-service and ticket submission access"),
    (ROLE_MANAGER, "Department or team manager with team visibility and approval authority"),
    (ROLE_ADMIN, "Enterprise administrator with identity, policy, and system governance access"),
)

VALID_ROLE_NAMES: frozenset[str] = frozenset({ROLE_EMPLOYEE, ROLE_MANAGER, ROLE_ADMIN})


@dataclass(frozen=True, slots=True)
class ActorContext:
    """Verified identity context for the caller of a service or API operation."""

    user_id: uuid.UUID
    role_names: frozenset[str]
    department_ids: frozenset[uuid.UUID] = frozenset()
    is_service_account: bool = False
    session_id: uuid.UUID | None = None
    must_change_password: bool = False

    @property
    def is_admin(self) -> bool:
        """Return True if the actor holds the admin role."""
        return ROLE_ADMIN in self.role_names

    @property
    def is_manager(self) -> bool:
        """Return True if the actor holds the manager role."""
        return ROLE_MANAGER in self.role_names


@dataclass(frozen=True, slots=True)
class ApprovalProvenance:
    """Server-verified human approval provenance required for worker execution."""

    approval_decision_id: uuid.UUID
    approval_request_id: uuid.UUID
    access_request_id: uuid.UUID
    approver_user_id: uuid.UUID
    approver_is_human: bool
    approver_is_service_account: bool
    approver_is_active: bool
    decision: str
    parameter_hash: str
    decided_at: datetime


def build_provisioning_worker_actor() -> ActorContext:
    """Return the least-privilege internal provisioning_worker ActorContext."""
    return ActorContext(
        user_id=PROVISIONING_WORKER_USER_ID,
        role_names=frozenset(),
        department_ids=frozenset(),
        is_service_account=True,
        session_id=None,
        must_change_password=False,
    )
