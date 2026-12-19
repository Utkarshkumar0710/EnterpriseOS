import type { PaginatedResponse } from "@/types/tickets";

export interface NotificationResponse {
  id: string;
  title: string;
  body: string;
  category: string;
  resource_type: string | null;
  resource_id: string | null;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface NotificationListParams {
  unread_only?: boolean;
  limit?: number;
  offset?: number;
}

export interface NotificationListResponse
  extends PaginatedResponse<NotificationResponse> {
  unread_count: number;
}

export interface UnreadNotificationCountResponse {
  unread_count: number;
}

export interface MarkNotificationsReadResponse {
  marked_count: number;
}
