import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/apiClient";
import {
  getWorkflowStatus,
  listConversationMessages,
  listConversations,
  sendAssistantMessage,
} from "@/lib/assistantApi";
import { getNavItemsForRole } from "@/lib/navigation";
import { clearTokens, setTokens } from "@/lib/tokenManager";

describe("assistantApi contracts and navigation", () => {
  afterEach(() => {
    clearTokens();
    vi.restoreAllMocks();
  });

  it("attaches Bearer token and calls exact Assistant API endpoints", async () => {
    setTokens("access-token-123", "refresh-token-123");

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            conversation_id: "conv-1",
            workflow_execution_id: "wf-1",
            status: "completed",
            selected_agent: "knowledge_agent",
            replayed: false,
            assistant_message: {
              id: "msg-2",
              conversation_id: "conv-1",
              role: "assistant",
              content: "MFA is required for VPN.",
              citations: [],
              created_at: "2026-12-18T10:00:00Z",
            },
            citations: [],
            error_code: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ conversation_id: "conv-1", items: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "wf-1",
            conversation_id: "conv-1",
            status: "completed",
            selected_agent: "knowledge_agent",
            error_code: null,
            started_at: "2026-12-18T10:00:00Z",
            completed_at: "2026-12-18T10:00:01Z",
            tool_executions: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    const turn = await sendAssistantMessage(
      {
        message: "What is VPN policy?",
        idempotency_key: "idem-key-0001",
      },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: fetchMock },
    );
    expect(turn.workflow_execution_id).toBe("wf-1");
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      "http://localhost:8000/api/v1/assistant/messages",
    );
    const headers0 = fetchMock.mock.calls[0]?.[1]?.headers as Record<
      string,
      string
    >;
    expect(headers0.Authorization).toBe("Bearer access-token-123");

    await listConversations(
      { limit: 20, offset: 0 },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: fetchMock },
    );
    expect(fetchMock.mock.calls[1]?.[0]).toBe(
      "http://localhost:8000/api/v1/assistant/conversations?limit=20&offset=0",
    );

    await listConversationMessages(
      "conv-1",
      { limit: 50, offset: 0 },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: fetchMock },
    );
    expect(fetchMock.mock.calls[2]?.[0]).toBe(
      "http://localhost:8000/api/v1/assistant/conversations/conv-1/messages?limit=50&offset=0",
    );

    await getWorkflowStatus("wf-1", {
      baseUrl: "http://localhost:8000/api/v1",
      fetchImpl: fetchMock,
    });
    expect(fetchMock.mock.calls[3]?.[0]).toBe(
      "http://localhost:8000/api/v1/assistant/workflows/wf-1",
    );
  });

  it("maps 403, 409, 422, and 503 responses to ApiError", async () => {
    setTokens("access-token-123", "refresh-token-123");

    for (const status of [403, 409, 422, 503]) {
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: `Error ${status}` }), {
          status,
          headers: { "Content-Type": "application/json" },
        }),
      );
      await expect(
        sendAssistantMessage(
          { message: "hello", idempotency_key: "idem-err-0001" },
          { baseUrl: "http://localhost:8000/api/v1", fetchImpl: fetchMock },
        ),
      ).rejects.toMatchObject({ status });

      try {
        await sendAssistantMessage(
          { message: "hello", idempotency_key: "idem-err-0002" },
          {
            baseUrl: "http://localhost:8000/api/v1",
            fetchImpl: vi.fn<typeof fetch>().mockResolvedValueOnce(
              new Response(JSON.stringify({ detail: `Error ${status}` }), {
                status,
                headers: { "Content-Type": "application/json" },
              }),
            ),
          },
        );
      } catch (err) {
        expect(err).toBeInstanceOf(ApiError);
      }
    }
  });

  it("exposes /assistant navigation for Employee, Manager, and Administrator", () => {
    for (const role of ["employee", "manager", "administrator"] as const) {
      const items = getNavItemsForRole(role);
      expect(items.some((item) => item.path === "/assistant")).toBe(true);
    }
  });
});
