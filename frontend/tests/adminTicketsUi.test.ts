import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AdminTicketDetailPanel } from "@/components/tickets/AdminTicketDetailPanel";
import { AuthContext } from "@/contexts/authContextStore";
import { AdminDashboard } from "@/features/dashboard/AdminDashboard";
import { AdminTicketsPage } from "@/features/tickets/AdminTicketsPage";
import { listActiveItAdmins } from "@/lib/ticketsApi";
import { setTokens, clearTokens } from "@/lib/tokenManager";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";
import type {
  ItAdminUserSummary,
  TicketDetailResponse,
} from "@/types/tickets";

const REQUESTER = {
  id: "01950000-0000-7000-8000-000000000001",
  employee_code: "EMP-0001",
  full_name: "Demo Employee",
  email: "employee.demo@enterpriseos.local",
};

const IT_ADMIN: ItAdminUserSummary = {
  id: "01950000-0000-7000-8000-000000000003",
  employee_code: "EMP-IT-0003",
  full_name: "Demo IT Admin",
  email: "admin.demo@enterpriseos.local",
  job_title: "IT Administrator",
  is_active: true,
};

function makeAdminTicketDetail(
  overrides: Partial<TicketDetailResponse> = {},
): TicketDetailResponse {
  return {
    id: "01950000-0000-7000-8000-000000000301",
    ticket_number: 309,
    title: "SSO certificate rotation needed",
    category: "account_access",
    priority: "critical",
    status: "in_progress",
    source: "web",
    requester: REQUESTER,
    assignee: IT_ADMIN,
    resolved_at: null,
    closed_at: null,
    created_at: "2026-12-17T08:00:00Z",
    updated_at: "2026-12-17T10:15:00Z",
    description: "SAML metadata certificate expires in 48 hours.",
    ai_suggestion: "Verify secondary IdP cert before rotating primary.",
    workflow_execution_id: null,
    comments: [
      {
        id: "ac-1",
        ticket_id: "01950000-0000-7000-8000-000000000301",
        author: REQUESTER,
        body: "Public requester note",
        is_internal: false,
        created_at: "2026-12-17T08:15:00Z",
      },
      {
        id: "ac-2",
        ticket_id: "01950000-0000-7000-8000-000000000301",
        author: IT_ADMIN,
        body: "Internal IT runbook step #4",
        is_internal: true,
        created_at: "2026-12-17T09:00:00Z",
      },
    ],
    events: [
      {
        id: "ae-1",
        ticket_id: "01950000-0000-7000-8000-000000000301",
        actor: REQUESTER,
        event_type: "created",
        from_value: null,
        to_value: "open",
        created_at: "2026-12-17T08:00:00Z",
      },
      {
        id: "ae-2",
        ticket_id: "01950000-0000-7000-8000-000000000301",
        actor: IT_ADMIN,
        event_type: "commented",
        from_value: null,
        to_value: "internal",
        created_at: "2026-12-17T09:00:00Z",
      },
    ],
    ...overrides,
  };
}

function makeAuthUser(
  roleName: "employee" | "manager" | "admin",
  departmentCode = "OPS",
): AuthenticatedUser {
  return {
    id: "01950000-0000-7000-8000-000000000003",
    employee_code: "EMP-0003",
    email: `${roleName}@enterpriseos.local`,
    full_name: `Demo ${roleName}`,
    job_title: roleName,
    manager_id: null,
    is_active: true,
    must_change_password: false,
    deactivated_at: null,
    deactivated_by: null,
    created_at: "2026-12-17T00:00:00Z",
    updated_at: "2026-12-17T00:00:00Z",
    roles: [
      {
        id: "01950000-0000-7000-8000-000000000099",
        name: roleName,
        description: roleName,
        is_primary: true,
      },
    ],
    departments: [
      {
        department_id: "01950000-0000-7000-8000-000000000050",
        department_name: departmentCode,
        department_code: departmentCode,
        team_id: null,
        team_name: null,
        is_primary: true,
      },
    ],
  };
}

describe("Phase 3.3.4 Administrator Ticket UI", () => {
  it("listActiveItAdmins fetches IT department and filters active IT admin users", async () => {
    setTokens("access", "refresh");
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify([
            {
              id: "dept-ops",
              code: "OPS",
              name: "Operations",
              is_active: true,
            },
            {
              id: "dept-it",
              code: "IT",
              name: "Information Technology",
              is_active: true,
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [IT_ADMIN],
            total: 1,
            limit: 100,
            offset: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    const admins = await listActiveItAdmins({
      baseUrl: "/api/v1",
      fetchImpl: fetchMock,
    });
    expect(admins).toEqual([IT_ADMIN]);
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      "/api/v1/departments?is_active=true",
    );
    expect(fetchMock.mock.calls[1]?.[0]).toBe(
      "/api/v1/users?is_active=true&role=admin&department_id=dept-it&limit=100",
    );
    clearTokens({ notify: false });
  });

  it("renders AdminTicketDetailPanel with AI suggestion, internal notes, valid transitions, and closed restrictions", () => {
    const baseProps = {
      itAdmins: [IT_ADMIN],
      onAssign: vi.fn(),
      onUpdatePriority: vi.fn(),
      onUpdateStatus: vi.fn(),
      onAddComment: vi.fn(),
    };

    const inProgHtml = renderToStaticMarkup(
      createElement(AdminTicketDetailPanel, {
        ...baseProps,
        ticket: makeAdminTicketDetail({ status: "in_progress" }),
      }),
    );
    expect(inProgHtml).toContain("TKT-309");
    expect(inProgHtml).toContain("Verify secondary IdP cert");
    expect(inProgHtml).toContain("Internal Note");
    expect(inProgHtml).toContain("Internal IT runbook step #4");
    expect(inProgHtml).toContain("Wait for Employee");
    expect(inProgHtml).toContain("Resolve Ticket");
    expect(inProgHtml).toContain("Assign Ticket");
    expect(inProgHtml).toContain("Update Priority");

    const closedHtml = renderToStaticMarkup(
      createElement(AdminTicketDetailPanel, {
        ...baseProps,
        ticket: makeAdminTicketDetail({
          status: "closed",
          resolved_at: "2026-12-17T10:30:00Z",
          closed_at: "2026-12-17T10:45:00Z",
        }),
      }),
    );
    expect(closedHtml).toContain("Closed tickets are terminal");
    expect(closedHtml).toContain("no longer accepts comments or notes");
  });

  it("renders AdminTicketsPage for IT Admin and restricts non-IT Admin", () => {
    const renderWithUser = (usr: AuthenticatedUser) =>
      renderToStaticMarkup(
        createElement(
          AuthContext.Provider,
          {
            value: {
              user: usr,
              status: "authenticated",
              login: vi.fn(),
              logout: vi.fn(),
              logoutAll: vi.fn(),
              changePassword: vi.fn(),
              refreshCurrentUser: vi.fn(),
            },
          },
          createElement(MemoryRouter, null, createElement(AdminTicketsPage)),
        ),
      );

    const itHtml = renderWithUser(makeAuthUser("admin", "IT"));
    expect(itHtml).toContain("IT Service Desk");
    expect(itHtml).toContain("Live Data");
    expect(itHtml).toContain("All Categories");
    expect(itHtml).toContain("All Assignees");

    const nonItHtml = renderWithUser(makeAuthUser("admin", "OPS"));
    expect(nonItHtml).toContain("IT Department Membership Required");
    expect(nonItHtml).not.toContain("All Assignees");
  });

  it("renders AdminDashboard IT Support Overview for IT Admin and hides company-wide count for non-IT Admin", () => {
    const renderDash = (usr: AuthenticatedUser) =>
      renderToStaticMarkup(
        createElement(
          AuthContext.Provider,
          {
            value: {
              user: usr,
              status: "authenticated",
              login: vi.fn(),
              logout: vi.fn(),
              logoutAll: vi.fn(),
              changePassword: vi.fn(),
              refreshCurrentUser: vi.fn(),
            },
          },
          createElement(
            MemoryRouter,
            null,
            createElement(AdminDashboard, {
              healthStatus: "connected",
              lastCheckedAt: null,
              onRefreshHealth: vi.fn(),
              searchQuery: "",
            }),
          ),
        ),
      );

    const itDash = renderDash(makeAuthUser("admin", "IT"));
    expect(itDash).toContain("IT Support Overview");
    expect(itDash).toContain("Total Tickets:");
    expect(itDash).toContain("Open IT Service Desk");
    expect(itDash).toContain("Synthetic Preview");

    const nonItDash = renderDash(makeAuthUser("admin", "OPS"));
    expect(nonItDash).toContain(
      "Company-wide IT Support Overview metrics are available only to Administrators with active IT department membership.",
    );
    expect(nonItDash).not.toContain("Total Tickets:");
  });

  it("routes /admin/tickets to AdminTicketsPage for admin and AccessDeniedPage for employee/manager", () => {
    const renderRoute = (
      roleName: "employee" | "manager" | "admin" | null,
      dept = "IT",
    ) =>
      renderToStaticMarkup(
        createElement(
          AuthContext.Provider,
          {
            value: {
              user: roleName ? makeAuthUser(roleName, dept) : null,
              status: roleName ? "authenticated" : "unauthenticated",
              login: vi.fn(),
              logout: vi.fn(),
              logoutAll: vi.fn(),
              changePassword: vi.fn(),
              refreshCurrentUser: vi.fn(),
            },
          },
          createElement(
            MemoryRouter,
            { initialEntries: ["/admin/tickets"] },
            createElement(AppRoutes, {
              theme: "dark",
              onToggleTheme: vi.fn(),
              healthStatus: "connected",
              lastCheckedAt: null,
              onRefreshHealth: vi.fn(),
              searchQuery: "",
              onSearchChange: vi.fn(),
            }),
          ),
        ),
      );

    expect(renderRoute("admin", "IT")).toContain("IT Service Desk");
    expect(renderRoute("employee")).toContain("Access Denied");
    expect(renderRoute("manager")).toContain("Access Denied");
    expect(renderRoute(null)).not.toContain("IT Service Desk");
  });
});
