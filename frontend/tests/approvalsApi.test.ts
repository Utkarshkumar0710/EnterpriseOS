import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/apiClient";
import {
  createAccessRequest,
  decideApproval,
  getAccessRequest,
  getApproval,
  listAccessRequests,
  listApprovals,
  listRequestableResources,
} from "@/lib/approvalsApi";
import { getNavItemsForRole } from "@/lib/navigation";
import { clearTokens, setTokens } from "@/lib/tokenManager";

describe("approvalsApi contracts and role navigation", () => {
  afterEach(() => {
    clearTokens();
    vi.restoreAllMocks();
  });

  it("calls all 7 access-request and approval endpoints with Bearer auth", async () => {
    setTokens("access-tok-553", "refresh-tok-553");
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "req-1", status: "pending" }), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "req-1", decision: null, grant: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "apr-1", status: "pending" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            approval_request: { id: "apr-1", status: "approved" },
            replayed: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    const opts = { baseUrl: "http://localhost:8000/api/v1", fetchImpl: fetchMock };
    await listRequestableResources(opts);
    await createAccessRequest(
      {
        resource_id: "vpn_corporate",
        requested_access_level: "read",
        justification: "Need VPN access for remote sprint.",
        idempotency_key: "idem-req-0001",
      },
      opts,
    );
    await listAccessRequests({ status: "pending", limit: 20, offset: 0 }, opts);
    await getAccessRequest("req-1", opts);
    await listApprovals({ status: "pending", limit: 20, offset: 0 }, opts);
    await getApproval("apr-1", opts);
    await decideApproval(
      "apr-1",
      {
        decision: "approved",
        reason: "Confirmed team need.",
        idempotency_key: "idem-dec-0001",
      },
      opts,
    );

    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      "http://localhost:8000/api/v1/access-requests/resources",
      "http://localhost:8000/api/v1/access-requests",
      "http://localhost:8000/api/v1/access-requests?status=pending&limit=20&offset=0",
      "http://localhost:8000/api/v1/access-requests/req-1",
      "http://localhost:8000/api/v1/approvals?status=pending&limit=20&offset=0",
      "http://localhost:8000/api/v1/approvals/apr-1",
      "http://localhost:8000/api/v1/approvals/apr-1/decision",
    ]);
    const hdr = fetchMock.mock.calls[0]?.[1]?.headers as Record<string, string>;
    expect(hdr.Authorization).toBe("Bearer access-tok-553");
  });

  it("maps 403, 404, 409, 422, and 503 responses to ApiError", async () => {
    setTokens("access-tok-553", "refresh-tok-553");
    for (const status of [403, 404, 409, 422, 503]) {
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: `Error ${status}` }), {
          status,
          headers: { "Content-Type": "application/json" },
        }),
      );
      await expect(
        listApprovals(undefined, {
          baseUrl: "http://localhost:8000/api/v1",
          fetchImpl: fetchMock,
        }),
      ).rejects.toBeInstanceOf(ApiError);
    }
  });

  it("keeps approval inbox hidden from employees and removes static manager badge", () => {
    const empNav = getNavItemsForRole("employee");
    expect(empNav.some((i) => i.path === "/access-requests")).toBe(true);
    expect(empNav.some((i) => i.path === "/manager/approvals")).toBe(false);
    expect(empNav.some((i) => i.path === "/admin/access")).toBe(false);

    const mgrNav = getNavItemsForRole("manager");
    const approvalsItem = mgrNav.find((i) => i.path === "/manager/approvals");
    expect(approvalsItem).toBeDefined();
    expect(approvalsItem?.badge).toBeUndefined();
  });
});
