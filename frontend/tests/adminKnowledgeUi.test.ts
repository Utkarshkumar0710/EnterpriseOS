import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { DocumentPermissionsModal } from "@/components/knowledge/DocumentPermissionsModal";
import { DocumentUploadModal } from "@/components/knowledge/DocumentUploadModal";
import {
  AccessLevelBadge,
  DocumentStatusBadge,
} from "@/components/knowledge/KnowledgeBadges";
import { AuthContext } from "@/contexts/authContextStore";
import { AdminKnowledgePage } from "@/features/knowledge/AdminKnowledgePage";
import { AppRoutes } from "@/routes/AppRoutes";
import type { AuthenticatedUser } from "@/types/auth";
import type { DocumentSummaryResponse } from "@/types/knowledge";

const SAMPLE_DOC: DocumentSummaryResponse = {
  id: "doc-1",
  title: "Board Confidential",
  description: null,
  file_name: "board.pdf",
  mime_type: "application/pdf",
  size_bytes: 2048,
  sha256: "a".repeat(64),
  access_level: "restricted",
  department_id: null,
  uploaded_by: "user-1",
  status: "ready",
  version: 1,
  version_group_id: "grp-1",
  previous_version_id: null,
  is_latest: true,
  page_count: 3,
  chunk_count: 5,
  embedding_model: "deterministic-blake2b-384v1",
  archived_at: null,
  created_at: "2026-12-18T10:00:00Z",
  updated_at: "2026-12-18T10:00:00Z",
};

describe("AdminKnowledgePage and modals", () => {
  it("renders status/access badges and restricted warning in modals", () => {
    const badgesHtml = renderToStaticMarkup(
      createElement(
        "div",
        null,
        createElement(DocumentStatusBadge, { status: "ready" }),
        createElement(DocumentStatusBadge, { status: "archived" }),
        createElement(AccessLevelBadge, { level: "restricted" }),
      ),
    );
    expect(badgesHtml).toContain("Ready");
    expect(badgesHtml).toContain("Archived");
    expect(badgesHtml).toContain("Restricted");

    const uploadHtml = renderToStaticMarkup(
      createElement(DocumentUploadModal, {
        open: true,
        onClose: vi.fn(),
        onSubmit: vi.fn(),
      }),
    );
    expect(uploadHtml).toContain("Upload Knowledge Document");
    expect(uploadHtml).toContain("Admins not exempt");

    const permHtml = renderToStaticMarkup(
      createElement(DocumentPermissionsModal, {
        document: SAMPLE_DOC,
        onClose: vi.fn(),
        onSubmit: vi.fn(),
      }),
    );
    expect(permHtml).toContain("Manage Document Permissions");
    expect(permHtml).toContain("Board Confidential");
    expect(permHtml).toContain("Loading existing document permissions...");
    expect(permHtml).toContain("Search employees by name, email, or code...");
    expect(permHtml).toContain("Optional principal UUID fallback");
    expect(permHtml).toContain("disabled");
  });

  it("renders AdminKnowledgePage on /admin/knowledge for administrators", () => {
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
          { initialEntries: ["/admin/knowledge"] },
          createElement(AppRoutes, {
            theme: "light",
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
    expect(routeHtml).toContain("Knowledge Document Management");
    expect(routeHtml).toContain("Show archived &amp; non-ready");

    const standaloneHtml = renderToStaticMarkup(
      createElement(MemoryRouter, null, createElement(AdminKnowledgePage)),
    );
    expect(standaloneHtml).toContain("Upload Document");
  });
});
