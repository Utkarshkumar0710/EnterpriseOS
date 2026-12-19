# EnterpriseOS — OPA Tool Authorization Policy (Phase 5.2)
package enterpriseos.tools

import rego.v1

default allow := false

_allowed_roles := {"employee", "manager", "admin"}

_agent_tools := {
	"knowledge_agent": {"knowledge.query"},
	"it_support_agent": {"tickets.create", "tickets.list_own", "tickets.get_own"},
	"access_request_agent": {"access.list_resources", "access.create_request"},
}

_forbidden_tools := {"access.grant", "access.approve"}

_has_valid_role if {
	some role in input.actor.roles
	role in _allowed_roles
}

_is_allowed_pair if {
	allowed_set := _agent_tools[input.agent]
	input.tool in allowed_set
}

_blocked_by_password_change if {
	input.actor.must_change_password == true
}

_blocked_by_service_account if {
	input.actor.is_service_account == true
}

_blocked_by_forbidden_tool if {
	input.tool in _forbidden_tools
}

allow if {
	not _blocked_by_password_change
	not _blocked_by_service_account
	not _blocked_by_forbidden_tool
	_has_valid_role
	_is_allowed_pair
}

reasons contains "Password change required before tool execution." if {
	_blocked_by_password_change
}

reasons contains "Service accounts are not permitted to invoke assistant tools." if {
	_blocked_by_service_account
}

reasons contains "Direct permission granting or approval tools are forbidden." if {
	_blocked_by_forbidden_tool
}

reasons contains "Actor lacks an active authorized role." if {
	not _has_valid_role
}

reasons contains "Agent is not permitted to invoke the requested tool." if {
	not _is_allowed_pair
}

decision := {
	"allow": allow,
	"reasons": sort([r | some r in reasons]),
}
