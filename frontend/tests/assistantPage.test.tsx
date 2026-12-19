// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthContext } from "@/contexts/authContextStore";
import { AssistantPage } from "@/features/assistant/AssistantPage";
import { ApiError } from "@/lib/apiClient";
import * as assistantApi from "@/lib/assistantApi";
import type { AuthenticatedUser } from "@/types/auth";

const EMPLOYEE_USER: AuthenticatedUser = {
  id: "01950000-0000-7000-8000-000000000101",
  employee_code: "EMP-101",
  email: "emp@enterpriseos.local",
  full_name: "Demo Employee",
  department_id: null,
  manager_id: null,
  is_active: true,
  must_change_password: false,
  roles: ["employee"],
};

const MANAGER_USER: AuthenticatedUser = {
  ...EMPLOYEE_USER,
  id: "01950000-0000-7000-8000-000000000102",
  email: "mgr@enterpriseos.local",
  full_name: "Demo Manager",
  roles: ["manager"],
};

function renderWithAuth(user: AuthenticatedUser | null) {
  return render(
    <AuthContext.Provider
      value={{
        user,
        status: user ? "authenticated" : "unauthenticated",
        login: vi.fn(),
        logout: vi.fn(),
        logoutAll: vi.fn(),
        refreshCurrentUser: vi.fn(),
        changePassword: vi.fn(),
      }}
    >
      <AssistantPage />
    </AuthContext.Provider>,
  );
}

describe("AssistantPage interactive workflows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("loads conversations, switches selection, sends a message, and renders citations", async () => {
    const listConvsMock = vi
      .spyOn(assistantApi, "listConversations")
      .mockResolvedValue({
        items: [
          {
            id: "conv-existing",
            title: "VPN Policy Question",
            created_at: "2026-12-18T09:00:00Z",
            updated_at: "2026-12-18T09:05:00Z",
          },
        ],
        total: 1,
        limit: 30,
        offset: 0,
      });

    const listMsgsMock = vi
      .spyOn(assistantApi, "listConversationMessages")
      .mockImplementation(async (convId) => {
        if (convId === "conv-existing") {
          return {
            conversation_id: "conv-existing",
            items: [
              {
                id: "m-1",
                conversation_id: "conv-existing",
                role: "user",
                content: "Existing question",
                citations: null,
                created_at: "2026-12-18T09:00:00Z",
              },
            ],
          };
        }
        return {
          conversation_id: "conv-new",
          items: [
            {
              id: "m-2",
              conversation_id: "conv-new",
              role: "user",
              content: "What is the VPN MFA policy?",
              citations: null,
              created_at: "2026-12-18T10:00:00Z",
            },
            {
              id: "m-3",
              conversation_id: "conv-new",
              role: "assistant",
              content: "MFA is mandatory for all corporate VPN logins.",
              citations: [
                {
                  chunk_id: "c-1",
                  document_id: "d-1",
                  document_title: "VPN Security Policy",
                  version: 1,
                  page_number: 2,
                  score: 0.92,
                  snippet: "MFA is mandatory for all corporate VPN logins.",
                },
              ],
              created_at: "2026-12-18T10:00:01Z",
            },
          ],
        };
      });

    const sendMock = vi
      .spyOn(assistantApi, "sendAssistantMessage")
      .mockResolvedValue({
        conversation_id: "conv-new",
        workflow_execution_id: "wf-new",
        status: "completed",
        selected_agent: "knowledge_agent",
        replayed: false,
        assistant_message: {
          id: "m-3",
          conversation_id: "conv-new",
          role: "assistant",
          content: "MFA is mandatory for all corporate VPN logins.",
          citations: [],
          created_at: "2026-12-18T10:00:01Z",
        },
        citations: [],
        error_code: null,
      });

    renderWithAuth(EMPLOYEE_USER);

    expect(await screen.findByText("VPN Policy Question")).toBeTruthy();
    expect(listConvsMock).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByText("VPN Policy Question"));
    expect(await screen.findByText("Existing question")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "+ New Conversation" }));

    const input = screen.getByLabelText("Assistant message");
    fireEvent.change(input, {
      target: { value: "What is the VPN MFA policy?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(sendMock).toHaveBeenCalledTimes(1);
    });
    expect(listMsgsMock).toHaveBeenCalledWith("conv-new", {
      limit: 100,
      offset: 0,
    });
    expect(await screen.findByText("Knowledge Agent")).toBeTruthy();
    expect(screen.getByText("Workflow: Completed")).toBeTruthy();
    expect(screen.getByText("VPN Security Policy")).toBeTruthy();
  });

  it("prevents duplicate in-flight submissions and reuses idempotency key on 503 retry", async () => {
    vi.spyOn(assistantApi, "listConversations").mockResolvedValue({
      items: [],
      total: 0,
      limit: 30,
      offset: 0,
    });
    vi.spyOn(assistantApi, "listConversationMessages").mockResolvedValue({
      conversation_id: "conv-retry",
      items: [
        {
          id: "m-1",
          conversation_id: "conv-retry",
          role: "assistant",
          content: "Recovered after retry.",
          citations: null,
          created_at: "2026-12-18T10:00:01Z",
        },
      ],
    });

    let resolveFirst!: (val: never) => void;
    const sendMock = vi
      .spyOn(assistantApi, "sendAssistantMessage")
      .mockImplementationOnce(
        () =>
          new Promise((_res, rej) => {
            resolveFirst = () =>
              rej(new ApiError("Temporarily unavailable", 503));
          }),
      )
      .mockResolvedValueOnce({
        conversation_id: "conv-retry",
        workflow_execution_id: "wf-retry",
        status: "completed",
        selected_agent: "it_support_agent",
        replayed: false,
        assistant_message: {
          id: "m-1",
          conversation_id: "conv-retry",
          role: "assistant",
          content: "Recovered after retry.",
          citations: null,
          created_at: "2026-12-18T10:00:01Z",
        },
        citations: [],
        error_code: null,
      });

    renderWithAuth(EMPLOYEE_USER);

    const input = screen.getByLabelText("Assistant message");
    fireEvent.change(input, { target: { value: "List my tickets" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    // Duplicate click while in flight must be ignored
    const sendingBtn = screen.getByRole("button", { name: "Sending..." });
    expect((sendingBtn as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(sendingBtn);
    expect(sendMock).toHaveBeenCalledTimes(1);

    resolveFirst(undefined as never);

    expect(
      await screen.findByText("Temporarily unavailable"),
    ).toBeTruthy();

    // Retry reuses the exact same idempotency_key
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(sendMock).toHaveBeenCalledTimes(2);
    });
    expect(sendMock.mock.calls[0]?.[0].idempotency_key).toBe(
      sendMock.mock.calls[1]?.[0].idempotency_key,
    );
  });

  it("handles 409 conflict without auto-retrying or generating a new key", async () => {
    const listConvsMock = vi
      .spyOn(assistantApi, "listConversations")
      .mockResolvedValue({
        items: [],
        total: 0,
        limit: 30,
        offset: 0,
      });
    vi.spyOn(assistantApi, "sendAssistantMessage").mockRejectedValueOnce(
      new ApiError("Duplicate workflow", 409),
    );

    renderWithAuth(EMPLOYEE_USER);

    fireEvent.change(screen.getByLabelText("Assistant message"), {
      target: { value: "Need GitHub access" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(
      await screen.findByText(/still in progress or failed/i),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(listConvsMock).toHaveBeenCalledTimes(2);
  });

  it("clears assistant state on logout or user switch and toggles mobile drawer", async () => {
    vi.spyOn(assistantApi, "listConversations")
      .mockResolvedValueOnce({
        items: [
          {
            id: "conv-emp",
            title: "Employee Private Chat",
            created_at: "2026-12-18T09:00:00Z",
            updated_at: "2026-12-18T09:00:00Z",
          },
        ],
        total: 1,
        limit: 30,
        offset: 0,
      })
      .mockResolvedValueOnce({
        items: [],
        total: 0,
        limit: 30,
        offset: 0,
      });

    const { rerender } = renderWithAuth(EMPLOYEE_USER);
    expect(await screen.findByText("Employee Private Chat")).toBeTruthy();

    // Mobile drawer toggle
    const drawerBtn = screen.getByRole("button", {
      name: "Toggle conversations drawer",
    });
    fireEvent.click(drawerBtn);
    expect(drawerBtn.getAttribute("aria-expanded")).toBe("true");

    // Switching user clears previous user's conversations immediately
    rerender(
      <AuthContext.Provider
        value={{
          user: MANAGER_USER,
          status: "authenticated",
          login: vi.fn(),
          logout: vi.fn(),
          logoutAll: vi.fn(),
          refreshCurrentUser: vi.fn(),
          changePassword: vi.fn(),
        }}
      >
        <AssistantPage />
      </AuthContext.Provider>,
    );

    await waitFor(() => {
      expect(screen.queryByText("Employee Private Chat")).toBeNull();
    });
  });
});
