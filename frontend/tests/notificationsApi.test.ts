import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getUnreadNotificationCount,
  listNotifications,
  markAllNotificationsAsRead,
  markNotificationAsRead,
} from "@/lib/notificationsApi";
import { clearTokens, setTokens } from "@/lib/tokenManager";
import type {
  MarkNotificationsReadResponse,
  NotificationListResponse,
  NotificationResponse,
  UnreadNotificationCountResponse,
} from "@/types/notifications";

const SAMPLE_NOTIF: NotificationResponse = {
  id: "01950000-0000-7000-8000-000000000501",
  title: "Ticket #42 Assigned",
  body: "Your ticket has been assigned to IT support.",
  category: "ticket",
  resource_type: "ticket",
  resource_id: "01950000-0000-7000-8000-000000000101",
  is_read: false,
  read_at: null,
  created_at: "2026-12-17T10:10:00Z",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("notificationsApi client", () => {
  beforeEach(() => {
    clearTokens({ notify: false });
    setTokens("test-access-jwt", "test-refresh-token");
  });

  afterEach(() => {
    clearTokens({ notify: false });
    vi.restoreAllMocks();
  });

  it("listNotifications and getUnreadNotificationCount use authenticated endpoints with query params", async () => {
    const listBody: NotificationListResponse = {
      items: [SAMPLE_NOTIF],
      total: 1,
      limit: 10,
      offset: 0,
      unread_count: 1,
    };
    const countBody: UnreadNotificationCountResponse = { unread_count: 3 };

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(listBody, 200))
      .mockResolvedValueOnce(jsonResponse(countBody, 200));

    const opts = { baseUrl: "/api/v1", fetchImpl: fetchMock };
    const listRes = await listNotifications(
      { unread_only: true, limit: 10, offset: 0 },
      opts,
    );
    const countRes = await getUnreadNotificationCount(opts);

    expect(listRes.unread_count).toBe(1);
    expect(countRes.unread_count).toBe(3);

    const [listUrl, listInit] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(listInit.method).toBe("GET");
    expect(listUrl).toBe(
      "/api/v1/notifications?unread_only=true&limit=10&offset=0",
    );

    const [countUrl, countInit] = fetchMock.mock.calls[1] as unknown as [
      string,
      RequestInit,
    ];
    expect(countInit.method).toBe("GET");
    expect(countUrl).toBe("/api/v1/notifications/unread-count");
  });

  it("markNotificationAsRead and markAllNotificationsAsRead send PATCH /read and POST /read-all without user_id", async () => {
    const readNotif: NotificationResponse = {
      ...SAMPLE_NOTIF,
      is_read: true,
      read_at: "2026-12-17T10:12:00Z",
    };
    const bulkBody: MarkNotificationsReadResponse = { marked_count: 2 };

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(readNotif, 200))
      .mockResolvedValueOnce(jsonResponse(bulkBody, 200));

    const opts = { baseUrl: "/api/v1", fetchImpl: fetchMock };
    const single = await markNotificationAsRead(SAMPLE_NOTIF.id, opts);
    const bulk = await markAllNotificationsAsRead(opts);

    expect(single.is_read).toBe(true);
    expect(bulk.marked_count).toBe(2);

    const [singleUrl, singleInit] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(singleUrl).toBe(`/api/v1/notifications/${SAMPLE_NOTIF.id}/read`);
    expect(singleInit.method).toBe("PATCH");
    expect(singleInit.body).toBeUndefined();

    const [bulkUrl, bulkInit] = fetchMock.mock.calls[1] as unknown as [
      string,
      RequestInit,
    ];
    expect(bulkUrl).toBe("/api/v1/notifications/read-all");
    expect(bulkInit.method).toBe("POST");
  });

  it("propagates 404 when accessing another user's notification", async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse(
        { detail: "Notification was not found.", code: "not_found" },
        404,
      ),
    );
    await expect(
      markNotificationAsRead(SAMPLE_NOTIF.id, {
        baseUrl: "/api/v1",
        fetchImpl: fetchMock,
      }),
    ).rejects.toMatchObject({
      status: 404,
      code: "not_found",
      message: "Notification was not found.",
    });
  });
});
