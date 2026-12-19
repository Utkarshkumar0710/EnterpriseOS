// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentPermissionsModal } from "@/components/knowledge/DocumentPermissionsModal";
import { PrincipalGrantPicker } from "@/components/knowledge/PrincipalGrantPicker";
import { ApiError } from "@/lib/apiClient";
import * as knowledgeApi from "@/lib/knowledgeApi";
import type {
  DocumentPermissionGrant,
  DocumentSummaryResponse,
} from "@/types/knowledge";

const SAMPLE_DOC: DocumentSummaryResponse = {
  id: "01950000-0000-7000-8000-000000000001",
  title: "Board Confidential",
  description: null,
  file_name: "board.pdf",
  mime_type: "application/pdf",
  size_bytes: 2048,
  sha256: "a".repeat(64),
  access_level: "restricted",
  department_id: null,
  uploaded_by: "01950000-0000-7000-8000-000000000099",
  status: "ready",
  version: 1,
  version_group_id: "01950000-0000-7000-8000-000000000002",
  previous_version_id: null,
  is_latest: true,
  page_count: 3,
  chunk_count: 5,
  embedding_model: "deterministic-blake2b-384v1",
  archived_at: null,
  created_at: "2026-12-18T10:00:00Z",
  updated_at: "2026-12-18T10:00:00Z",
};

describe("DocumentPermissionsModal & PrincipalGrantPicker interactive DOM tests", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("loads existing grants, disables Save while loading, enables Save when ready, and preserves grants on submit", async () => {
    let resolvePerms!: (value: Awaited<ReturnType<typeof knowledgeApi.getDocumentPermissions>>) => void;
    const pendingPerms = new Promise<
      Awaited<ReturnType<typeof knowledgeApi.getDocumentPermissions>>
    >((resolve) => {
      resolvePerms = resolve;
    });

    vi.spyOn(knowledgeApi, "getDocumentPermissions").mockReturnValue(pendingPerms);
    vi.spyOn(knowledgeApi, "listActiveDepartments").mockResolvedValue([]);
    vi.spyOn(knowledgeApi, "listRoles").mockResolvedValue([]);
    vi.spyOn(knowledgeApi, "listActiveUsers").mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });

    const onSubmit = vi.fn(async () => ({
      ...SAMPLE_DOC,
      permissions: [],
    }));

    render(
      <DocumentPermissionsModal
        document={SAMPLE_DOC}
        onClose={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const saveBtn = screen.getByRole("button", {
      name: "Save Permissions",
    }) as HTMLButtonElement;
    expect(saveBtn.disabled).toBe(true);
    expect(
      screen.getByText("Loading existing document permissions..."),
    ).toBeTruthy();

    resolvePerms({
      document_id: SAMPLE_DOC.id,
      access_level: "restricted",
      department_id: null,
      permissions: [
        {
          id: "perm-1",
          principal_type: "user",
          user_id: "01950000-0000-7000-8000-000000000010",
          role_id: null,
          department_id: null,
          created_at: "2026-12-18T10:00:00Z",
        },
        {
          id: "perm-2",
          principal_type: "role",
          user_id: null,
          role_id: "01950000-0000-7000-8000-000000000020",
          department_id: null,
          created_at: "2026-12-18T10:00:00Z",
        },
      ],
    });

    await waitFor(() => {
      expect(saveBtn.disabled).toBe(false);
    });
    expect(
      screen.getByText("user: 01950000-0000-7000-8000-000000000010"),
    ).toBeTruthy();
    expect(
      screen.getByText("role: 01950000-0000-7000-8000-000000000020"),
    ).toBeTruthy();

    // Add one more grant via UUID fallback and submit
    fireEvent.change(screen.getByLabelText("Principal UUID"), {
      target: { value: "01950000-0000-7000-8000-000000000030" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add Grant" }));
    fireEvent.click(saveBtn);

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });
    expect(onSubmit).toHaveBeenCalledWith(SAMPLE_DOC.id, {
      access_level: "restricted",
      department_id: null,
      permissions: [
        {
          principal_type: "user",
          principal_id: "01950000-0000-7000-8000-000000000010",
        },
        {
          principal_type: "role",
          principal_id: "01950000-0000-7000-8000-000000000020",
        },
        {
          principal_type: "user",
          principal_id: "01950000-0000-7000-8000-000000000030",
        },
      ],
    });
  });

  it("displays an error and keeps Save disabled when loading existing permissions fails", async () => {
    vi.spyOn(knowledgeApi, "getDocumentPermissions").mockRejectedValue(
      new ApiError("Permission fetch failed", 500),
    );
    vi.spyOn(knowledgeApi, "listActiveDepartments").mockResolvedValue([]);
    vi.spyOn(knowledgeApi, "listRoles").mockResolvedValue([]);
    vi.spyOn(knowledgeApi, "listActiveUsers").mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });

    render(
      <DocumentPermissionsModal
        document={SAMPLE_DOC}
        onClose={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Permission fetch failed")).toBeTruthy();
    });
    const saveBtn = screen.getByRole("button", {
      name: "Save Permissions",
    }) as HTMLButtonElement;
    expect(saveBtn.disabled).toBe(true);
  });

  it("supports debounced employee search, Load More pagination, empty/error states, and UUID fallback", async () => {
    const listUsersSpy = vi
      .spyOn(knowledgeApi, "listActiveUsers")
      .mockImplementation(async (params) => {
        if (params?.q === "empty") {
          return { items: [], total: 0, limit: 20, offset: 0 };
        }
        if (params?.q === "boom") {
          throw new ApiError("User directory unavailable", 503);
        }
        if (params?.q === "alice") {
          if ((params.offset ?? 0) === 0) {
            return {
              items: [
                {
                  id: "01950000-0000-7000-8000-000000000101",
                  employee_code: "EMP-101",
                  email: "alice@enterpriseos.local",
                  full_name: "Alice Smith",
                  is_active: true,
                },
              ],
              total: 2,
              limit: 20,
              offset: 0,
            };
          }
          return {
            items: [
              {
                id: "01950000-0000-7000-8000-000000000102",
                employee_code: "EMP-102",
                email: "alice.b@enterpriseos.local",
                full_name: "Alice Brown",
                is_active: true,
              },
            ],
            total: 2,
            limit: 20,
            offset: 1,
          };
        }
        return { items: [], total: 0, limit: 20, offset: 0 };
      });

    const onChangeGrants = vi.fn<(next: DocumentPermissionGrant[]) => void>();

    render(
      <PrincipalGrantPicker
        open
        grants={[]}
        departments={[]}
        roles={[]}
        onChangeGrants={onChangeGrants}
        onValidationError={vi.fn()}
      />,
    );

    // Wait for initial mount fetch
    await waitFor(() => {
      expect(listUsersSpy).toHaveBeenCalledTimes(1);
    });

    // Debounced search for "alice"
    fireEvent.change(screen.getByLabelText("Search employees"), {
      target: { value: "alice" },
    });
    await act(async () => {
      await new Promise((r) => setTimeout(r, 300));
    });

    await waitFor(() => {
      expect(
        screen.getByRole("option", {
          name: "Alice Smith (alice@enterpriseos.local)",
        }),
      ).toBeTruthy();
    });
    expect(listUsersSpy).toHaveBeenLastCalledWith(
      { q: "alice", limit: 20, offset: 0 },
      expect.any(Object),
    );

    // Load More Users
    fireEvent.click(screen.getByRole("button", { name: "Load More Users" }));
    await waitFor(() => {
      expect(
        screen.getByRole("option", {
          name: "Alice Brown (alice.b@enterpriseos.local)",
        }),
      ).toBeTruthy();
    });
    expect(listUsersSpy).toHaveBeenLastCalledWith({
      q: "alice",
      limit: 20,
      offset: 1,
    });

    // Empty state + UUID fallback
    fireEvent.change(screen.getByLabelText("Search employees"), {
      target: { value: "empty" },
    });
    await act(async () => {
      await new Promise((r) => setTimeout(r, 300));
    });
    await waitFor(() => {
      expect(
        screen.getByRole("option", {
          name: "No matching users found — paste UUID below",
        }),
      ).toBeTruthy();
    });

    fireEvent.change(screen.getByLabelText("Principal UUID"), {
      target: { value: "01950000-0000-7000-8000-000000000777" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add Grant" }));
    expect(onChangeGrants).toHaveBeenCalledWith([
      {
        principal_type: "user",
        principal_id: "01950000-0000-7000-8000-000000000777",
      },
    ]);

    // Error state
    fireEvent.change(screen.getByLabelText("Search employees"), {
      target: { value: "boom" },
    });
    await act(async () => {
      await new Promise((r) => setTimeout(r, 300));
    });
    await waitFor(() => {
      expect(screen.getByText("User directory unavailable")).toBeTruthy();
    });
  });
});
