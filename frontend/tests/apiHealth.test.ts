// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BackendHealthBadge } from "@/components/StatusBadge";
import { useBackendHealth } from "@/hooks/useBackendHealth";
import * as apiClient from "@/lib/apiClient";
import { ApiError, fetchBackendHealth } from "@/lib/apiClient";

function HealthProbeHarness({ pollMs = 30000 }: { pollMs?: number }) {
  const { status, errorMessage, refresh } = useBackendHealth(pollMs);
  return createElement(
    "div",
    null,
    createElement(BackendHealthBadge, { status, onRefresh: refresh }),
    errorMessage
      ? createElement("span", { "data-testid": "health-err" }, errorMessage)
      : null,
  );
}

describe("Backend readiness API client, hook, and badge", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("returns readiness payload when GET /api/v1/health/ready succeeds", async () => {
    const mockFetch: typeof fetch = async (input) => {
      expect(String(input)).toBe("/api/v1/health/ready");
      return new Response(
        JSON.stringify({
          status: "ready",
          checks: { database: "ok", redis: "ok", opa: "ok" },
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    };

    const result = await fetchBackendHealth({
      baseUrl: "/api/v1",
      fetchImpl: mockFetch,
    });
    expect(result).toEqual({
      status: "ready",
      checks: { database: "ok", redis: "ok", opa: "ok" },
    });
  });

  it("throws ApiError when backend readiness returns 503", async () => {
    const mockFetch: typeof fetch = async () =>
      new Response(JSON.stringify({ status: "not_ready" }), { status: 503 });

    await expect(
      fetchBackendHealth({ baseUrl: "/api/v1", fetchImpl: mockFetch }),
    ).rejects.toThrow(ApiError);
  });

  it("propagates network error when backend is unreachable", async () => {
    const mockFetch: typeof fetch = async () => {
      throw new TypeError("Failed to fetch");
    };

    await expect(
      fetchBackendHealth({ baseUrl: "/api/v1", fetchImpl: mockFetch }),
    ).rejects.toThrow("Failed to fetch");
  });

  it("renders Checking, Ready, and Unavailable health badges", () => {
    expect(
      renderToStaticMarkup(
        createElement(BackendHealthBadge, { status: "checking" }),
      ),
    ).toContain("Backend: Checking");
    expect(
      renderToStaticMarkup(
        createElement(BackendHealthBadge, { status: "connected" }),
      ),
    ).toContain("Backend: Ready");
    expect(
      renderToStaticMarkup(
        createElement(BackendHealthBadge, { status: "disconnected" }),
      ),
    ).toContain("Backend: Unavailable");
  });

  it("handles 503 dependency outage safely and aborts on unmount", async () => {
    const abortSignals: AbortSignal[] = [];
    vi.spyOn(apiClient, "fetchBackendHealth").mockImplementation(
      async (opts) => {
        if (opts?.signal) {
          abortSignals.push(opts.signal);
        }
        throw new ApiError("Service unavailable", 503, null, null);
      },
    );

    const { unmount } = render(
      createElement(HealthProbeHarness, { pollMs: 60000 }),
    );
    await waitFor(() => {
      expect(screen.getByText("Backend: Unavailable")).toBeTruthy();
    });
    expect(screen.getByTestId("health-err").textContent).toBe(
      "Backend dependencies unavailable",
    );
    unmount();
    expect(abortSignals[0]?.aborted).toBe(true);
  });
});
