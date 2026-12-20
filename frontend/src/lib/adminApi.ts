import { apiRequest } from "@/lib/apiClient";
import type {
  AdminDepartment,
  AdminSystemSettingsResponse,
  AdminUserDetail,
  AdminUserListItem,
  AdminWorkflowDetail,
  AdminWorkflowSummary,
  AgentDirectoryResponse,
  AuditLogItem,
  CreateDepartmentPayload,
  CreateEmployeePayload,
  EditableSystemSettingItem,
  PaginatedResponse,
  RoleLiteral,
  RoleSummaryItem,
  UpdateDepartmentPayload,
  UpdateEmployeePayload,
} from "@/types/admin";

function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") {
      qs.set(k, String(v));
    }
  }
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}

export function listAdminUsers(params: {
  limit?: number;
  offset?: number;
  is_active?: boolean | null;
  department_id?: string;
  role?: string;
  q?: string;
}) {
  return apiRequest<PaginatedResponse<AdminUserListItem>>(
    `/users${buildQuery(params)}`,
  );
}

export function createAdminUser(payload: CreateEmployeePayload) {
  return apiRequest<AdminUserDetail>("/users", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAdminUser(userId: string, payload: UpdateEmployeePayload) {
  return apiRequest<AdminUserDetail>(`/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function activateAdminUser(userId: string) {
  return apiRequest<AdminUserDetail>(`/users/${userId}/activate`, {
    method: "POST",
  });
}

export function deactivateAdminUser(userId: string) {
  return apiRequest<AdminUserDetail>(`/users/${userId}/deactivate`, {
    method: "POST",
  });
}

export function updateAdminUserRoles(
  userId: string,
  payload: { role_names: RoleLiteral[]; primary_role: RoleLiteral },
) {
  return apiRequest<AdminUserDetail>(`/users/${userId}/roles`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function listRolesCatalog() {
  return apiRequest<RoleSummaryItem[]>("/roles");
}

export function listAdminDepartments(isActive?: boolean | null) {
  return apiRequest<AdminDepartment[]>(
    `/departments${buildQuery({ is_active: isActive })}`,
  );
}

export function createAdminDepartment(payload: CreateDepartmentPayload) {
  return apiRequest<AdminDepartment>("/departments", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAdminDepartment(
  departmentId: string,
  payload: UpdateDepartmentPayload,
) {
  return apiRequest<AdminDepartment>(`/departments/${departmentId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteAdminDepartment(departmentId: string) {
  return apiRequest<void>(`/departments/${departmentId}`, {
    method: "DELETE",
  });
}

export function getAdminAgentsOverview() {
  return apiRequest<AgentDirectoryResponse>("/admin/agents");
}

export function listAdminWorkflows(params: {
  limit?: number;
  offset?: number;
  status?: string;
  agent?: string;
  q?: string;
}) {
  return apiRequest<PaginatedResponse<AdminWorkflowSummary>>(
    `/admin/workflows${buildQuery(params)}`,
  );
}

export function getAdminWorkflowDetail(workflowId: string) {
  return apiRequest<AdminWorkflowDetail>(`/admin/workflows/${workflowId}`);
}

export function listAdminAuditLogs(params: {
  limit?: number;
  offset?: number;
  action?: string;
  category?: string;
  outcome?: string;
  resource_type?: string;
  date_from?: string;
  date_to?: string;
  q?: string;
}) {
  return apiRequest<PaginatedResponse<AuditLogItem>>(
    `/admin/audit-logs${buildQuery(params)}`,
  );
}

export function getAdminSystemSettings() {
  return apiRequest<AdminSystemSettingsResponse>("/admin/settings");
}

export function updateAdminSystemSetting(
  key: string,
  value: Record<string, unknown>,
) {
  return apiRequest<EditableSystemSettingItem>(
    `/admin/settings/${encodeURIComponent(key)}`,
    {
      method: "PUT",
      body: JSON.stringify({ value }),
    },
  );
}
