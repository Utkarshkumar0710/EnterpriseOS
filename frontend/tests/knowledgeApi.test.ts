import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/apiClient";
import {
  archiveDocument,
  createPolicy,
  getDocument,
  getDocumentPermissions,
  listActiveUsers,
  listDocuments,
  listPolicies,
  queryKnowledge,
  updateDocumentPermissions,
  updatePolicy,
  uploadDocument,
} from "@/lib/knowledgeApi";
import { clearTokens, getAccessToken, setTokens } from "@/lib/tokenManager";

describe("knowledgeApi", () => {
  afterEach(() => {
    clearTokens();
    vi.restoreAllMocks();
  });

  it("sends multipart FormData without manual Content-Type or JSON.stringify on upload", async () => {
    setTokens("access-123", "refresh-123");
    let capturedHeaders: HeadersInit | undefined;
    let capturedBody: unknown;

    const mockFetch = vi.fn(async (_url: string | URL | Request, init?: RequestInit) => {
      capturedHeaders = init?.headers;
      capturedBody = init?.body;
      return new Response(
        JSON.stringify({
          id: "doc-1",
          title: "Security Handbook",
          description: null,
          file_name: "handbook.pdf",
          mime_type: "application/pdf",
          size_bytes: 120,
          sha256: "a".repeat(64),
          access_level: "restricted",
          department_id: null,
          uploaded_by: "user-1",
          status: "ready",
          version: 1,
          version_group_id: "grp-1",
          previous_version_id: null,
          is_latest: true,
          page_count: 1,
          chunk_count: 1,
          embedding_model: "deterministic-blake2b-384v1",
          archived_at: null,
          created_at: "2026-12-18T10:00:00Z",
          updated_at: "2026-12-18T10:00:00Z",
          permissions: [],
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      );
    }) as unknown as typeof fetch;

    const file = new File(["%PDF-1.4\nhello"], "handbook.pdf", {
      type: "application/pdf",
    });

    const created = await uploadDocument(
      {
        file,
        title: "Security Handbook",
        access_level: "restricted",
        permissions: [{ principal_type: "user", principal_id: "user-2" }],
      },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: mockFetch },
    );

    expect(created.id).toBe("doc-1");
    expect(capturedBody).toBeInstanceOf(FormData);
    const headersRecord = capturedHeaders as Record<string, string>;
    expect(headersRecord.Authorization).toBe("Bearer access-123");
    expect(headersRecord["Content-Type"]).toBeUndefined();
    const form = capturedBody as FormData;
    expect(form.get("title")).toBe("Security Handbook");
    expect(form.get("permissions_json")).toBe(
      JSON.stringify([{ principal_type: "user", principal_id: "user-2" }]),
    );
  });

  it("refreshes access token on 401 and retries request", async () => {
    setTokens("expired-access", "valid-refresh");
    let callCount = 0;

    const mockFetch = vi.fn(async (url: string | URL | Request) => {
      callCount += 1;
      const target = String(url);
      if (target.endsWith("/auth/refresh")) {
        return new Response(
          JSON.stringify({
            access_token: "fresh-access",
            refresh_token: "fresh-refresh",
            token_type: "bearer",
            expires_in: 900,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (callCount === 1) {
        return new Response(JSON.stringify({ detail: "Expired" }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({
          query: "mfa",
          answer: "Enable MFA.",
          citations: [],
          confidence: 0.8,
          is_fallback: false,
          latency_ms: 4.2,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as unknown as typeof fetch;

    const res = await queryKnowledge(
      { query: "mfa", top_k: 5 },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: mockFetch },
    );
    expect(res.answer).toBe("Enable MFA.");
    expect(getAccessToken()).toBe("fresh-access");
  });

  it("propagates 403/404/409/422/503 ApiErrors and sends policy/doc endpoints", async () => {
    setTokens("access-123", "refresh-123");

    for (const status of [403, 404, 409, 422, 503]) {
      const errFetch = vi.fn(async () => {
        return new Response(
          JSON.stringify({ detail: `Error ${status}`, code: `err_${status}` }),
          { status, headers: { "Content-Type": "application/json" } },
        );
      }) as unknown as typeof fetch;

      await expect(
        getDocument("doc-missing", {
          baseUrl: "http://localhost:8000/api/v1",
          fetchImpl: errFetch,
        }),
      ).rejects.toMatchObject({
        name: "ApiError",
        status,
        message: `Error ${status}`,
      });
    }

    const okFetch = vi.fn(async () => {
      return new Response(
        JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as unknown as typeof fetch;

    await listDocuments(
      { include_archived: true, limit: 10, offset: 0 },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: okFetch },
    );
    await listPolicies(
      { active_only: true, category: "security" },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: okFetch },
    );
    await updateDocumentPermissions(
      "doc-1",
      { access_level: "public", permissions: [] },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: okFetch },
    );
    await archiveDocument("doc-1", {
      baseUrl: "http://localhost:8000/api/v1",
      fetchImpl: okFetch,
    });
    await createPolicy(
      { code: "SEC-1", title: "MFA", category: "security", body: "Required" },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: okFetch },
    );
    await updatePolicy(
      "pol-1",
      { body: "Updated" },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: okFetch },
    );
    await getDocumentPermissions("doc-1", {
      baseUrl: "http://localhost:8000/api/v1",
      fetchImpl: okFetch,
    });
    const usersFetch = vi.fn(async () => {
      return new Response(
        JSON.stringify({ items: [], total: 0, limit: 20, offset: 40 }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as unknown as typeof fetch;
    const usersPage = await listActiveUsers(
      { q: "alice", limit: 20, offset: 40 },
      { baseUrl: "http://localhost:8000/api/v1", fetchImpl: usersFetch },
    );
    expect(usersPage.limit).toBe(20);
    expect(usersFetch).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/users?is_active=true&limit=20&offset=40&q=alice",
      expect.objectContaining({ method: "GET" }),
    );
    expect(okFetch).toHaveBeenCalledTimes(7);
    expect(new ApiError("x", 404).status).toBe(404);
  });
});
