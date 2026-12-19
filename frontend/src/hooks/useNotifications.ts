import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import {
  getUnreadNotificationCount,
  listNotifications,
  markAllNotificationsAsRead,
  markNotificationAsRead,
  type NotificationApiOptions,
} from "@/lib/notificationsApi";
import type {
  NotificationListParams,
  NotificationResponse,
} from "@/types/notifications";

export interface UseNotificationsOptions {
  initialParams?: NotificationListParams;
  autoFetchList?: boolean;
  autoFetchUnreadCount?: boolean;
  apiOptions?: Omit<NotificationApiOptions, "signal">;
}

type NotificationSyncEvent =
  | {
      type: "marked_read";
      notification: NotificationResponse;
      unreadCount: number;
    }
  | {
      type: "marked_all_read";
      unreadCount: number;
    };

type NotificationSyncListener = (event: NotificationSyncEvent) => void;

const syncListeners = new Set<NotificationSyncListener>();

export function subscribeNotificationSync(
  listener: NotificationSyncListener,
): () => void {
  syncListeners.add(listener);
  return () => {
    syncListeners.delete(listener);
  };
}

function emitNotificationSync(event: NotificationSyncEvent): void {
  for (const listener of syncListeners) {
    listener(event);
  }
}

function toErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error && error.message.trim().length > 0) {
    return error.message;
  }
  return fallback;
}

export function useNotifications(options: UseNotificationsOptions = {}) {
  const {
    initialParams,
    autoFetchList = false,
    autoFetchUnreadCount = true,
    apiOptions,
  } = options;

  const [params, setParams] = useState<NotificationListParams>(() => ({
    limit: 20,
    offset: 0,
    ...initialParams,
  }));
  const [items, setItems] = useState<NotificationResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(autoFetchList);
  const [error, setError] = useState<string | null>(null);
  const [mutating, setMutating] = useState(false);

  const [listTick, setListTick] = useState(0);
  const [countTick, setCountTick] = useState(0);
  const listAbortRef = useRef<AbortController | null>(null);
  const countAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return subscribeNotificationSync((event) => {
      if (event.type === "marked_read") {
        setUnreadCount(event.unreadCount);
        setItems((prev) =>
          prev.map((item) =>
            item.id === event.notification.id ? event.notification : item,
          ),
        );
      } else if (event.type === "marked_all_read") {
        const nowIso = new Date().toISOString();
        setUnreadCount(event.unreadCount);
        setItems((prev) =>
          prev.map((item) =>
            item.is_read
              ? item
              : { ...item, is_read: true, read_at: item.read_at ?? nowIso },
          ),
        );
      }
    });
  }, []);

  const refreshNotifications = useCallback(() => {
    setLoading(true);
    setError(null);
    setListTick((t) => t + 1);
  }, []);

  const refreshUnreadCount = useCallback(() => {
    setCountTick((t) => t + 1);
  }, []);

  useEffect(() => {
    if (!autoFetchList && listTick === 0) {
      return;
    }

    listAbortRef.current?.abort();
    const controller = new AbortController();
    listAbortRef.current = controller;

    listNotifications(params, {
      ...apiOptions,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        setItems(res.items);
        setTotal(res.total);
        setUnreadCount(res.unread_count);
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        setError(toErrorMessage(err, "Unable to load notifications."));
        setLoading(false);
      });

    return () => {
      controller.abort();
    };
  }, [autoFetchList, params, listTick, apiOptions]);

  useEffect(() => {
    if (!autoFetchUnreadCount && countTick === 0) {
      return;
    }

    countAbortRef.current?.abort();
    const controller = new AbortController();
    countAbortRef.current = controller;

    getUnreadNotificationCount({
      ...apiOptions,
      signal: controller.signal,
    })
      .then((res) => {
        if (!controller.signal.aborted) {
          setUnreadCount(res.unread_count);
        }
      })
      .catch((err: unknown) => {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        setError((prev) =>
          prev ?? toErrorMessage(err, "Unable to fetch unread count."),
        );
      });

    return () => {
      controller.abort();
    };
  }, [autoFetchUnreadCount, countTick, apiOptions]);

  const markAsRead = useCallback(
    async (notificationId: string): Promise<NotificationResponse> => {
      setMutating(true);
      setError(null);
      try {
        const updated = await markNotificationAsRead(
          notificationId,
          apiOptions,
        );
        const countRes = await getUnreadNotificationCount(apiOptions);
        setItems((prev) =>
          prev.map((item) => (item.id === notificationId ? updated : item)),
        );
        setUnreadCount(countRes.unread_count);
        emitNotificationSync({
          type: "marked_read",
          notification: updated,
          unreadCount: countRes.unread_count,
        });
        return updated;
      } catch (err: unknown) {
        setError(toErrorMessage(err, "Unable to mark notification as read."));
        throw err;
      } finally {
        setMutating(false);
      }
    },
    [apiOptions],
  );

  const markAllAsRead = useCallback(async (): Promise<number> => {
    setMutating(true);
    setError(null);
    try {
      const res = await markAllNotificationsAsRead(apiOptions);
      const nowIso = new Date().toISOString();
      setItems((prev) =>
        prev.map((item) =>
          item.is_read
            ? item
            : { ...item, is_read: true, read_at: item.read_at ?? nowIso },
        ),
      );
      setUnreadCount(0);
      emitNotificationSync({
        type: "marked_all_read",
        unreadCount: 0,
      });
      return res.marked_count;
    } catch (err: unknown) {
      setError(
        toErrorMessage(err, "Unable to mark all notifications as read."),
      );
      throw err;
    } finally {
      setMutating(false);
    }
  }, [apiOptions]);

  return {
    params,
    setParams,
    items,
    total,
    unreadCount,
    loading,
    error,
    mutating,
    refreshNotifications,
    refreshUnreadCount,
    markAsRead,
    markAllAsRead,
  };
}
