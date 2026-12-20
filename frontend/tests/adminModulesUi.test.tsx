// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AdminAgentsPage } from "@/features/admin/AdminAgentsPage";
import { AdminAuditLogsPage } from "@/features/admin/AdminAuditLogsPage";
import { AdminDepartmentsPage } from "@/features/admin/AdminDepartmentsPage";
import { AdminEmployeesPage } from "@/features/admin/AdminEmployeesPage";
import { AdminSettingsPage } from "@/features/admin/AdminSettingsPage";
import { AdminWorkflowsPage } from "@/features/admin/AdminWorkflowsPage";
import * as adminApi from "@/lib/adminApi";

vi.mock("@/lib/adminApi", () => ({
  listAdminUsers: vi.fn(),
  createAdminUser: vi.fn(),
  updateAdminUser: vi.fn(),
  activateAdminUser: vi.fn(),
  deactivateAdminUser: vi.fn(),
  updateAdminUserRoles: vi.fn(),
  listAdminDepartments: vi.fn(),
  createAdminDepartment: vi.fn(),
  updateAdminDepartment: vi.fn(),
  deleteAdminDepartment: vi.fn(),
  getAdminAgentsOverview: vi.fn(),
  listAdminWorkflows: vi.fn(),
  getAdminWorkflowDetail: vi.fn(),
  listAdminAuditLogs: vi.fn(),
  getAdminSystemSettings: vi.fn(),
  updateAdminSystemSetting: vi.fn(),
}));

describe("Phase 10.3 Admin UI Modules", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders AdminEmployeesPage with directory rows", async () => {
    vi.mocked(adminApi.listAdminUsers).mockResolvedValue({
      items: [
        {
          id: "u-1",
          employee_code: "EMP-1001",
          email: "ada@enterpriseos.local",
          full_name: "Ada Lovelace",
          job_title: "Principal Engineer",
          manager_id: null,
          is_active: true,
          must_change_password: false,
          roles: [{ id: "r-1", name: "admin", description: null, is_primary: true }],
          departments: [
            {
              department_id: "d-1",
              department_name: "Engineering",
              department_code: "ENG",
              team_id: null,
              team_name: null,
              is_primary: true,
            },
          ],
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
    vi.mocked(adminApi.listAdminDepartments).mockResolvedValue([]);

    render(<AdminEmployeesPage />);
    await waitFor(() => {
      expect(screen.getByText("Ada Lovelace")).toBeTruthy();
      expect(screen.getByText("EMP-1001")).toBeTruthy();
    });
  });

  it("renders AdminDepartmentsPage with employee counts", async () => {
    vi.mocked(adminApi.listAdminDepartments).mockResolvedValue([
      {
        id: "d-1",
        name: "Engineering",
        code: "ENG",
        head_user_id: null,
        is_active: true,
        employee_count: 14,
        teams: [],
      },
    ]);

    render(<AdminDepartmentsPage />);
    await waitFor(() => {
      expect(screen.getByText("Engineering")).toBeTruthy();
      expect(screen.getByText("14")).toBeTruthy();
    });
  });

  it("renders AdminAgentsPage separating static metadata and runtime stats", async () => {
    vi.mocked(adminApi.getAdminAgentsOverview).mockResolvedValue({
      agents: [
        {
          agent_name: "knowledge_agent",
          display_name: "Knowledge Base Agent",
          agent_type: "Retrieval-Augmented Q&A",
          description: "Answers policy questions.",
          responsibilities: ["Search authorized chunks"],
          allowed_tools: [
            {
              tool_name: "knowledge.query",
              action: "read",
              resource_type: "knowledge_base",
              description: "KB search",
              timeout_seconds: 10,
            },
          ],
          runtime_stats: {
            total_executions: 5,
            completed_count: 4,
            failed_count: 1,
            awaiting_approval_count: 0,
            last_execution_at: null,
          },
        },
      ],
      recent_workflows: [],
    });

    render(<AdminAgentsPage />);
    await waitFor(() => {
      expect(screen.getByText("Knowledge Base Agent")).toBeTruthy();
      expect(screen.getByText(/knowledge\.query/)).toBeTruthy();
    });
  });

  it("renders AdminWorkflowsPage, AdminAuditLogsPage, and AdminSettingsPage", async () => {
    vi.mocked(adminApi.listAdminWorkflows).mockResolvedValue({
      items: [
        {
          id: "wf-12345678",
          conversation_id: "c-1",
          actor_user_id: "u-1",
          actor_email: "emp@enterpriseos.local",
          status: "completed",
          selected_agent: "knowledge_agent",
          error_code: null,
          started_at: new Date().toISOString(),
          completed_at: new Date().toISOString(),
          duration_ms: 42.5,
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
    vi.mocked(adminApi.listAdminAuditLogs).mockResolvedValue({
      items: [
        {
          id: 99,
          occurred_at: new Date().toISOString(),
          actor_type: "user",
          actor_user_id: "u-1",
          actor_email: "admin@enterpriseos.local",
          actor_agent: null,
          action: "auth.login_success",
          category: "auth",
          resource_type: "user",
          resource_id: "u-1",
          outcome: "success",
          request_id: "req-1",
          workflow_execution_id: null,
          ip_address: "127.0.0.1",
          details: { safe: true },
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
    vi.mocked(adminApi.getAdminSystemSettings).mockResolvedValue({
      app_name: "EnterpriseOS",
      app_env: "development",
      llm_provider: "mock",
      llm_model: "mock-enterprise-v1",
      llm_default_is_mock: true,
      ollama_base_url: "http://127.0.0.1:11434",
      opa_url: "http://127.0.0.1:8181",
      opa_timeout_ms: 2500,
      opa_fail_closed: true,
      provisioning_worker_enabled: false,
      access_request_ttl_hours: 72,
      rate_limit_window_seconds: 60,
      rate_limit_login_ip_limit: 10,
      rate_limit_login_email_limit: 5,
      rate_limit_kb_query_limit: 30,
      rate_limit_assistant_message_limit: 20,
      health: { database: "ok", redis: "ok", opa: "ok", ollama: "ok" },
      persisted_settings: [],
    });

    render(<AdminWorkflowsPage />);
    await waitFor(() => {
      expect(screen.getByText("emp@enterpriseos.local")).toBeTruthy();
    });

    render(<AdminAuditLogsPage />);
    await waitFor(() => {
      expect(screen.getByText("auth.login_success")).toBeTruthy();
    });

    render(<AdminSettingsPage />);
    await waitFor(() => {
      expect(screen.getByText(/2500 ms/)).toBeTruthy();
      expect(screen.getByText(/Disabled \(Safe Default\)/)).toBeTruthy();
    });
  });
});
