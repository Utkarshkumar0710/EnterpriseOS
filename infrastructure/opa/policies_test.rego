# EnterpriseOS — OPA Policy Unit Tests (Phase 5.5.1)
package enterpriseos.tests

import rego.v1

import data.enterpriseos.access
import data.enterpriseos.tools

_employee_actor := {
	"user_id": "00000000-0000-7000-8000-000000000001",
	"roles": ["employee"],
	"department_ids": [],
	"is_service_account": false,
	"must_change_password": false,
	"actor_type": "user",
}

_manager_actor := {
	"user_id": "00000000-0000-7000-8000-000000000002",
	"roles": ["manager"],
	"department_ids": [],
	"is_service_account": false,
	"must_change_password": false,
	"actor_type": "user",
}

_other_manager_actor := {
	"user_id": "00000000-0000-7000-8000-000000000099",
	"roles": ["manager"],
	"department_ids": [],
	"is_service_account": false,
	"must_change_password": false,
	"actor_type": "user",
}

_admin_actor := {
	"user_id": "00000000-0000-7000-8000-000000000003",
	"roles": ["admin"],
	"department_ids": [],
	"is_service_account": false,
	"must_change_password": false,
	"actor_type": "user",
}

test_access_default_deny if {
	access.allow == false with input as {}
	access.requires_approval == true with input as {}
}

test_access_self_approval_denied if {
	access.decision.allow == false with input as {
		"actor": _manager_actor,
		"action": "access.decide",
		"resource": {
			"requester_user_id": _manager_actor.user_id,
			"assigned_approver_id": _manager_actor.user_id,
			"approver_is_authorized": true,
			"approval_status": "pending",
			"is_expired": false,
		},
	}
}

test_access_unauthorized_manager_denied if {
	access.decision.allow == false with input as {
		"actor": _other_manager_actor,
		"action": "access.decide",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"assigned_approver_id": _manager_actor.user_id,
			"approver_is_authorized": true,
			"approval_status": "pending",
			"is_expired": false,
		},
	}
}

test_access_authorized_manager_allowed if {
	access.decision.allow == true with input as {
		"actor": _manager_actor,
		"action": "access.decide",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"assigned_approver_id": _manager_actor.user_id,
			"approver_is_authorized": true,
			"approval_status": "pending",
			"is_expired": false,
		},
	}
}

test_access_admin_non_self_allowed_and_self_denied if {
	access.decision.allow == true with input as {
		"actor": _admin_actor,
		"action": "access.decide",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"assigned_approver_id": _manager_actor.user_id,
			"approver_is_authorized": false,
			"approval_status": "pending",
			"is_expired": false,
		},
	}
	access.decision.allow == false with input as {
		"actor": _admin_actor,
		"action": "access.decide",
		"resource": {
			"requester_user_id": _admin_actor.user_id,
			"assigned_approver_id": _admin_actor.user_id,
			"approver_is_authorized": true,
			"approval_status": "pending",
			"is_expired": false,
		},
	}
}

test_access_service_account_and_agent_denied if {
	access.decision.allow == false with input as {
		"actor": {
			"user_id": "00000000-0000-7000-8000-000000000088",
			"roles": ["admin"],
			"is_service_account": true,
			"must_change_password": false,
			"actor_type": "user",
		},
		"action": "access.decide",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"assigned_approver_id": _manager_actor.user_id,
			"approval_status": "pending",
			"is_expired": false,
		},
	}
	access.decision.allow == false with input as {
		"actor": {
			"user_id": _manager_actor.user_id,
			"roles": ["manager"],
			"is_service_account": false,
			"must_change_password": false,
			"actor_type": "agent",
		},
		"action": "access.decide",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"assigned_approver_id": _manager_actor.user_id,
			"approver_is_authorized": true,
			"approval_status": "pending",
			"is_expired": false,
		},
	}
}

test_access_expired_and_hash_mismatch_and_unapproved_execute_denied if {
	# Expired decision denied
	access.decision.allow == false with input as {
		"actor": _manager_actor,
		"action": "access.decide",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"assigned_approver_id": _manager_actor.user_id,
			"approver_is_authorized": true,
			"approval_status": "pending",
			"is_expired": true,
		},
	}
	# Hash mismatch on execute denied
	access.decision.allow == false with input as {
		"actor": _manager_actor,
		"action": "access.execute",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"approval_status": "approved",
			"is_expired": false,
			"parameter_hash_matches": false,
		},
		"execution_context": {"initiated_by": "approval_service"},
	}
	# Unapproved execute denied
	access.decision.allow == false with input as {
		"actor": _manager_actor,
		"action": "access.execute",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"approval_status": "pending",
			"is_expired": false,
			"parameter_hash_matches": true,
		},
		"execution_context": {"initiated_by": "approval_service"},
	}
	# Agent-initiated execute denied
	access.decision.allow == false with input as {
		"actor": _manager_actor,
		"action": "access.execute",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"approval_status": "approved",
			"is_expired": false,
			"parameter_hash_matches": true,
		},
		"execution_context": {"initiated_by": "agent"},
	}
}

test_access_trusted_approval_service_execute_allowed if {
	access.decision.allow == true with input as {
		"actor": _manager_actor,
		"action": "access.execute",
		"resource": {
			"requester_user_id": _employee_actor.user_id,
			"approval_status": "approved",
			"is_expired": false,
			"parameter_hash_matches": true,
		},
		"execution_context": {"initiated_by": "approval_service"},
	}
}

_worker_actor := {
	"user_id": "00000000-0000-7000-8000-000000000000",
	"roles": [],
	"department_ids": [],
	"is_service_account": true,
	"must_change_password": false,
	"actor_type": "worker",
}

_valid_worker_resource := {
	"access_request_id": "00000000-0000-7000-8000-000000000101",
	"approval_request_id": "00000000-0000-7000-8000-000000000201",
	"requester_user_id": _employee_actor.user_id,
	"approval_status": "approved",
	"access_request_status": "approved",
	"is_expired": false,
	"is_cancelled": false,
	"is_revoked": false,
	"parameter_hash_matches": true,
}

_valid_worker_provenance := {
	"approval_decision_id": "00000000-0000-7000-8000-000000000301",
	"approval_request_id": "00000000-0000-7000-8000-000000000201",
	"access_request_id": "00000000-0000-7000-8000-000000000101",
	"approver_user_id": _manager_actor.user_id,
	"approver_is_human": true,
	"approver_is_service_account": false,
	"approver_is_active": true,
	"decision": "approved",
}

test_access_provisioning_worker_valid_allowed if {
	access.decision.allow == true with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
}

test_access_worker_denied_other_actions if {
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.decide",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
}

test_access_direct_employee_manager_agent_service_execute_denied if {
	# Employee attempting access.execute
	access.decision.allow == false with input as {
		"actor": _employee_actor,
		"action": "access.execute",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "user"},
	}
	# Manager attempting access.execute directly
	access.decision.allow == false with input as {
		"actor": _manager_actor,
		"action": "access.execute",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "user"},
	}
	# Agent attempting access.execute
	access.decision.allow == false with input as {
		"actor": {
			"user_id": _manager_actor.user_id,
			"roles": ["manager"],
			"is_service_account": false,
			"must_change_password": false,
			"actor_type": "agent",
		},
		"action": "access.execute",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
	# Generic service account attempting access.execute
	access.decision.allow == false with input as {
		"actor": {
			"user_id": "00000000-0000-7000-8000-000000000088",
			"roles": ["admin"],
			"is_service_account": true,
			"must_change_password": false,
			"actor_type": "service",
		},
		"action": "access.execute",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
}

test_access_worker_self_approved_and_bad_provenance_and_states_denied if {
	# Self-approved provenance denied
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": object.union(_valid_worker_provenance, {"approver_user_id": _employee_actor.user_id}),
	}
	# Missing provenance denied
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "provisioning_worker"},
	}
	# Mismatched request_id in provenance denied
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": _valid_worker_resource,
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": object.union(_valid_worker_provenance, {"access_request_id": "00000000-0000-7000-8000-000000000999"}),
	}
	# Expired denied
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": object.union(_valid_worker_resource, {"is_expired": true}),
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
	# Cancelled denied
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": object.union(_valid_worker_resource, {"is_cancelled": true}),
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
	# Revoked denied
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": object.union(_valid_worker_resource, {"is_revoked": true}),
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
	# Rejected denied
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": object.union(_valid_worker_resource, {"approval_status": "rejected"}),
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
	# Parameter hash mismatch denied
	access.decision.allow == false with input as {
		"actor": _worker_actor,
		"action": "access.execute",
		"resource": object.union(_valid_worker_resource, {"parameter_hash_matches": false}),
		"execution_context": {"initiated_by": "provisioning_worker"},
		"approval_provenance": _valid_worker_provenance,
	}
}

test_tools_default_deny if {
	tools.allow == false with input as {}
}

test_knowledge_agent_allowed if {
	tools.decision.allow == true with input as {
		"actor": _employee_actor,
		"agent": "knowledge_agent",
		"tool": "knowledge.query",
	}
}

test_it_support_agent_tools_allowed if {
	tools.decision.allow == true with input as {
		"actor": _employee_actor,
		"agent": "it_support_agent",
		"tool": "tickets.create",
	}
	tools.decision.allow == true with input as {
		"actor": _manager_actor,
		"agent": "it_support_agent",
		"tool": "tickets.list_own",
	}
	tools.decision.allow == true with input as {
		"actor": _admin_actor,
		"agent": "it_support_agent",
		"tool": "tickets.get_own",
	}
}

test_access_request_agent_tools_allowed if {
	tools.decision.allow == true with input as {
		"actor": _employee_actor,
		"agent": "access_request_agent",
		"tool": "access.list_resources",
	}
	tools.decision.allow == true with input as {
		"actor": _employee_actor,
		"agent": "access_request_agent",
		"tool": "access.create_request",
	}
}

test_unknown_agent_or_tool_denied if {
	tools.decision.allow == false with input as {
		"actor": _admin_actor,
		"agent": "unknown_agent",
		"tool": "knowledge.query",
	}
	tools.decision.allow == false with input as {
		"actor": _admin_actor,
		"agent": "knowledge_agent",
		"tool": "tickets.create",
	}
}

test_must_change_password_denied if {
	tools.decision.allow == false with input as {
		"actor": {
			"user_id": "00000000-0000-7000-8000-000000000001",
			"roles": ["employee"],
			"department_ids": [],
			"is_service_account": false,
			"must_change_password": true,
		},
		"agent": "knowledge_agent",
		"tool": "knowledge.query",
	}
}

test_service_account_denied if {
	tools.decision.allow == false with input as {
		"actor": {
			"user_id": "00000000-0000-7000-8000-000000000099",
			"roles": ["admin"],
			"department_ids": [],
			"is_service_account": true,
			"must_change_password": false,
		},
		"agent": "knowledge_agent",
		"tool": "knowledge.query",
	}
}

test_forbidden_grant_and_approve_tools_denied if {
	tools.decision.allow == false with input as {
		"actor": _admin_actor,
		"agent": "access_request_agent",
		"tool": "access.grant",
	}
	tools.decision.allow == false with input as {
		"actor": _admin_actor,
		"agent": "access_request_agent",
		"tool": "access.approve",
	}
}

test_unknown_role_denied if {
	tools.decision.allow == false with input as {
		"actor": {
			"user_id": "00000000-0000-7000-8000-000000000004",
			"roles": ["guest"],
			"department_ids": [],
			"is_service_account": false,
			"must_change_password": false,
		},
		"agent": "knowledge_agent",
		"tool": "knowledge.query",
	}
}
