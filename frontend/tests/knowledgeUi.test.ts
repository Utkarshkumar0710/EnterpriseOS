import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { CitationCard } from "@/components/knowledge/CitationCard";
import { AuthContext } from "@/contexts/authContextStore";
import { KnowledgeBasePage } from "@/features/knowledge/KnowledgeBasePage";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";

function renderRoutes(roleName: "employee" | "manager" | "admin", path: string): string {
  const user: AuthenticatedUser = {
    id: "01950000-0000-7000-8000-000000000001",
    employee_code: "EMP-1",
    email: `${roleName}@enterpriseos.local`,
    full_name: `Demo ${roleName}`,
    job_title: roleName,
    roles: [{ id: "role-1", name: roleName, is_primary: true }],
    departments: [],
    is_active: true,
    must_change_password: false,
  };

  return renderToStaticMarkup(
    createElement(
      AuthContext.Provider,
      {
        value: {
          status: "authenticated",
          user,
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
        { initialEntries: [path] },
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
}

describe("KnowledgeBasePage and role routing", () => {
  it("renders KnowledgeBasePage and CitationCard cleanly", () => {
    const pageHtml = renderToStaticMarkup(
      createElement(MemoryRouter, null, createElement(KnowledgeBasePage)),
    );
    expect(pageHtml).toContain("Enterprise Knowledge Base");
    expect(pageHtml).toContain("AI Knowledge Search");
    expect(pageHtml).toContain("Authorized Documents");

    const citeHtml = renderToStaticMarkup(
      createElement(CitationCard, {
        index: 1,
        citation: {
          chunk_id: "chunk-1",
          document_id: "doc-1",
          document_title: "Security Handbook",
          version: 2,
          page_number: 4,
          score: 0.91,
          snippet: "Hardware MFA is required for all SSO logins.",
        },
      }),
    );
    expect(citeHtml).toContain("Security Handbook");
    expect(citeHtml).toContain("Page 4");
    expect(citeHtml).toContain("91% match");
  });

  it("allows employee, manager, and admin on /knowledge while protecting admin routes", () => {
    expect(renderRoutes("employee", "/knowledge")).toContain("Enterprise Knowledge Base");
    expect(renderRoutes("manager", "/knowledge")).toContain("Enterprise Knowledge Base");
    expect(renderRoutes("admin", "/knowledge")).toContain("Enterprise Knowledge Base");

    expect(renderRoutes("employee", "/admin/knowledge")).toContain("Access Denied");
    expect(renderRoutes("manager", "/admin/knowledge")).toContain("Access Denied");
    expect(renderRoutes("employee", "/admin/policies")).toContain("Access Denied");
    expect(renderRoutes("manager", "/admin/policies")).toContain("Access Denied");
  });
});
