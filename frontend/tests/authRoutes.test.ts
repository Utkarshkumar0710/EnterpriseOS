import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, StaticRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Header } from "@/components/Header";
import {
  AuthContext,
  type AuthContextValue,
} from "@/contexts/authContextStore";
import { AccessDeniedPage } from "@/features/auth/AccessDeniedPage";
import { ChangePasswordPage } from "@/features/auth/ChangePasswordPage";
import { LoginPage } from "@/features/auth/LoginPage";
import { logout } from "@/lib/authApi";
import {
  isPathAuthorizedForRole,
  resolveUserDashboardRole,
  sanitizeRedirectPath,
} from "@/lib/authRole";
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  setTokens,
} from "@/lib/tokenManager";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";

function makeUser(
  roleNames: string[],
  options?: { primaryRole?: string; mustChangePassword?: boolean },
): AuthenticatedUser {
  const primary = options?.primaryRole ?? roleNames[0] ?? "employee";
  return {
    id: "01950000-0000-7000-8000-000000000001",
    employee_code: "EMP-0042",
    email: "dana.scott@enterpriseos.local",
    full_name: "Dana Scott",
    job_title: "Operations Lead",
    manager_id: null,
    is_active: true,
    must_change_password: options?.mustChangePassword ?? false,
    deactivated_at: null,
    deactivated_by: null,
    created_at: "2026-12-13T00:00:00Z",
    updated_at: "2026-12-13T00:00:00Z",
    roles: roleNames.map((name, idx) => ({
      id: `01950000-0000-7000-8000-00000000001${idx}`,
      name,
      description: name,
      is_primary: name === primary,
    })),
    departments: [],
  };
}

function makeAuthCtx(user: AuthenticatedUser | null): AuthContextValue {
  return {
    user,
    status:
      user === null
        ? "unauthenticated"
        : user.must_change_password
          ? "must_change_password"
          : "authenticated",
    login: vi.fn(),
    logout: vi.fn(),
    logoutAll: vi.fn(),
    changePassword: vi.fn(),
    refreshCurrentUser: vi.fn(),
  };
}

function renderRoutes(
  location: string,
  user: AuthenticatedUser | null,
): string {
  return renderToStaticMarkup(
    createElement(
      StaticRouter,
      { location },
      createElement(
        AuthContext.Provider,
        { value: makeAuthCtx(user) },
        createElement(AppRoutes, {
          theme: "dark",
          onToggleTheme: () => {},
          healthStatus: "connected",
          lastCheckedAt: null,
          onRefreshHealth: () => {},
          searchQuery: "",
          onSearchChange: () => {},
        }),
      ),
    ),
  );
}

describe("Phase 2.3.3.5 Login, ChangePassword, ProtectedRoute, and Role Mapping", () => {
  afterEach(() => {
    clearTokens({ notify: false });
  });

  it("maps backend roles deterministically and prevents open redirects", () => {
    expect(resolveUserDashboardRole(makeUser(["employee"]))).toBe("employee");
    expect(resolveUserDashboardRole(makeUser(["manager"]))).toBe("manager");
    expect(resolveUserDashboardRole(makeUser(["admin"]))).toBe("administrator");
    expect(
      resolveUserDashboardRole(
        makeUser(["employee", "admin"], { primaryRole: "employee" }),
      ),
    ).toBe("employee");

    expect(isPathAuthorizedForRole("/admin/employees", "administrator")).toBe(true);
    expect(isPathAuthorizedForRole("/admin/employees", "employee")).toBe(false);
    expect(isPathAuthorizedForRole("/manager/approvals", "employee")).toBe(false);
    expect(isPathAuthorizedForRole("/employee/tickets", "employee")).toBe(true);

    expect(sanitizeRedirectPath("/admin/audit")).toBe("/admin/audit");
    expect(sanitizeRedirectPath("https://evil.example.com")).toBe("/");
    expect(sanitizeRedirectPath("//evil.example.com")).toBe("/");
    expect(sanitizeRedirectPath("/login")).toBe("/");
  });

  it("renders LoginPage and ChangePasswordPage with accessible fields and no public registration", () => {
    const loginHtml = renderToStaticMarkup(
      createElement(
        StaticRouter,
        { location: "/login" },
        createElement(
          AuthContext.Provider,
          { value: makeAuthCtx(null) },
          createElement(LoginPage, { theme: "light", onToggleTheme: () => {} }),
        ),
      ),
    );
    expect(loginHtml).toContain("Sign in to EnterpriseOS");
    expect(loginHtml).toContain('for="login-email"');
    expect(loginHtml).toContain('for="login-password"');
    expect(loginHtml).toContain("Show password");
    expect(loginHtml).not.toContain("Register");

    const forcedUser = makeUser(["employee"], { mustChangePassword: true });
    const cpHtml = renderToStaticMarkup(
      createElement(
        StaticRouter,
        { location: "/change-password" },
        createElement(
          AuthContext.Provider,
          { value: makeAuthCtx(forcedUser) },
          createElement(ChangePasswordPage, {
            theme: "dark",
            onToggleTheme: () => {},
          }),
        ),
      ),
    );
    expect(cpHtml).toContain("Password Update Required");
    expect(cpHtml).toContain('for="current-password"');
    expect(cpHtml).toContain('for="new-password"');
    expect(cpHtml).toContain('for="confirm-password"');
    expect(cpHtml).toContain("min 12 characters");
  });

  it("blocks unauthenticated and must_change_password users from dashboards", () => {
    const unauthRoot = renderRoutes("/", null);
    expect(unauthRoot).not.toContain("Executive Operations Overview");

    const forcedUser = makeUser(["admin"], { mustChangePassword: true });
    const forcedRoot = renderRoutes("/", forcedUser);
    expect(forcedRoot).not.toContain("Executive Operations Overview");
  });

  it("renders role-specific dashboards and 403 Access Denied for unauthorized role paths", () => {
    const adminHtml = renderRoutes("/", makeUser(["admin"]));
    expect(adminHtml).toContain("System Overview");
    expect(adminHtml).toContain("Dana Scott");

    const managerHtml = renderRoutes("/", makeUser(["manager"]));
    expect(managerHtml).toContain("Pending Approvals");

    const employeeHtml = renderRoutes("/", makeUser(["employee"]));
    expect(employeeHtml).toContain("My Tickets");

    const deniedHtml = renderRoutes("/admin/employees", makeUser(["employee"]));
    expect(deniedHtml).toContain("HTTP 403");
    expect(deniedHtml).toContain("Insufficient Permissions");

    const standaloneDenied = renderToStaticMarkup(
      createElement(
        StaticRouter,
        { location: "/admin/employees" },
        createElement(AccessDeniedPage, { requiredRoleLabel: "Administrator" }),
      ),
    );
    expect(standaloneDenied).toContain("Administrator");
  });

  it("renders Header with real authenticated user and no demo role switcher", () => {
    const user = makeUser(["manager"]);
    const headerHtml = renderToStaticMarkup(
      createElement(Header, {
        role: "manager",
        user,
        onLogout: async () => {},
        onNavigateChangePassword: () => {},
        theme: "dark",
        onToggleTheme: () => {},
        healthStatus: "connected",
        onRefreshHealth: () => {},
        searchQuery: "",
        onSearchChange: () => {},
        onOpenMobileMenu: () => {},
      }),
    );
    expect(headerHtml).toContain("Dana Scott");
    expect(headerHtml).toContain("Manager");
    expect(headerHtml).not.toContain("Select role preview");
    expect(headerHtml).not.toContain("No Auth · Demo");
  });

  it("calls POST /api/v1/auth/logout and clears in-memory tokens on sign out", async () => {
    setTokens("live-access", "live-refresh");
    let calledLogout = false;

    const mockFetch: typeof fetch = async (input, init) => {
      if (String(input) === "/api/v1/auth/logout" && init?.method === "POST") {
        calledLogout = true;
        return new Response(
          JSON.stringify({ message: "Logged out successfully." }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("Unexpected", { status: 500 });
    };

    await logout({ fetchImpl: mockFetch });
    expect(calledLogout).toBe(true);
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
  });

  it("does not render LoginPage on /login when already authenticated with state.from", () => {
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        {
          initialEntries: [
            { pathname: "/login", state: { from: "/admin/employees" } },
          ],
        },
        createElement(
          AuthContext.Provider,
          { value: makeAuthCtx(makeUser(["employee"])) },
          createElement(AppRoutes, {
            theme: "dark",
            onToggleTheme: () => {},
            healthStatus: "connected",
            lastCheckedAt: null,
            onRefreshHealth: () => {},
            searchQuery: "",
            onSearchChange: () => {},
          }),
        ),
      ),
    );
    expect(html).not.toContain("Sign in to EnterpriseOS");
  });
});
