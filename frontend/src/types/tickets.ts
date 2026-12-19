export type TicketCategory =
  | "hardware"
  | "software"
  | "network"
  | "account_access"
  | "email"
  | "other";

export type TicketPriority = "low" | "medium" | "high" | "critical";

export type TicketStatus =
  | "open"
  | "assigned"
  | "in_progress"
  | "waiting_for_employee"
  | "resolved"
  | "closed";

export type TicketSource = "web" | "assistant";

export type TicketEventType =
  | "created"
  | "status_changed"
  | "assigned"
  | "priority_changed"
  | "commented"
  | "ai_suggested";

export interface TicketUserSummary {
  id: string;
  employee_code: string;
  full_name: string;
  email: string;
}

export interface ItAdminUserSummary extends TicketUserSummary {
  job_title: string | null;
  is_active: boolean;
}

export interface TicketCreateRequest {
  title: string;
  description: string;
  category: TicketCategory;
  priority?: TicketPriority;
  source?: TicketSource;
  idempotency_key?: string | null;
}

export interface TicketListParams {
  limit?: number;
  offset?: number;
  status?: TicketStatus;
  priority?: TicketPriority;
  category?: TicketCategory;
  assignee_id?: string;
  q?: string;
}

export interface TicketAssignRequest {
  assignee_id: string;
}

export interface TicketPriorityUpdateRequest {
  priority: TicketPriority;
}

export interface TicketStatusUpdateRequest {
  status: TicketStatus;
}

export interface TicketCommentCreateRequest {
  body: string;
  is_internal?: boolean;
}

export interface TicketCommentResponse {
  id: string;
  ticket_id: string;
  author: TicketUserSummary;
  body: string;
  is_internal: boolean;
  created_at: string;
}

export interface TicketEventResponse {
  id: string;
  ticket_id: string;
  actor: TicketUserSummary | null;
  event_type: TicketEventType;
  from_value: string | null;
  to_value: string | null;
  created_at: string;
}

export interface TicketSummaryResponse {
  id: string;
  ticket_number: number;
  title: string;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  source: TicketSource;
  requester: TicketUserSummary;
  assignee: TicketUserSummary | null;
  resolved_at: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TicketDetailResponse extends TicketSummaryResponse {
  description: string;
  ai_suggestion: string | null;
  workflow_execution_id: string | null;
  comments: TicketCommentResponse[];
  events: TicketEventResponse[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
