export type RoleLiteral = "employee" | "manager" | "admin";

export interface RoleSummaryItem {
  id: string;
  name: RoleLiteral | string;
  description: string | null;
  is_primary?: boolean;
}

export interface DepartmentMembershipItem {
  department_id: string;
  department_name: string;
  department_code: string;
  team_id: string | null;
  team_name: string | null;
  is_primary: boolean;
}

export interface AdminUserListItem {
  id: string;
  employee_code: string;
  email: string;
  full_name: string;
  job_title: string | null;
  manager_id: string | null;
  is_active: boolean;
  must_change_password: boolean;
  roles: RoleSummaryItem[];
  departments: DepartmentMembershipItem[];
}

export interface AdminUserDetail extends AdminUserListItem {
  deactivated_at: string | null;
  deactivated_by: string | null;
  created_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface CreateEmployeePayload {
  email: string;
  full_name: string;
  job_title?: string | null;
  manager_id?: string | null;
  role_names: RoleLiteral[];
  primary_role: RoleLiteral;
  department_id: string;
  team_id?: string | null;
}

export interface UpdateEmployeePayload {
  full_name?: string;
  job_title?: string | null;
  manager_id?: string | null;
}

export interface TeamItem {
  id: string;
  department_id: string;
  name: string;
  is_active: boolean;
}

export interface AdminDepartment {
  id: string;
  name: string;
  code: string;
  head_user_id: string | null;
  is_active: boolean;
  employee_count: number;
  teams: TeamItem[];
}

export interface CreateDepartmentPayload {
  name: string;
  code: string;
  head_user_id?: string | null;
  is_active?: boolean;
}

export interface UpdateDepartmentPayload {
  name?: string;
  code?: string;
  head_user_id?: string | null;
  clear_head_user?: boolean;
  is_active?: boolean;
}

export interface AgentToolMetadata {
  tool_name: string;
  action: string;
  resource_type: string;
  description: string;
  timeout_seconds: number;
}

export interface AgentRuntimeStats {
  total_executions: number;
  completed_count: number;
  failed_count: number;
  awaiting_approval_count: number;
  last_execution_at: string | null;
}

export interface AgentDirectoryItem {
  agent_name: string;
  display_name: string;
  agent_type: string;
  description: string;
  responsibilities: string[];
  allowed_tools: AgentToolMetadata[];
  runtime_stats: AgentRuntimeStats;
}

export interface AdminWorkflowSummary {
  id: string;
  conversation_id: string;
  actor_user_id: string;
  actor_email: string | null;
  status: string;
  selected_agent: string | null;
  error_code: string | null;
  started_at: string;
  completed_at: string | null;
  duration_ms: number | null;
}

export interface AdminToolExecutionItem {
  id: string;
  agent_name: string;
  tool_name: string;
  outcome: string;
  latency_ms: number | null;
  started_at: string;
  completed_at: string | null;
  error_code: string | null;
}

export interface AdminWorkflowDetail extends AdminWorkflowSummary {
  tool_executions: AdminToolExecutionItem[];
}

export interface AgentDirectoryResponse {
  agents: AgentDirectoryItem[];
  recent_workflows: AdminWorkflowSummary[];
}

export interface AuditLogItem {
  id: number;
  occurred_at: string;
  actor_type: string;
  actor_user_id: string | null;
  actor_email: string | null;
  actor_agent: string | null;
  action: string;
  category: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: string;
  request_id: string | null;
  workflow_execution_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown> | null;
}

export interface ServiceDependencyHealth {
  database: string;
  redis: string;
  opa: string;
  ollama: string;
}

export interface EditableSystemSettingItem {
  key: string;
  value: Record<string, unknown>;
  updated_at: string | null;
}

export interface AdminSystemSettingsResponse {
  app_name: string;
  app_env: string;
  llm_provider: string;
  llm_model: string;
  llm_default_is_mock: boolean;
  ollama_base_url: string;
  opa_url: string;
  opa_timeout_ms: number;
  opa_fail_closed: boolean;
  provisioning_worker_enabled: boolean;
  access_request_ttl_hours: number;
  rate_limit_window_seconds: number;
  rate_limit_login_ip_limit: number;
  rate_limit_login_email_limit: number;
  rate_limit_kb_query_limit: number;
  rate_limit_assistant_message_limit: number;
  health: ServiceDependencyHealth;
  persisted_settings: EditableSystemSettingItem[];
}
