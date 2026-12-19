import type { DailyWorkflowPoint, PolicySegment } from "@/components/Charts";
import type { GovernanceStage } from "@/components/GovernancePipeline";
import type {
  ActivityEvent,
  ApprovalItem,
  ComplianceItem,
  KpiMetric,
  WorkflowRequestRow,
} from "@/types/operations";

/**
 * SYNTHETIC DEMONSTRATION DATA (Phase 1.3.1 Preview Only).
 * These values do NOT come from a real company or live database.
 */

export const ADMIN_KPIS: KpiMetric[] = [
  {
    id: "adm-emp",
    label: "Simulated Workforce",
    value: "200",
    helper: "Synthetic org across 8 departments",
    trend: "Preview",
    tone: "info",
  },
  {
    id: "adm-wf",
    label: "Workflows (24h)",
    value: "148",
    helper: "96.6% completed · 5 awaiting approval",
    trend: "+12%",
    tone: "success",
  },
  {
    id: "adm-appr",
    label: "Pending Approvals",
    value: "7",
    helper: "Human-in-the-loop gated actions",
    trend: "Gated",
    tone: "warning",
  },
  {
    id: "adm-sec",
    label: "Policy Blocks (24h)",
    value: "4",
    helper: "Fail-closed OPA & RBAC denials",
    trend: "0 Bypass",
    tone: "success",
  },
];

export const ADMIN_WORKFLOW_STATS: Array<{
  agent: string;
  runs: string;
  avgLatency: string;
  status: string;
}> = [
  {
    agent: "Orchestrator (LangGraph)",
    runs: "148",
    avgLatency: "1.4s",
    status: "Simulated",
  },
  {
    agent: "Knowledge Agent (RAG)",
    runs: "79",
    avgLatency: "0.9s",
    status: "Simulated",
  },
  {
    agent: "IT Support Agent",
    runs: "41",
    avgLatency: "1.2s",
    status: "Simulated",
  },
  {
    agent: "Access Request Agent",
    runs: "28",
    avgLatency: "1.6s",
    status: "Simulated",
  },
];

export const ADMIN_COMPLIANCE: ComplianceItem[] = [
  {
    id: "c-1",
    control: "INV-1 Approval Gate",
    status: "Design Enforced",
    tone: "success",
    detail: "Privileged access requires DB-verified human decision",
  },
  {
    id: "c-2",
    control: "INV-2 No Self-Approval",
    status: "Design Enforced",
    tone: "success",
    detail: "Agents and requesters barred from approval decisions",
  },
  {
    id: "c-3",
    control: "INV-4 RAG SQL Filter",
    status: "Planned (Phase 5)",
    tone: "info",
    detail: "Document permissions enforced in pgvector SQL query",
  },
  {
    id: "c-4",
    control: "INV-6 OPA Fail-Closed",
    status: "Placeholder Active",
    tone: "warning",
    detail: "Default-deny Rego policies loaded in Phase 1.2.1",
  },
];

export const ADMIN_REQUESTS: WorkflowRequestRow[] = [
  {
    id: "AR-0087",
    requester: "A. Patel (Demo)",
    department: "Engineering",
    category: "Access Request",
    summary: "Write access to org/payments-api (Mock GitHub)",
    agent: "Access Request Agent",
    status: "Pending Approval",
    tone: "warning",
    updatedAt: "4m ago",
  },
  {
    id: "IT-1042",
    requester: "M. Chen (Demo)",
    department: "Finance",
    category: "IT Support",
    summary: "VPN certificate renewal failing on macOS",
    agent: "IT Support Agent",
    status: "In Progress",
    tone: "info",
    updatedAt: "18m ago",
  },
  {
    id: "AR-0086",
    requester: "S. Nair (Demo)",
    department: "Operations",
    category: "Access Request",
    summary: "Admin role on billing-ledger (restricted)",
    agent: "Access Request Agent",
    status: "Policy Denied",
    tone: "danger",
    updatedAt: "42m ago",
  },
  {
    id: "IT-1041",
    requester: "R. Gomez (Demo)",
    department: "Sales",
    category: "IT Support",
    summary: "SSO MFA token reset",
    agent: "IT Support Agent",
    status: "Resolved",
    tone: "success",
    updatedAt: "1h ago",
  },
];

export const ADMIN_ACTIVITY: ActivityEvent[] = [
  {
    id: "aa-1",
    actor: "OPA Policy Engine",
    action: "denied privileged request",
    target: "AR-0086",
    timestamp: "42m ago · Synthetic",
    tone: "danger",
  },
  {
    id: "aa-2",
    actor: "Manager (Demo)",
    action: "approved access request",
    target: "AR-0085",
    timestamp: "1h ago · Synthetic",
    tone: "success",
  },
  {
    id: "aa-3",
    actor: "IT Support Agent",
    action: "opened ticket",
    target: "IT-1042",
    timestamp: "18m ago · Synthetic",
    tone: "info",
  },
];

export const MANAGER_KPIS: KpiMetric[] = [
  {
    id: "mgr-pend",
    label: "Pending Approvals",
    value: "3",
    helper: "Direct reports awaiting your decision",
    trend: "Action Needed",
    tone: "warning",
  },
  {
    id: "mgr-team",
    label: "Open Team Requests",
    value: "9",
    helper: "5 IT tickets · 4 access requests",
    trend: "Engineering",
    tone: "info",
  },
  {
    id: "mgr-sla",
    label: "Avg Approval Time",
    value: "1.8h",
    helper: "24h SLA threshold (synthetic)",
    trend: "On Track",
    tone: "success",
  },
  {
    id: "mgr-dec",
    label: "Decided This Week",
    value: "14",
    helper: "12 approved · 2 rejected with reason",
    trend: "Audited",
    tone: "neutral",
  },
];

export const MANAGER_APPROVALS: ApprovalItem[] = [
  {
    id: "ap-1",
    requestNumber: "AR-0087",
    requester: "A. Patel (Demo)",
    department: "Engineering",
    resource: "org/payments-api (Mock GitHub)",
    accessLevel: "write",
    justification: "Assigned to Sprint 14 payment webhook migration.",
    policyCheck: "OPA Eligible",
    expiresIn: "18h",
  },
  {
    id: "ap-2",
    requestNumber: "AR-0089",
    requester: "L. Kim (Demo)",
    department: "Engineering",
    resource: "staging-observability-logs",
    accessLevel: "read",
    justification: "Investigating intermittent checkout latency.",
    policyCheck: "OPA Eligible",
    expiresIn: "21h",
  },
  {
    id: "ap-3",
    requestNumber: "AR-0090",
    requester: "D. Brooks (Demo)",
    department: "Engineering",
    resource: "ci-runner-admin-group",
    accessLevel: "admin",
    justification: "Configure self-hosted runner cache.",
    policyCheck: "Requires Reason",
    expiresIn: "23h",
  },
];

export const MANAGER_TEAM_REQUESTS: WorkflowRequestRow[] = [
  ADMIN_REQUESTS[0],
  {
    id: "IT-1039",
    requester: "L. Kim (Demo)",
    department: "Engineering",
    category: "IT Support",
    summary: "Docker Desktop WSL2 memory cap increase",
    agent: "IT Support Agent",
    status: "Waiting for Employee",
    tone: "warning",
    updatedAt: "35m ago",
  },
  {
    id: "AR-0085",
    requester: "J. Silva (Demo)",
    department: "Engineering",
    category: "Access Request",
    summary: "Read access to org/design-tokens",
    agent: "Access Request Agent",
    status: "Completed",
    tone: "success",
    updatedAt: "2h ago",
  },
];

export const MANAGER_ACTIVITY: ActivityEvent[] = [
  {
    id: "ma-1",
    actor: "A. Patel (Demo)",
    action: "submitted access request",
    target: "AR-0087",
    timestamp: "4m ago · Synthetic",
    tone: "warning",
  },
  {
    id: "ma-2",
    actor: "IT Support",
    action: "requested clarification on",
    target: "IT-1039",
    timestamp: "35m ago · Synthetic",
    tone: "info",
  },
  {
    id: "ma-3",
    actor: "Mock GitHub Adapter",
    action: "granted read access for",
    target: "AR-0085",
    timestamp: "2h ago · Synthetic",
    tone: "success",
  },
];

export const EMPLOYEE_KPIS: KpiMetric[] = [
  {
    id: "emp-open",
    label: "My Open Tickets",
    value: "2",
    helper: "1 in progress · 1 awaiting your reply",
    trend: "Active",
    tone: "info",
  },
  {
    id: "emp-acc",
    label: "Access Requests",
    value: "2",
    helper: "1 pending manager approval · 1 granted",
    trend: "1 Pending",
    tone: "warning",
  },
  {
    id: "emp-not",
    label: "Unread Notifications",
    value: "4",
    helper: "Ticket updates & approval alerts",
    trend: "Preview",
    tone: "neutral",
  },
  {
    id: "emp-kb",
    label: "Authorized KB Docs",
    value: "15",
    helper: "Public + Engineering scope (synthetic)",
    trend: "Filtered",
    tone: "success",
  },
];

export const EMPLOYEE_REQUESTS: WorkflowRequestRow[] = [
  {
    id: "AR-0087",
    requester: "You (Employee Demo)",
    department: "Engineering",
    category: "Access Request",
    summary: "Write access to org/payments-api (Mock GitHub)",
    agent: "Access Request Agent",
    status: "Pending Approval",
    tone: "warning",
    updatedAt: "4m ago",
  },
  {
    id: "IT-1039",
    requester: "You (Employee Demo)",
    department: "Engineering",
    category: "IT Support",
    summary: "Docker Desktop WSL2 memory cap increase",
    agent: "IT Support Agent",
    status: "Waiting for Employee",
    tone: "info",
    updatedAt: "35m ago",
  },
  {
    id: "AR-0085",
    requester: "You (Employee Demo)",
    department: "Engineering",
    category: "Access Request",
    summary: "Read access to org/design-tokens",
    agent: "Access Request Agent",
    status: "Completed",
    tone: "success",
    updatedAt: "2h ago",
  },
];

export const EMPLOYEE_NOTIFICATIONS: Array<{
  id: string;
  title: string;
  detail: string;
  time: string;
  tone: "success" | "warning" | "info";
}> = [
  {
    id: "en-1",
    title: "Approval Requested: AR-0087",
    detail: "Routed to your Engineering Manager for human approval.",
    time: "4m ago",
    tone: "warning",
  },
  {
    id: "en-2",
    title: "Ticket Updated: IT-1039",
    detail: "IT Admin asked you to confirm WSL2 .wslconfig memory limit.",
    time: "35m ago",
    tone: "info",
  },
  {
    id: "en-3",
    title: "Access Granted (Mock): AR-0085",
    detail: "Read access to org/design-tokens recorded by MockGitHubAdapter.",
    time: "2h ago",
    tone: "success",
  },
];

export const EMPLOYEE_ACTIVITY: ActivityEvent[] = [
  {
    id: "ea-1",
    actor: "Access Request Agent",
    action: "created approval task for",
    target: "AR-0087",
    timestamp: "4m ago · Synthetic",
    tone: "warning",
  },
  {
    id: "ea-2",
    actor: "Knowledge Agent",
    action: "answered policy query from",
    target: "POL-ACCESS-001",
    timestamp: "1h ago · Synthetic",
    tone: "info",
  },
  {
    id: "ea-3",
    actor: "Manager (Demo)",
    action: "approved your request",
    target: "AR-0085",
    timestamp: "2h ago · Synthetic",
    tone: "success",
  },
];

export const ADMIN_WORKFLOW_VOLUME_7D: DailyWorkflowPoint[] = [
  { day: "Mon", completed: 19, pending: 2, denied: 1 },
  { day: "Tue", completed: 24, pending: 3, denied: 0 },
  { day: "Wed", completed: 21, pending: 4, denied: 2 },
  { day: "Thu", completed: 28, pending: 2, denied: 1 },
  { day: "Fri", completed: 26, pending: 3, denied: 0 },
  { day: "Sat", completed: 14, pending: 1, denied: 0 },
  { day: "Sun", completed: 16, pending: 2, denied: 1 },
];

export const ADMIN_OPA_SEGMENTS: PolicySegment[] = [
  { label: "Allowed (Direct Tool)", count: 112, tone: "success" },
  { label: "Approval-Gated (HITL)", count: 31, tone: "warning" },
  { label: "Policy Denied (Fail-Closed)", count: 5, tone: "danger" },
];

export const ADMIN_GOVERNANCE_PIPELINE: GovernanceStage[] = [
  {
    id: "gs-1",
    stage: "Orchestrator",
    component: "LangGraph StateGraph (Planned Phase 6)",
    status: "Planned",
    tone: "info",
  },
  {
    id: "gs-2",
    stage: "Tool Gateway",
    component: "Schema + JWT Actor Injection",
    status: "Planned",
    tone: "info",
  },
  {
    id: "gs-3",
    stage: "OPA Policy Engine",
    component: "enterpriseos.access / .tools",
    status: "Placeholder",
    tone: "warning",
  },
  {
    id: "gs-4",
    stage: "Human Approval",
    component: "Manager Decision Gate (Phase 7)",
    status: "Preview",
    tone: "warning",
  },
  {
    id: "gs-5",
    stage: "Audit Trail",
    component: "Append-only Postgres Audit Log",
    status: "Planned",
    tone: "neutral",
  },
];

export const ADMIN_DEPARTMENTS: Array<{
  name: string;
  headcount: number;
  openRequests: number;
}> = [
  { name: "Engineering", headcount: 58, openRequests: 6 },
  { name: "IT & Security", headcount: 18, openRequests: 3 },
  { name: "Operations", headcount: 28, openRequests: 2 },
  { name: "Sales", headcount: 30, openRequests: 2 },
  { name: "Finance", headcount: 20, openRequests: 1 },
  { name: "HR & Legal", headcount: 22, openRequests: 1 },
  { name: "Marketing", headcount: 24, openRequests: 0 },
];

export const MANAGER_APPROVAL_HISTORY: Array<{
  id: string;
  requestNumber: string;
  requester: string;
  resource: string;
  decision: "Approved" | "Rejected";
  reason: string;
  decidedAt: string;
}> = [
  {
    id: "mh-1",
    requestNumber: "AR-0085",
    requester: "J. Silva (Demo)",
    resource: "org/design-tokens (read)",
    decision: "Approved",
    reason: "Confirmed UI foundation sprint assignment.",
    decidedAt: "2h ago",
  },
  {
    id: "mh-2",
    requestNumber: "AR-0082",
    requester: "D. Brooks (Demo)",
    resource: "prod-billing-db (admin)",
    decision: "Rejected",
    reason: "Production admin access requires security review.",
    decidedAt: "Yesterday",
  },
];

export const EMPLOYEE_LIFECYCLE_STAGES: GovernanceStage[] = [
  {
    id: "el-1",
    stage: "Request Submitted",
    component: "AR-0087 · Access Request Agent",
    status: "Recorded",
    tone: "success",
  },
  {
    id: "el-2",
    stage: "OPA Eligibility",
    component: "POL-ACCESS-001 Checked",
    status: "Simulated",
    tone: "info",
  },
  {
    id: "el-3",
    stage: "Manager Approval",
    component: "Awaiting Direct Manager",
    status: "Pending",
    tone: "warning",
  },
  {
    id: "el-4",
    stage: "Controlled Execution",
    component: "MockGitHubAdapter (Gated)",
    status: "Waiting",
    tone: "neutral",
  },
  {
    id: "el-5",
    stage: "Audit & Notify",
    component: "In-app + Audit Record",
    status: "Waiting",
    tone: "neutral",
  },
];
