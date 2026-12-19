import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { CreateTicketModal } from "@/components/tickets/CreateTicketModal";
import {
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import { TicketDetailPanel } from "@/components/tickets/TicketDetailPanel";
import { AuthContext } from "@/contexts/authContextStore";
import { MyTicketsPage } from "@/features/tickets/MyTicketsPage";
import {
  generateIdempotencyKey,
  validateTicketDraft,
} from "@/lib/ticketFormatters";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";
import type {
  TicketDetailResponse,
  TicketPriority,
  TicketStatus,
} from "@/types/tickets";

const SAMPLE_USER = {
  id: "01950000-0000-7000-8000-000000000001",
  employee_code: "EMP-0001",
  full_name: "Demo Employee",
  email: "employee.demo@enterpriseos.local",
};

function makeTicketDetail(
  overrides: Partial<TicketDetailResponse> = {},
): TicketDetailResponse {
  return {
    id: "01950000-0000-7000-8000-000000000101",
    ticket_number: 105,
    title: "VPN disconnects on resume",
    category: "network",
    priority: "high",
    status: "open",
    source: "web",
    requester: SAMPLE_USER,
    assignee: null,
    resolved_at: null,
    closed_at: null,
    created_at: "2026-12-17T10:00:00Z",
    updated_at: "2026-12-17T10:00:00Z",
    description: "Corporate VPN drops every time laptop resumes from sleep.",
    ai_suggestion: null,
    workflow_execution_id: null,
    comments: [
      {
        id: "c-1",
        ticket_id: "01950000-0000-7000-8000-000000000101",
        author: SAMPLE_USER,
        body: "Public employee update",
        is_internal: false,
        created_at: "2026-12-17T10:05:00Z",
      },
      {
        id: "c-2",
        ticket_id: "01950000-0000-7000-8000-000000000101",
        author: SAMPLE_USER,
        body: "SECRET_INTERNAL_NOTE_SHOULD_NEVER_SHOW",
        is_internal: true,
        created_at: "2026-12-17T10:06:00Z",
      },
    ],
    events: [
      {
        id: "e-1",
        ticket_id: "01950000-0000-7000-8000-000000000101",
        actor: SAMPLE_USER,
        event_type: "created",
        from_value: null,
        to_value: "open",
        created_at: "2026-12-17T10:00:00Z",
      },
      {
        id: "e-2",
        ticket_id: "01950000-0000-7000-8000-000000000101",
        actor: SAMPLE_USER,
        event_type: "commented",
        from_value: null,
        to_value: "public",
        created_at: "2026-12-17T10:05:00Z",
      },
      {
        id: "e-3",
        ticket_id: "01950000-0000-7000-8000-000000000101",
        actor: {
          id: "01950000-0000-7000-8000-000000000099",
          employee_code: "EMP-IT",
          full_name: "Secret IT Admin",
          email: "it@enterpriseos.local",
        },
        event_type: "commented",
        from_value: null,
        to_value: "internal",
        created_at: "2026-12-17T10:06:00Z",
      },
    ],
    ...overrides,
  };
}

function makeAuthUser(roleName: "employee" | "manager" | "admin"): AuthenticatedUser {
  return {
    id: "01950000-0000-7000-8000-000000000001",
    employee_code: "EMP-0001",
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
        id: "01950000-0000-7000-8000-000000000010",
        name: roleName,
        description: roleName,
        is_primary: true,
      },
    ],
    departments: [],
  };
}

describe("Phase 3.3.2 Employee Ticket UI", () => {
  it("renders all six status badges and all four priority badges", () => {
    const statuses: TicketStatus[] = [
      "open",
      "assigned",
      "in_progress",
      "waiting_for_employee",
      "resolved",
      "closed",
    ];
    for (const status of statuses) {
      const html = renderToStaticMarkup(
        createElement(TicketStatusBadge, { status }),
      );
      expect(html.length).toBeGreaterThan(0);
    }

    const priorities: TicketPriority[] = ["low", "medium", "high", "critical"];
    for (const priority of priorities) {
      const html = renderToStaticMarkup(
        createElement(TicketPriorityBadge, { priority }),
      );
      expect(html.length).toBeGreaterThan(0);
    }
  });

  it("validates create ticket drafts, idempotency keys, and disables duplicate submit", () => {
    expect(
      validateTicketDraft({ title: "Hi", description: "Valid description 1234" }),
    ).toContain("5 and 200");
    expect(
      validateTicketDraft({ title: "Valid Title", description: "Short" }),
    ).toContain("10 and 10,000");
    expect(
      validateTicketDraft({
        title: "Valid Title",
        description: "Valid description with enough length",
      }),
    ).toBeNull();

    const k1 = generateIdempotencyKey();
    const k2 = generateIdempotencyKey();
    expect(k1).not.toBe(k2);
    expect(k1.startsWith("tkt-")).toBe(true);

    const closedHtml = renderToStaticMarkup(
      createElement(CreateTicketModal, {
        open: false,
        onClose: vi.fn(),
        onSubmit: vi.fn(),
      }),
    );
    expect(closedHtml).toBe("");

    const submittingHtml = renderToStaticMarkup(
      createElement(CreateTicketModal, {
        open: true,
        submitting: true,
        onClose: vi.fn(),
        onSubmit: vi.fn(),
      }),
    );
    expect(submittingHtml).toContain("Submitting...");
    expect(submittingHtml).toContain("disabled");
    expect(submittingHtml).not.toContain("is_internal");
    expect(submittingHtml).not.toContain("requester_id");
  });

  it("renders TicketDetailPanel with employee actions, public comments only, and no internal controls", () => {
    const noopComment = vi.fn();
    const noopStatus = vi.fn();

    const loadingHtml = renderToStaticMarkup(
      createElement(TicketDetailPanel, {
        ticket: null,
        loading: true,
        onAddComment: noopComment,
        onUpdateStatus: noopStatus,
      }),
    );
    expect(loadingHtml).toContain("Loading ticket details...");

    const errorHtml = renderToStaticMarkup(
      createElement(TicketDetailPanel, {
        ticket: null,
        error: "Forbidden",
        onAddComment: noopComment,
        onUpdateStatus: noopStatus,
        onRetry: vi.fn(),
      }),
    );
    expect(errorHtml).toContain("Unable to load ticket");
    expect(errorHtml).toContain("Forbidden");

    const waitingHtml = renderToStaticMarkup(
      createElement(TicketDetailPanel, {
        ticket: makeTicketDetail({ status: "waiting_for_employee" }),
        onAddComment: noopComment,
        onUpdateStatus: noopStatus,
      }),
    );
    expect(waitingHtml).toContain("TKT-105");
    expect(waitingHtml).toContain("Public employee update");
    expect(waitingHtml).toContain("Public comment added");
    expect(waitingHtml).not.toContain("Secret IT Admin");
    expect(waitingHtml).not.toContain("SECRET_INTERNAL_NOTE_SHOULD_NEVER_SHOW");
    expect(waitingHtml).toContain("Resume &amp; Provide Info");
    expect(waitingHtml).not.toContain("Confirm Resolution &amp; Close");

    const resolvedHtml = renderToStaticMarkup(
      createElement(TicketDetailPanel, {
        ticket: makeTicketDetail({ status: "resolved" }),
        onAddComment: noopComment,
        onUpdateStatus: noopStatus,
      }),
    );
    expect(resolvedHtml).toContain("Confirm Resolution &amp; Close");
    expect(resolvedHtml).not.toContain("Resume &amp; Provide Info");

    const closedHtml = renderToStaticMarkup(
      createElement(TicketDetailPanel, {
        ticket: makeTicketDetail({ status: "closed" }),
        onAddComment: noopComment,
        onUpdateStatus: noopStatus,
      }),
    );
    expect(closedHtml).toContain("no longer accepts comments");
  });

  it("renders MyTicketsPage with Live Data badge and controls", () => {
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        null,
        createElement(MyTicketsPage),
      ),
    );
    expect(html).toContain("My Support Tickets");
    expect(html).toContain("Live Data");
    expect(html).toContain("New Support Ticket");
    expect(html).toContain("All Statuses");
    expect(html).toContain("All Priorities");
  });

  it("routes /tickets to MyTicketsPage for employee and AccessDeniedPage for manager/admin", () => {
    const renderRoute = (roleName: "employee" | "manager" | "admin") =>
      renderToStaticMarkup(
        createElement(
          AuthContext.Provider,
          {
            value: {
              user: makeAuthUser(roleName),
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
            { initialEntries: ["/tickets"] },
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

    expect(renderRoute("employee")).toContain("My Support Tickets");
    expect(renderRoute("manager")).toContain("Access Denied");
    expect(renderRoute("admin")).toContain("Access Denied");
  });
});
