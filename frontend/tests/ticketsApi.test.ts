import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/apiClient";
import {
  addTicketComment,
  assignTicket,
  createTicket,
  getTicket,
  getTicketEvents,
  listTickets,
  updateTicketPriority,
  updateTicketStatus,
} from "@/lib/ticketsApi";
import { clearTokens, setTokens } from "@/lib/tokenManager";
import type {
  PaginatedResponse,
  TicketCommentResponse,
  TicketDetailResponse,
  TicketEventResponse,
  TicketSummaryResponse,
} from "@/types/tickets";

const SAMPLE_USER = {
  id: "01950000-0000-7000-8000-000000000001",
  employee_code: "EMP-0001",
  full_name: "Demo Employee",
  email: "employee.demo@enterpriseos.local",
};

const SAMPLE_SUMMARY: TicketSummaryResponse = {
  id: "01950000-0000-7000-8000-000000000101",
  ticket_number: 42,
  title: "VPN disconnects on wake",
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
};

const SAMPLE_DETAIL: TicketDetailResponse = {
  ...SAMPLE_SUMMARY,
  description: "Corporate VPN drops after laptop resumes from sleep.",
  ai_suggestion: null,
  workflow_execution_id: null,
  comments: [],
  events: [],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ticketsApi client", () => {
  beforeEach(() => {
    clearTokens({ notify: false });
    setTokens("test-access-jwt", "test-refresh-token");
  });

  afterEach(() => {
    clearTokens({ notify: false });
    vi.restoreAllMocks();
  });

  it("createTicket sends POST /tickets with idempotency_key and no trusted identity fields", async () => {
    const fetchMock = vi.fn(async () => jsonResponse(SAMPLE_DETAIL, 201));

    const result = await createTicket(
      {
        title: "VPN disconnects on wake",
        description: "Corporate VPN drops after laptop resumes from sleep.",
        category: "network",
        priority: "high",
        idempotency_key: "idem-key-12345678",
      },
      { baseUrl: "/api/v1", fetchImpl: fetchMock },
    );

    expect(result.id).toBe(SAMPLE_DETAIL.id);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("/api/v1/tickets");
    expect(init.method).toBe("POST");
    const parsedBody = JSON.parse(String(init.body)) as Record<string, unknown>;
    expect(parsedBody).toEqual({
      title: "VPN disconnects on wake",
      description: "Corporate VPN drops after laptop resumes from sleep.",
      category: "network",
      priority: "high",
      idempotency_key: "idem-key-12345678",
    });
    expect(parsedBody).not.toHaveProperty("requester_id");
    expect(parsedBody).not.toHaveProperty("actor_id");
  });

  it("listTickets serializes pagination and filter query parameters cleanly", async () => {
    const page: PaginatedResponse<TicketSummaryResponse> = {
      items: [SAMPLE_SUMMARY],
      total: 1,
      limit: 10,
      offset: 20,
    };
    const fetchMock = vi.fn(async () => jsonResponse(page, 200));

    const res = await listTickets(
      {
        limit: 10,
        offset: 20,
        status: "in_progress",
        priority: "critical",
        category: "network",
        assignee_id: "01950000-0000-7000-8000-000000000009",
        q: "  vpn  ",
      },
      { baseUrl: "/api/v1", fetchImpl: fetchMock },
    );

    expect(res.total).toBe(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(init.method).toBe("GET");
    expect(url).toBe(
      "/api/v1/tickets?limit=10&offset=20&status=in_progress&priority=critical&category=network&assignee_id=01950000-0000-7000-8000-000000000009&q=vpn",
    );
  });

  it("getTicket, assignTicket, updateTicketPriority, updateTicketStatus, addTicketComment, and getTicketEvents hit exact endpoints", async () => {
    const ticketId = SAMPLE_DETAIL.id;
    const commentRes: TicketCommentResponse = {
      id: "01950000-0000-7000-8000-000000000201",
      ticket_id: ticketId,
      author: SAMPLE_USER,
      body: "Checking driver",
      is_internal: true,
      created_at: "2026-12-17T10:05:00Z",
    };
    const eventsRes: TicketEventResponse[] = [
      {
        id: "01950000-0000-7000-8000-000000000301",
        ticket_id: ticketId,
        actor: SAMPLE_USER,
        event_type: "created",
        from_value: null,
        to_value: "open",
        created_at: "2026-12-17T10:00:00Z",
      },
    ];

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(SAMPLE_DETAIL, 200))
      .mockResolvedValueOnce(jsonResponse(SAMPLE_DETAIL, 200))
      .mockResolvedValueOnce(jsonResponse(SAMPLE_DETAIL, 200))
      .mockResolvedValueOnce(jsonResponse(SAMPLE_DETAIL, 200))
      .mockResolvedValueOnce(jsonResponse(commentRes, 201))
      .mockResolvedValueOnce(jsonResponse(eventsRes, 200));

    const opts = { baseUrl: "/api/v1", fetchImpl: fetchMock };
    await getTicket(ticketId, opts);
    await assignTicket(
      ticketId,
      { assignee_id: "01950000-0000-7000-8000-000000000009" },
      opts,
    );
    await updateTicketPriority(ticketId, { priority: "critical" }, opts);
    await updateTicketStatus(ticketId, { status: "in_progress" }, opts);
    const createdComment = await addTicketComment(
      ticketId,
      { body: "Checking driver", is_internal: true },
      opts,
    );
    const events = await getTicketEvents(ticketId, opts);

    expect(createdComment.is_internal).toBe(true);
    expect(events).toHaveLength(1);

    const calls = fetchMock.mock.calls.map(([u, i]) => [
      u,
      (i as RequestInit).method,
    ]);
    expect(calls).toEqual([
      [`/api/v1/tickets/${ticketId}`, "GET"],
      [`/api/v1/tickets/${ticketId}/assign`, "PATCH"],
      [`/api/v1/tickets/${ticketId}/priority`, "PATCH"],
      [`/api/v1/tickets/${ticketId}/status`, "PATCH"],
      [`/api/v1/tickets/${ticketId}/comments`, "POST"],
      [`/api/v1/tickets/${ticketId}/events`, "GET"],
    ]);
  });

  it("propagates 403, 404, 409, 422 ApiError responses and network failures", async () => {
    for (const [status, code, detail] of [
      [403, "forbidden", "Active IT Administrator privileges are required."],
      [404, "not_found", "Ticket was not found."],
      [409, "conflict", "Idempotency key is already in use."],
      [422, "validation_error", "Invalid status transition."],
    ] as const) {
      const fetchMock = vi.fn(async () =>
        jsonResponse({ detail, code }, status),
      );
      await expect(
        getTicket(SAMPLE_DETAIL.id, { baseUrl: "/api/v1", fetchImpl: fetchMock }),
      ).rejects.toMatchObject({
        name: "ApiError",
        status,
        code,
        message: detail,
      });
    }

    const netMock = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    await expect(
      listTickets(undefined, { baseUrl: "/api/v1", fetchImpl: netMock }),
    ).rejects.toBeInstanceOf(TypeError);
    expect(ApiError).toBeDefined();
  });
});
