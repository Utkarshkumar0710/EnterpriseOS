import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, fetchBackendHealth } from "@/lib/apiClient";
import type { BackendHealthStatus } from "@/types/operations";

export interface BackendHealthState {
  status: BackendHealthStatus;
  serviceName: string | null;
  lastCheckedAt: string | null;
  errorMessage: string | null;
  refresh: () => void;
}

function formatNow(): string {
  return new Date().toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function toSafeHealthError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 503) {
      return "Backend dependencies unavailable";
    }
    if (err.status === 429) {
      return "Health check rate limited";
    }
    return "Backend readiness check failed";
  }
  return "Backend unreachable";
}

export function useBackendHealth(pollIntervalMs = 30000): BackendHealthState {
  const [status, setStatus] = useState<BackendHealthStatus>("checking");
  const [serviceName, setServiceName] = useState<string | null>(null);
  const [lastCheckedAt, setLastCheckedAt] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const mountedRef = useRef(true);
  const inFlightRef = useRef(false);

  const runProbe = useCallback((signal?: AbortSignal) => {
    if (inFlightRef.current) {
      return;
    }
    inFlightRef.current = true;
    fetchBackendHealth({ signal })
      .then((data) => {
        if (!mountedRef.current || signal?.aborted) {
          return;
        }
        if (data.status === "ready" || data.status === "ok") {
          setStatus("connected");
          setServiceName("EnterpriseOS");
          setErrorMessage(null);
        } else {
          setStatus("disconnected");
          setServiceName(null);
          setErrorMessage("Backend dependencies unavailable");
        }
        setLastCheckedAt(formatNow());
      })
      .catch((err: unknown) => {
        if (
          !mountedRef.current ||
          signal?.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        setStatus("disconnected");
        setServiceName(null);
        setErrorMessage(toSafeHealthError(err));
        setLastCheckedAt(formatNow());
      })
      .finally(() => {
        inFlightRef.current = false;
      });
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    const controller = new AbortController();
    runProbe(controller.signal);

    const timer = window.setInterval(() => {
      runProbe(controller.signal);
    }, pollIntervalMs);

    return () => {
      mountedRef.current = false;
      controller.abort();
      window.clearInterval(timer);
    };
  }, [runProbe, pollIntervalMs]);

  const refresh = useCallback(() => {
    setStatus("checking");
    runProbe();
  }, [runProbe]);

  return { status, serviceName, lastCheckedAt, errorMessage, refresh };
}
