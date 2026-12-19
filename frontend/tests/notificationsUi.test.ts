import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { NotificationDropdown } from "@/components/notifications/NotificationDropdown";
import { NotificationItem } from "@/components/notifications/NotificationItem";
import { AuthContext } from "@/contexts/authContextStore";
import { NotificationsPage } from "@/features/notifications/NotificationsPage";
import { subscribeNotificationSync } from "@/hooks/useNotifications";
import { resolveNotificationTargetPath } from "@/lib/notificationNavigation";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";
import type { NotificationResponse } from "@/types/notifications";

const UNREAD_NOTIF: NotificationResponse = {
  id: "01950000-0000-7000-8000-000000000601",
  title: "Ticket #105 Assigned",
  body: "IT support has been assigned to your VPN ticket.",
  category: "ticket",
  resource_type: "ticket",
  resource_id: "01950000-0000-7000-8000-000000000105",
  is_read: false,
  read_at: null,
  created_at: "2026-12-17T10:00:00Z",
};

const READ_NOTIF: NotificationResponse = {
  ...UNREAD_NOTIF,
  id: "01950000-0000-7000-8000-000000000602",
  title: "Policy Update",
  body: "Annual security acknowledgment recorded.",
  category: "system",
  resource_type: "policy",
  resource_id: null,
  is_read: true,
  read_at: "2026-12-17T10:05:00Z",
};

function makeAuthUser(
  roleName: "employee" | "manager" | "admin",
  mustChangePassword = false,
): AuthenticatedUser {
  return {
    id: "01950000-0000-7000-8000-000000000001",
    employee_code: "EMP-0001",
    email: `${roleName}@enterpriseos.local`,
    full_name: `Demo ${roleName}`,
    job_title: roleName,
    manager_id: null,
    is_active: true,
    must_change_password: mustChangePassword,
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

describe("Phase 3.3.5 Notifications UI", () => {
  it("resolves ticket notification target paths by role and ignores unsupported resources", () => {
    expect(resolveNotificationTargetPath(UNREAD_NOTIF, "employee")).toBe(
      "/tickets",
    );
    expect(resolveNotificationTargetPath(UNREAD_NOTIF, "manager")).toBe(
      "/manager/tickets",
    );
    expect(resolveNotificationTargetPath(UNREAD_NOTIF, "administrator")).toBe(
      "/admin/tickets",
    );
    expect(resolveNotificationTargetPath(READ_NOTIF, "employee")).toBeNull();
    expect(
      resolveNotificationTargetPath(
        { resource_type: "ticket", resource_id: null },
        "employee",
      ),
    ).toBeNull();
  });

  it("renders NotificationItem with read/unread states, duplicate-action guard, and ticket link", () => {
    const unreadHtml = renderToStaticMarkup(
      createElement(NotificationItem, {
        notification: UNREAD_NOTIF,
        role: "employee",
        mutating: false,
        onMarkRead: vi.fn(),
        onNavigate: vi.fn(),
      }),
    );
    expect(unreadHtml).toContain("Ticket #105 Assigned");
    expect(unreadHtml).toContain("Mark as read");
    expect(unreadHtml).toContain("View Ticket");
    expect(unreadHtml).toContain("Unread notification");

    const mutatingHtml = renderToStaticMarkup(
      createElement(NotificationItem, {
        notification: UNREAD_NOTIF,
        role: "employee",
        mutating: true,
        onMarkRead: vi.fn(),
        onNavigate: vi.fn(),
      }),
    );
    expect(mutatingHtml).toContain("disabled");

    const readHtml = renderToStaticMarkup(
      createElement(NotificationItem, {
        notification: READ_NOTIF,
        role: "manager",
        onMarkRead: vi.fn(),
        onNavigate: vi.fn(),
      }),
    );
    expect(readHtml).toContain("Policy Update");
    expect(readHtml).toContain("Read");
    expect(readHtml).not.toContain("View Ticket");
  });

  it("renders NotificationDropdown without synthetic preview notifications", () => {
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        null,
        createElement(NotificationDropdown, {
          role: "employee",
          open: true,
          onToggle: vi.fn(),
          onClose: vi.fn(),
        }),
      ),
    );
    expect(html).toContain("Notifications (0 unread)");
    expect(html).toContain("Mark all read");
    expect(html).toContain("View All");
    expect(html).toContain("/notifications");
    expect(html).not.toContain("Synthetic");
    expect(html).not.toContain("AR-0087 awaiting manager approval");
  });

  it("renders NotificationsPage with Live Data badge, filters, and pagination", () => {
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        null,
        createElement(NotificationsPage, { role: "administrator" }),
      ),
    );
    expect(html).toContain("Notifications");
    expect(html).toContain("Live Data");
    expect(html).toContain("Mark All Read");
    expect(html).toContain("Unread Only");
    expect(html).toContain("Previous");
    expect(html).toContain("Next");
  });

  it("supports subscription registration and cleanup for unread sync", () => {
    const listener = vi.fn();
    const unsubscribe = subscribeNotificationSync(listener);
    expect(typeof unsubscribe).toBe("function");
    unsubscribe();
  });

  it("routes /notifications to NotificationsPage for all authenticated roles and blocks unauthenticated/must_change_password", () => {
    const renderRoute = (
      roleName: "employee" | "manager" | "admin" | null,
      mustChangePassword = false,
    ) =>
      renderToStaticMarkup(
        createElement(
          AuthContext.Provider,
          {
            value: {
              user: roleName
                ? makeAuthUser(roleName, mustChangePassword)
                : null,
              status: !roleName
                ? "unauthenticated"
                : mustChangePassword
                  ? "must_change_password"
                  : "authenticated",
              login: vi.fn(),
              logout: vi.fn(),
              logoutAll: vi.fn(),
              changePassword: vi.fn(),
              refreshCurrentUser: vi.fn(),
            },
          },
          createElement(
            MemoryRouter,
            { initialEntries: ["/notifications"] },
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

    expect(renderRoute("employee")).toContain("Notifications");
    expect(renderRoute("manager")).toContain("Notifications");
    expect(renderRoute("admin")).toContain("Notifications");
    expect(renderRoute("employee", true)).not.toContain("Mark All Read");
    expect(renderRoute(null)).not.toContain("Mark All Read");
  });
});
