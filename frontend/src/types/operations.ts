export type PreviewRole = "administrator" | "manager" | "employee";

export type ThemeMode = "dark" | "light";

export type BackendHealthStatus = "checking" | "connected" | "disconnected";

export type StatusTone = "success" | "warning" | "danger" | "info" | "neutral";

export type NavIconName =
  | "overview"
  | "assistant"
  | "tickets"
  | "access"
  | "knowledge"
  | "notifications"
  | "profile"
  | "approvals"
  | "users"
  | "departments"
  | "agents"
  | "workflows"
  | "policies"
  | "audit"
  | "analytics"
  | "settings"
  | "activity";

export interface NavItem {
  id: string;
  label: string;
  path: string;
  icon: NavIconName;
  group: string;
  badge?: string;
}

export interface KpiMetric {
  id: string;
  label: string;
  value: string;
  helper: string;
  trend?: string;
  tone?: StatusTone;
}

export interface WorkflowRequestRow {
  id: string;
  requester: string;
  department: string;
  category: string;
  summary: string;
  agent: string;
  status: string;
  tone: StatusTone;
  updatedAt: string;
}

export interface ApprovalItem {
  id: string;
  requestNumber: string;
  requester: string;
  department: string;
  resource: string;
  accessLevel: string;
  justification: string;
  policyCheck: string;
  expiresIn: string;
}

export interface ActivityEvent {
  id: string;
  actor: string;
  action: string;
  target: string;
  timestamp: string;
  tone: StatusTone;
}

export interface ComplianceItem {
  id: string;
  control: string;
  status: string;
  tone: StatusTone;
  detail: string;
}

export interface HealthLiveResponse {
  status: string;
  service: string;
}

export interface HealthReadyResponse {
  status: string;
  checks?: Record<string, string>;
}
