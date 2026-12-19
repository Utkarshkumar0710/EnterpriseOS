export type AccessRequestStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "expired"
  | "execution_pending"
  | "executed"
  | "execution_failed";

export type ApprovalRequestStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "expired";

export type ApprovalDecisionChoice = "approved" | "rejected";

export type ApproverStrategy = "direct_manager" | "department_head" | "admin";

export interface RequestableResource {
  resource_id: string;
  name: string;
  category: string;
  description: string;
  allowed_access_levels: string[];
  requires_justification: boolean;
}

export interface AccessResourceListResponse {
  items: RequestableResource[];
  total: number;
}

export interface AccessRequestCreateInput {
  resource_id: string;
  requested_access_level: string;
  justification: string;
  idempotency_key?: string | null;
}

export interface ApprovalDecisionResponse {
  id: string;
  approval_request_id: string;
  actor_user_id: string;
  decision: ApprovalDecisionChoice;
  reason: string;
  parameter_hash: string;
  idempotency_key: string;
  created_at: string;
}

export interface AccessGrantResponse {
  id: string;
  access_request_id: string;
  approval_decision_id: string;
  user_id: string;
  resource_identifier: string;
  access_level: string;
  status: "active" | "revoked" | "expired";
  external_grant_id: string | null;
  is_mock: boolean;
  granted_at: string;
  expires_at: string | null;
}

export interface AccessRequestResponse {
  id: string;
  requester_user_id: string;
  resource_identifier: string;
  requested_access_level: string;
  business_justification: string;
  status: AccessRequestStatus;
  workflow_execution_id: string | null;
  parameter_hash: string | null;
  expires_at: string | null;
  decided_at: string | null;
  executed_at: string | null;
  approval_request_id: string | null;
  assigned_approver_id: string | null;
  idempotency_key: string;
  created_at: string;
  updated_at: string;
}

export interface AccessRequestDetailResponse extends AccessRequestResponse {
  decision: ApprovalDecisionResponse | null;
  grant: AccessGrantResponse | null;
}

export interface PaginatedAccessRequestsResponse {
  items: AccessRequestResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApprovalRequestSummaryResponse {
  id: string;
  access_request_id: string;
  requester_user_id: string;
  requester_name: string;
  requester_email: string;
  resource_identifier: string;
  requested_access_level: string;
  assigned_approver_id: string;
  approver_strategy: ApproverStrategy;
  status: ApprovalRequestStatus;
  access_request_status: AccessRequestStatus;
  expires_at: string;
  decided_at: string | null;
  created_at: string;
}

export interface ApprovalRequestDetailResponse
  extends ApprovalRequestSummaryResponse {
  business_justification: string;
  parameter_hash: string;
  workflow_execution_id: string | null;
  decision: ApprovalDecisionResponse | null;
  grant: AccessGrantResponse | null;
}

export interface PaginatedApprovalsResponse {
  items: ApprovalRequestSummaryResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApprovalDecisionCreateRequest {
  decision: ApprovalDecisionChoice;
  reason: string;
  idempotency_key: string;
}

export interface ApprovalDecisionResultResponse {
  approval_request: ApprovalRequestDetailResponse;
  replayed: boolean;
}
