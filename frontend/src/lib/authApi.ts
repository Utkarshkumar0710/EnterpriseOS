import {
  ApiError,
  apiRequest,
  refreshSessionSingleFlight,
} from "@/lib/apiClient";
import { clearTokens, setTokens } from "@/lib/tokenManager";
import type {
  AuthenticatedUser,
  AuthTokenResponse,
  LogoutAllResponse,
  MessageResponse,
} from "@/types/auth";

export interface AuthApiOptions {
  signal?: AbortSignal;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

export async function login(
  email: string,
  password: string,
  options?: AuthApiOptions,
): Promise<AuthTokenResponse> {
  const response = await apiRequest<AuthTokenResponse>("/auth/login", {
    method: "POST",
    body: { email, password },
    auth: false,
    retryOnAuthFailure: false,
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
  setTokens(response.access_token, response.refresh_token);
  return response;
}

export async function refresh(
  options?: AuthApiOptions,
): Promise<AuthTokenResponse> {
  const refreshed = await refreshSessionSingleFlight({
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
  if (refreshed === null) {
    throw new ApiError("Session expired or invalid.", 401, "authentication_required");
  }
  return refreshed;
}

export async function logout(
  options?: AuthApiOptions,
): Promise<MessageResponse> {
  try {
    return await apiRequest<MessageResponse>("/auth/logout", {
      method: "POST",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    });
  } finally {
    clearTokens({ notify: false });
  }
}

export async function logoutAll(
  options?: AuthApiOptions,
): Promise<LogoutAllResponse> {
  try {
    return await apiRequest<LogoutAllResponse>("/auth/logout-all", {
      method: "POST",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    });
  } finally {
    clearTokens({ notify: false });
  }
}

export async function getCurrentUser(
  options?: AuthApiOptions,
): Promise<AuthenticatedUser> {
  return apiRequest<AuthenticatedUser>("/auth/me", {
    method: "GET",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function changePassword(
  currentPassword: string,
  newPassword: string,
  options?: AuthApiOptions,
): Promise<MessageResponse> {
  return apiRequest<MessageResponse>("/auth/change-password", {
    method: "POST",
    body: {
      current_password: currentPassword,
      new_password: newPassword,
    },
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}
