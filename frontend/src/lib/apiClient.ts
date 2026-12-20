import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  setTokens,
} from "@/lib/tokenManager";
import type { AuthTokenResponse } from "@/types/auth";
import type { HealthReadyResponse } from "@/types/operations";

const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) || "/api/v1";

export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly retryAfterSeconds?: number;

  constructor(
    message: string,
    status: number,
    code?: string,
    retryAfterSeconds?: number,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export interface ApiRequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  auth?: boolean;
  retryOnAuthFailure?: boolean;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

let activeRefreshPromise: Promise<AuthTokenResponse | null> | null = null;

async function parseErrorResponse(response: Response): Promise<{
  detail: string;
  code?: string;
  retryAfterSeconds?: number;
}> {
  const retryAfterHeader = response.headers.get("Retry-After");
  const parsedRetry = retryAfterHeader ? Number.parseInt(retryAfterHeader, 10) : NaN;
  const retryAfterSeconds = Number.isFinite(parsedRetry) ? parsedRetry : undefined;

  try {
    const data = (await response.json()) as {
      detail?: unknown;
      code?: unknown;
    };
    const detail =
      typeof data.detail === "string" && data.detail.trim().length > 0
        ? data.detail
        : `Request failed with status ${response.status}`;
    const code = typeof data.code === "string" ? data.code : undefined;
    return { detail, code, retryAfterSeconds };
  } catch {
    return {
      detail: `Request failed with status ${response.status}`,
      retryAfterSeconds,
    };
  }
}

export async function refreshSessionSingleFlight(options?: {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}): Promise<AuthTokenResponse | null> {
  if (activeRefreshPromise !== null) {
    return activeRefreshPromise;
  }

  const currentRefreshToken = getRefreshToken();
  if (!currentRefreshToken) {
    clearTokens();
    return null;
  }

  const baseUrl = (options?.baseUrl ?? API_BASE_URL).replace(/\/+$/, "");
  const fetcher = options?.fetchImpl ?? fetch;

  activeRefreshPromise = (async () => {
    const response = await fetcher(`${baseUrl}/auth/refresh`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ refresh_token: currentRefreshToken }),
    });

    if (response.ok) {
      const data = (await response.json()) as AuthTokenResponse;
      setTokens(data.access_token, data.refresh_token);
      return data;
    }

    const err = await parseErrorResponse(response);
    if (response.status === 401 || response.status === 403) {
      clearTokens();
      return null;
    }

    // Preserve tokens on transient 429/503 responses.
    throw new ApiError(
      err.detail,
      response.status,
      err.code,
      err.retryAfterSeconds,
    );
  })().finally(() => {
    activeRefreshPromise = null;
  });

  return activeRefreshPromise;
}

export async function apiRequest<T>(
  path: string,
  options?: ApiRequestOptions,
): Promise<T> {
  const baseUrl = (options?.baseUrl ?? API_BASE_URL).replace(/\/+$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const fetcher = options?.fetchImpl ?? fetch;
  const method = options?.method ?? "GET";
  const useAuth = options?.auth ?? true;
  const isAuthBypassPath =
    normalizedPath === "/auth/login" || normalizedPath === "/auth/refresh";
  const shouldAttachAuth = useAuth && !isAuthBypassPath;

  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(options?.headers ?? {}),
  };

  const isFormData =
    typeof FormData !== "undefined" && options?.body instanceof FormData;

  if (
    options?.body !== undefined &&
    !isFormData &&
    !("Content-Type" in headers)
  ) {
    headers["Content-Type"] = "application/json";
  }

  if (shouldAttachAuth) {
    const accessToken = getAccessToken();
    if (accessToken) {
      headers.Authorization = `Bearer ${accessToken}`;
    }
  }

  const response = await fetcher(`${baseUrl}${normalizedPath}`, {
    method,
    headers,
    body:
      options?.body !== undefined
        ? isFormData
          ? (options.body as FormData)
          : JSON.stringify(options.body)
        : undefined,
    signal: options?.signal,
  });

  if (
    response.status === 401 &&
    shouldAttachAuth &&
    options?.retryOnAuthFailure !== false
  ) {
    const refreshed = await refreshSessionSingleFlight({
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    });
    if (refreshed !== null) {
      return apiRequest<T>(path, {
        ...options,
        retryOnAuthFailure: false,
      });
    }
  }

  if (!response.ok) {
    const err = await parseErrorResponse(response);
    throw new ApiError(
      err.detail,
      response.status,
      err.code,
      err.retryAfterSeconds,
    );
  }

  return (await response.json()) as T;
}

export async function apiGet<T>(
  path: string,
  options?: {
    signal?: AbortSignal;
    baseUrl?: string;
    fetchImpl?: typeof fetch;
    auth?: boolean;
  },
): Promise<T> {
  return apiRequest<T>(path, {
    method: "GET",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
    auth: options?.auth,
  });
}

export async function fetchBackendHealth(options?: {
  signal?: AbortSignal;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}): Promise<HealthReadyResponse> {
  return apiGet<HealthReadyResponse>("/health/ready", {
    ...options,
    auth: false,
  });
}
