# EnterpriseOS — Access Request & HITL Approval Policy (Phase 5.5.1)
package enterpriseos.access

import rego.v1

default allow := false

default requires_approval := true

_valid_roles := {"employee", "manager", "admin"}

_has_valid_role if {
	some r in input.actor.roles
	r in _valid_roles
}

_is_admin if {
	"admin" in input.actor.roles
}

_is_human_active_actor if {
	not input.actor.is_service_account
	not input.actor.must_change_password
	input.actor.actor_type != "agent"
	_has_valid_role
}

_is_self_request if {
	input.actor.user_id == input.resource.requester_user_id
}

_is_assigned_authorized_approver if {
	input.actor.user_id == input.resource.assigned_approver_id
	input.resource.approver_is_authorized == true
}

_not_expired if {
	input.resource.is_expired == false
}

# 1. access.create — active human employee/manager/admin can submit pending request
allow if {
	input.action == "access.create"
	_is_human_active_actor
}

# 2. access.read — requester, assigned approver, or active admin
allow if {
	input.action == "access.read"
	_is_human_active_actor
	_is_self_request
}

allow if {
	input.action == "access.read"
	_is_human_active_actor
	_is_assigned_authorized_approver
}

allow if {
	input.action == "access.read"
	_is_human_active_actor
	_is_admin
}

# 3. access.review — assigned authorized approver or non-self admin
allow if {
	input.action == "access.review"
	_is_human_active_actor
	not _is_self_request
	_is_assigned_authorized_approver
}

allow if {
	input.action == "access.review"
	_is_human_active_actor
	not _is_self_request
	_is_admin
}

# 4. access.decide — approve/reject requires non-self, unexpired, assigned approver or admin
allow if {
	input.action == "access.decide"
	_is_human_active_actor
	not _is_self_request
	_not_expired
	input.resource.approval_status == "pending"
	_is_assigned_authorized_approver
}

allow if {
	input.action == "access.decide"
	_is_human_active_actor
	not _is_self_request
	_not_expired
	input.resource.approval_status == "pending"
	_is_admin
}

# 5. access.execute — separate decision; requires approved + unexpired + hash match + approval_service
allow if {
	input.action == "access.execute"
	_is_human_active_actor
	not _is_self_request
	_not_expired
	input.resource.approval_status == "approved"
	input.resource.parameter_hash_matches == true
	input.execution_context.initiated_by == "approval_service"
}

# 6. access.execute (durable worker) — narrowly scoped provisioning_worker with verified human approval provenance
_is_provisioning_worker if {
	input.actor.actor_type == "worker"
	input.actor.is_service_account == true
	input.actor.must_change_password == false
	count(input.actor.roles) == 0
	input.execution_context.initiated_by == "provisioning_worker"
}

_has_valid_human_approval_provenance if {
	input.approval_provenance.approver_is_human == true
	input.approval_provenance.approver_is_service_account == false
	input.approval_provenance.approver_is_active == true
	input.approval_provenance.decision == "approved"
	input.approval_provenance.approval_decision_id != ""
	input.approval_provenance.approver_user_id != ""
	input.approval_provenance.approver_user_id != input.resource.requester_user_id
	input.approval_provenance.approval_request_id == input.resource.approval_request_id
	input.approval_provenance.access_request_id == input.resource.access_request_id
}

allow if {
	input.action == "access.execute"
	_is_provisioning_worker
	_has_valid_human_approval_provenance
	_not_expired
	input.resource.approval_status == "approved"
	input.resource.access_request_status in {"approved", "execution_pending"}
	input.resource.is_cancelled == false
	input.resource.is_revoked == false
	input.resource.parameter_hash_matches == true
}

reasons contains "Service accounts and agents are not permitted to approve or execute access grants." if {
	input.actor.is_service_account == true
	not _is_provisioning_worker
}

reasons contains "Service accounts and agents are not permitted to approve or execute access grants." if {
	input.actor.actor_type == "agent"
}

reasons contains "Password change is required before accessing this resource." if {
	input.actor.must_change_password == true
}

reasons contains "Requester cannot approve or execute their own access request." if {
	input.action in {"access.review", "access.decide", "access.execute"}
	_is_self_request
}

reasons contains "Access request or approval has expired." if {
	input.action in {"access.decide", "access.execute"}
	input.resource.is_expired != false
}

reasons contains "Execution requires matching canonical parameter hash." if {
	input.action == "access.execute"
	input.resource.parameter_hash_matches != true
}

reasons contains "Execution must be initiated by trusted approval_service or provisioning_worker after approval." if {
	input.action == "access.execute"
	not input.execution_context.initiated_by in {"approval_service", "provisioning_worker"}
}

reasons contains "Execution requires an approved access request." if {
	input.action == "access.execute"
	input.resource.approval_status != "approved"
}

reasons contains "Actor is not authorized for this access action." if {
	not allow
}

decision := {
	"allow": allow,
	"requires_approval": requires_approval,
	"reasons": sort([r | some r in reasons]),
}
