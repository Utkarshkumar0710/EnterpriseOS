import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest } from "@/lib/apiClient";
import { getCurrentUser, login, refresh } from "@/lib/authApi";
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  setTokens,
  subscribeSessionCleared,
} from "@/lib/tokenManager";
import type { AuthenticatedUser, AuthTokenResponse } from "@/types/auth";

const SAMPLE_USER: AuthenticatedUser = {
  id: "01950000-0000-7000-8000-000000000001",
  employee_code: "EMP-0001",
  email: "alice@enterpriseos.local",
  full_name: "Alice Mercer",
  job_title: "Security Analyst",
  manager_id: null,
  is_active: true,
  must_change_password: false,
  deactivated_at: null,
  deactivated_by: null,
  created_at: "2026-12-13T00:00:00Z",
  updated_at: "2026-12-13T00:00:00Z",
  roles: [
    {
      id: "01950000-0000-7000-8000-000000000010",
      name: "employee",
      description: "Employee",
      is_primary: true,
    },
  ],
  departments: [],
};

function makeAuthResponse(
  accessToken: string,
  refreshToken: string,
): AuthTokenResponse {
  return {
    access_token: accessToken,
    refresh_token: refreshToken,
    token_type: "bearer",
    expires_in: 900,
    user: SAMPLE_USER,
  };
}

describe("In-memory tokenManager and auth API client", () => {
  beforeEach(() => {
    clearTokens({ notify: false });
  });

  afterEach(() => {
    clearTokens({ notify: false });
    vi.unstubAllGlobals();
  });

  it("sets and clears tokens in memory without touching localStorage or sessionStorage", () => {
    const localSetItem = vi.fn();
    const sessionSetItem = vi.fn();
    vi.stubGlobal("localStorage", { setItem: localSetItem });
    vi.stubGlobal("sessionStorage", { setItem: sessionSetItem });

    setTokens("access-1", "refresh-1");
    expect(getAccessToken()).toBe("access-1");
    expect(getRefreshToken()).toBe("refresh-1");

    const listener = vi.fn();
    const unsub = subscribeSessionCleared(listener);
    clearTokens();
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
    expect(listener).toHaveBeenCalledTimes(1);
    unsub();

    expect(localSetItem).not.toHaveBeenCalled();
    expect(sessionSetItem).not.toHaveBeenCalled();
  });

  it("sends login without old Authorization header and stores returned tokens in memory", async () => {
    setTokens("stale-access-token", "stale-refresh-token");

    const mockFetch: typeof fetch = async (input, init) => {
      expect(String(input)).toBe("/api/v1/auth/login");
      expect(init?.method).toBe("POST");
      const headers = init?.headers as Record<string, string>;
      expect(headers.Authorization).toBeUndefined();
      return new Response(
        JSON.stringify(makeAuthResponse("new-access", "new-refresh")),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    };

    const res = await login("alice@enterpriseos.local", "Strong-Password-2026!", {
      fetchImpl: mockFetch,
    });
    expect(res.access_token).toBe("new-access");
    expect(getAccessToken()).toBe("new-access");
    expect(getRefreshToken()).toBe("new-refresh");
  });

  it("attaches Bearer token to authenticated requests and does not recursively refresh /auth/refresh", async () => {
    setTokens("access-xyz", "refresh-xyz");

    const authHeaderSeen: Array<string | undefined> = [];
    let refreshCalls = 0;

    const mockFetch: typeof fetch = async (input, init) => {
      const url = String(input);
      const headers = init?.headers as Record<string, string>;
      authHeaderSeen.push(headers.Authorization);

      if (url === "/api/v1/auth/me") {
        return new Response(JSON.stringify(SAMPLE_USER), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === "/api/v1/auth/refresh") {
        refreshCalls += 1;
        return new Response(JSON.stringify({ detail: "Invalid refresh token." }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response("Not found", { status: 404 });
    };

    const me = await getCurrentUser({ fetchImpl: mockFetch });
    expect(me.email).toBe(SAMPLE_USER.email);
    expect(authHeaderSeen[0]).toBe("Bearer access-xyz");

    await expect(refresh({ fetchImpl: mockFetch })).rejects.toThrow(ApiError);
    expect(refreshCalls).toBe(1);
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
  });

  it("handles a single 401 by refreshing once and retrying the original request once", async () => {
    setTokens("expired-access", "valid-refresh");
    let meCalls = 0;
    let refreshCalls = 0;

    const mockFetch: typeof fetch = async (input, init) => {
      const url = String(input);
      const headers = init?.headers as Record<string, string>;

      if (url === "/api/v1/auth/me") {
        meCalls += 1;
        if (meCalls === 1) {
          expect(headers.Authorization).toBe("Bearer expired-access");
          return new Response(JSON.stringify({ detail: "Token expired" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          });
        }
        expect(headers.Authorization).toBe("Bearer rotated-access");
        return new Response(JSON.stringify(SAMPLE_USER), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (url === "/api/v1/auth/refresh") {
        refreshCalls += 1;
        return new Response(
          JSON.stringify(makeAuthResponse("rotated-access", "rotated-refresh")),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("Unexpected", { status: 500 });
    };

    const user = await getCurrentUser({ fetchImpl: mockFetch });
    expect(user.id).toBe(SAMPLE_USER.id);
    expect(meCalls).toBe(2);
    expect(refreshCalls).toBe(1);
    expect(getAccessToken()).toBe("rotated-access");
    expect(getRefreshToken()).toBe("rotated-refresh");
  });

  it("shares a single refresh request across concurrent 401 responses", async () => {
    setTokens("expired-access", "refresh-1");
    let refreshCalls = 0;

    const mockFetch: typeof fetch = async (input, init) => {
      const url = String(input);
      const headers = init?.headers as Record<string, string>;

      if (url === "/api/v1/auth/refresh") {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 15));
        return new Response(
          JSON.stringify(makeAuthResponse("fresh-access", "fresh-refresh")),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      if (headers.Authorization === "Bearer expired-access") {
        return new Response(JSON.stringify({ detail: "Expired" }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        });
      }

      expect(headers.Authorization).toBe("Bearer fresh-access");
      return new Response(JSON.stringify({ ok: url }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    };

    const [r1, r2, r3] = await Promise.all([
      apiRequest<{ ok: string }>("/users", { fetchImpl: mockFetch }),
      apiRequest<{ ok: string }>("/roles", { fetchImpl: mockFetch }),
      apiRequest<{ ok: string }>("/departments", { fetchImpl: mockFetch }),
    ]);

    expect(r1.ok).toBe("/api/v1/users");
    expect(r2.ok).toBe("/api/v1/roles");
    expect(r3.ok).toBe("/api/v1/departments");
    expect(refreshCalls).toBe(1);
  });

  it("prevents infinite retry loops when retried request still returns 401", async () => {
    setTokens("access-1", "refresh-1");
    let protectedCalls = 0;
    let refreshCalls = 0;

    const mockFetch: typeof fetch = async (input) => {
      if (String(input) === "/api/v1/auth/refresh") {
        refreshCalls += 1;
        return new Response(
          JSON.stringify(makeAuthResponse("access-2", "refresh-2")),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      protectedCalls += 1;
      return new Response(JSON.stringify({ detail: "Still unauthorized" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    };

    await expect(
      apiRequest("/users", { fetchImpl: mockFetch }),
    ).rejects.toMatchObject({ status: 401 });
    expect(protectedCalls).toBe(2);
    expect(refreshCalls).toBe(1);
  });

  it("clears tokens and notifies listeners when refresh fails with 401", async () => {
    setTokens("expired-access", "revoked-refresh");
    const clearedListener = vi.fn();
    const unsub = subscribeSessionCleared(clearedListener);

    const mockFetch: typeof fetch = async (input) => {
      if (String(input) === "/api/v1/auth/refresh") {
        return new Response(JSON.stringify({ detail: "Token reuse detected" }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ detail: "Expired" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    };

    await expect(
      getCurrentUser({ fetchImpl: mockFetch }),
    ).rejects.toMatchObject({ status: 401 });
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
    expect(clearedListener).toHaveBeenCalledTimes(1);
    unsub();
  });

  it("preserves tokens and surfaces ApiError on HTTP 429 and HTTP 503", async () => {
    setTokens("valid-access", "valid-refresh");

    const mock429: typeof fetch = async () =>
      new Response(JSON.stringify({ detail: "Too many requests", code: "rate_limited" }), {
        status: 429,
        headers: {
          "Content-Type": "application/json",
          "Retry-After": "42",
        },
      });

    await expect(
      apiRequest("/users", { fetchImpl: mock429 }),
    ).rejects.toMatchObject({
      status: 429,
      code: "rate_limited",
      retryAfterSeconds: 42,
    });
    expect(getAccessToken()).toBe("valid-access");
    expect(getRefreshToken()).toBe("valid-refresh");

    const mock503: typeof fetch = async () =>
      new Response(
        JSON.stringify({ detail: "Service unavailable", code: "service_unavailable" }),
        {
          status: 503,
          headers: { "Content-Type": "application/json" },
        },
      );

    await expect(
      apiRequest("/users", { fetchImpl: mock503 }),
    ).rejects.toMatchObject({
      status: 503,
      code: "service_unavailable",
    });
    expect(getAccessToken()).toBe("valid-access");
    expect(getRefreshToken()).toBe("valid-refresh");
  });
});
