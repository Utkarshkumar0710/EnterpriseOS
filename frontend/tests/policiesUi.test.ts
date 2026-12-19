import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import {
  PolicyCategoryBadge,
  PolicyStatusBadge,
} from "@/components/knowledge/KnowledgeBadges";
import { PolicyFormModal } from "@/components/knowledge/PolicyFormModal";
import { AuthContext } from "@/contexts/authContextStore";
import { AdminPoliciesPage } from "@/features/knowledge/AdminPoliciesPage";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";

describe("AdminPoliciesPage and PolicyFormModal", () => {
  it("renders policy badges and create/edit modal", () => {
    const badgesHtml = renderToStaticMarkup(
      createElement(
        "div",
        null,
        createElement(PolicyCategoryBadge, { category: "security" }),
        createElement(PolicyStatusBadge, { isActive: true }),
      ),
    );
    expect(badgesHtml).toContain("Security");
    expect(badgesHtml).toContain("Active");

    const createHtml = renderToStaticMarkup(
      createElement(PolicyFormModal, {
        open: true,
        editingPolicy: null,
        onClose: vi.fn(),
        onCreate: vi.fn(),
        onUpdate: vi.fn(),
      }),
    );
    expect(createHtml).toContain("Create Company Policy");

    const editHtml = renderToStaticMarkup(
      createElement(PolicyFormModal, {
        open: true,
        editingPolicy: {
          id: "pol-1",
          code: "SEC-001",
          title: "MFA Standard",
          category: "security",
          body: "Use hardware MFA.",
          version: 2,
          is_active: true,
          effective_from: "2026-01-01",
          document_id: null,
          owner_id: null,
          updated_by: null,
          created_at: "2026-12-18T10:00:00Z",
          updated_at: "2026-12-18T10:00:00Z",
        },
        onClose: vi.fn(),
        onCreate: vi.fn(),
        onUpdate: vi.fn(),
      }),
    );
    expect(editHtml).toContain("Edit Policy (SEC-001)");
    expect(editHtml).toContain("Current version v2");
  });

  it("renders AdminPoliciesPage on /admin/policies for administrators", () => {
    const adminUser: AuthenticatedUser = {
      id: "01950000-0000-7000-8000-000000000099",
      employee_code: "EMP-99",
      email: "admin@enterpriseos.local",
      full_name: "Demo Admin",
      job_title: "Administrator",
      roles: [{ id: "role-admin", name: "admin", is_primary: true }],
      departments: [],
      is_active: true,
      must_change_password: false,
    };

    const routeHtml = renderToStaticMarkup(
      createElement(
        AuthContext.Provider,
        {
          value: {
            status: "authenticated",
            user: adminUser,
            errorMessage: null,
            login: vi.fn(),
            logout: vi.fn(),
            logoutAll: vi.fn(),
            changePassword: vi.fn(),
            refreshUser: vi.fn(),
            clearError: vi.fn(),
          },
        },
        createElement(
          MemoryRouter,
          { initialEntries: ["/admin/policies"] },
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
    expect(routeHtml).toContain("Company Policy Management");
    expect(routeHtml).toContain("New Policy");

    const standaloneHtml = renderToStaticMarkup(
      createElement(MemoryRouter, null, createElement(AdminPoliciesPage)),
    );
    expect(standaloneHtml).toContain("Enterprise Policies");
  });
});
