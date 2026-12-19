import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ManagerTicketDetailPanel } from "@/components/tickets/ManagerTicketDetailPanel";
import { AuthContext } from "@/contexts/authContextStore";
import { ManagerDashboard } from "@/features/dashboard/ManagerDashboard";
import { ManagerTicketsPage } from "@/features/tickets/ManagerTicketsPage";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";
import type { TicketDetailResponse } from "@/types/tickets";

const REPORT_USER = {
  id: "01950000-0000-7000-8000-000000000002",
  employee_code: "EMP-0002",
  full_name: "Direct Report User",
  email: "report.demo@enterpriseos.local",
};

const IT_ASSIGNEE = {
  id: "01950000-0000-7000-8000-000000000003",
  employee_code: "EMP-0003",
  full_name: "IT Admin User",
  email: "admin.demo@enterpriseos.local",
};

function makeManagerTicketDetail(
  overrides: Partial<TicketDetailResponse> = {},
): TicketDetailResponse {
  return {
    id: "01950000-0000-7000-8000-000000000202",
    ticket_number: 204,
    title: "Monitor flickers at docking station",
    category: "hardware",
    priority: "medium",
    status: "in_progress",
    source: "web",
    requester: REPORT_USER,
    assignee: IT_ASSIGNEE,
    resolved_at: null,
    closed_at: null,
    created_at: "2026-12-17T09:00:00Z",
    updated_at: "2026-12-17T10:30:00Z",
    description: "DisplayPort output drops intermittently on USB-C dock.",
    ai_suggestion: null,
    workflow_execution_id: null,
    comments: [
      {
        id: "mc-1",
        ticket_id: "01950000-0000-7000-8000-000000000202",
        author: REPORT_USER,
        body: "Public direct-report comment",
        is_internal: false,
        created_at: "2026-12-17T09:30:00Z",
      },
      {
        id: "mc-2",
        ticket_id: "01950000-0000-7000-8000-000000000202",
        author: IT_ASSIGNEE,
        body: "SECRET_IT_INTERNAL_NOTE_MUST_NOT_APPEAR",
        is_internal: true,
        created_at: "2026-12-17T09:45:00Z",
      },
    ],
    events: [
      {
        id: "me-1",
        ticket_id: "01950000-0000-7000-8000-000000000202",
        actor: REPORT_USER,
        event_type: "created",
        from_value: null,
        to_value: "open",
        created_at: "2026-12-17T09:00:00Z",
      },
      {
        id: "me-2",
        ticket_id: "01950000-0000-7000-8000-000000000202",
        actor: IT_ASSIGNEE,
        event_type: "status_changed",
        from_value: "assigned",
        to_value: "in_progress",
        created_at: "2026-12-17T10:30:00Z",
      },
      {
        id: "me-3",
        ticket_id: "01950000-0000-7000-8000-000000000202",
        actor: REPORT_USER,
        event_type: "commented",
        from_value: null,
        to_value: "public",
        created_at: "2026-12-17T10:35:00Z",
      },
      {
        id: "me-4",
        ticket_id: "01950000-0000-7000-8000-000000000202",
        actor: {
          id: "01950000-0000-7000-8000-000000000088",
          employee_code: "EMP-SEC",
          full_name: "Hidden Internal Actor",
          email: "sec@enterpriseos.local",
        },
        event_type: "commented",
        from_value: null,
        to_value: "internal",
        created_at: "2026-12-17T10:40:00Z",
      },
    ],
    ...overrides,
  };
}

function makeAuthUser(roleName: "employee" | "manager" | "admin"): AuthenticatedUser {
  return {
    id: "01950000-0000-7000-8000-000000000010",
    employee_code: "EMP-0010",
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
    departments: [],
  };
}

describe("Phase 3.3.3 Manager Ticket UI", () => {
  it("renders ManagerTicketDetailPanel as strictly read-only without comment or mutation controls", () => {
    const loadingHtml = renderToStaticMarkup(
      createElement(ManagerTicketDetailPanel, { ticket: null, loading: true }),
    );
    expect(loadingHtml).toContain("Loading ticket details...");

    const errorHtml = renderToStaticMarkup(
      createElement(ManagerTicketDetailPanel, {
        ticket: null,
        error: "Forbidden",
        onRetry: vi.fn(),
      }),
    );
    expect(errorHtml).toContain("Unable to load ticket");
    expect(errorHtml).toContain("Forbidden");

    const emptyHtml = renderToStaticMarkup(
      createElement(ManagerTicketDetailPanel, { ticket: null }),
    );
    expect(emptyHtml).toContain("Select a ticket");

    const html = renderToStaticMarkup(
      createElement(ManagerTicketDetailPanel, {
        ticket: makeManagerTicketDetail(),
        onBackToList: vi.fn(),
      }),
    );
    expect(html).toContain("TKT-204");
    expect(html).toContain("Direct Report User");
    expect(html).toContain("EMP-0002");
    expect(html).toContain("report.demo@enterpriseos.local");
    expect(html).toContain("IT Admin User");
    expect(html).toContain("Public direct-report comment");
    expect(html).toContain("Comment activity recorded");
    expect(html).not.toContain("Hidden Internal Actor");
    expect(html).not.toContain("SECRET_IT_INTERNAL_NOTE_MUST_NOT_APPEAR");
    expect(html).toContain("Back to ticket list");
    expect(html).not.toContain("<textarea");
    expect(html).not.toContain("<form");
    expect(html).not.toContain("Post Comment");
    expect(html).not.toContain("Resume &amp; Provide Info");
    expect(html).not.toContain("Confirm Resolution &amp; Close");
    expect(html).not.toContain("<select");
    expect(html).not.toContain("Assign Ticket");
  });

  it("renders ManagerTicketsPage with Live Data badge, filters, and pagination", () => {
    const html = renderToStaticMarkup(
      createElement(MemoryRouter, null, createElement(ManagerTicketsPage)),
    );
    expect(html).toContain("Team Support Tickets");
    expect(html).toContain("Live Data");
    expect(html).toContain("Direct-Report &amp; Personal Tickets");
    expect(html).toContain("All Statuses");
    expect(html).toContain("All Priorities");
    expect(html).toContain("Previous");
    expect(html).toContain("Next");
  });

  it("renders ManagerDashboard with live Team Support Tickets section and Synthetic Preview separation", () => {
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        null,
        createElement(ManagerDashboard, { searchQuery: "" }),
      ),
    );
    expect(html).toContain("Team Support Tickets");
    expect(html).toContain("Live Data");
    expect(html).toContain("View All");
    expect(html).toContain("/manager/tickets");
    expect(html).toContain("Synthetic Preview");
  });

  it("routes /manager/tickets to ManagerTicketsPage for manager, denies employee/admin, and redirects unauthenticated users", () => {
    const renderRoute = (
      roleName: "employee" | "manager" | "admin" | null,
    ) =>
      renderToStaticMarkup(
        createElement(
          AuthContext.Provider,
          {
            value: {
              user: roleName ? makeAuthUser(roleName) : null,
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
            { initialEntries: ["/manager/tickets"] },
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

    expect(renderRoute("manager")).toContain("Team Support Tickets");
    expect(renderRoute("employee")).toContain("Access Denied");
    expect(renderRoute("admin")).toContain("Access Denied");
    expect(renderRoute(null)).not.toContain("Team Support Tickets");
  });
});
