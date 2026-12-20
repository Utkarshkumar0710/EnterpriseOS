import { apiRequest } from "@/lib/apiClient";
import type {
  MarkNotificationsReadResponse,
  NotificationListParams,
  NotificationListResponse,
  NotificationResponse,
  UnreadNotificationCountResponse,
} from "@/types/notifications";

export interface NotificationApiOptions {
  signal?: AbortSignal;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

function buildNotificationQueryString(params?: NotificationListParams): string {
  if (!params) {
    return "";
  }
  const search = new URLSearchParams();
  if (params.unread_only !== undefined) {
    search.set("unread_only", String(params.unread_only));
  }
  if (params.limit !== undefined) {
    search.set("limit", String(params.limit));
  }
  if (params.offset !== undefined) {
    search.set("offset", String(params.offset));
  }
  const query = search.toString();
  return query ? `?${query}` : "";
}

export async function listNotifications(
  params?: NotificationListParams,
  options?: NotificationApiOptions,
): Promise<NotificationListResponse> {
  const qs = buildNotificationQueryString(params);
  return apiRequest<NotificationListResponse>(`/notifications${qs}`, {
    method: "GET",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function getUnreadNotificationCount(
  options?: NotificationApiOptions,
): Promise<UnreadNotificationCountResponse> {
  return apiRequest<UnreadNotificationCountResponse>(
    "/notifications/unread-count",
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function markNotificationAsRead(
  notificationId: string,
  options?: NotificationApiOptions,
): Promise<NotificationResponse> {
  return apiRequest<NotificationResponse>(
    `/notifications/${encodeURIComponent(notificationId)}/read`,
    {
      method: "PATCH",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function markAllNotificationsAsRead(
  options?: NotificationApiOptions,
): Promise<MarkNotificationsReadResponse> {
  return apiRequest<MarkNotificationsReadResponse>("/notifications/read-all", {
    method: "POST",
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}
