import { StatusBadge } from "@/components/StatusBadge";
import { resolveNotificationTargetPath } from "@/lib/notificationNavigation";
import { formatTicketTimestamp } from "@/lib/ticketFormatters";
import type { NotificationResponse } from "@/types/notifications";
import type { PreviewRole } from "@/types/operations";

export interface NotificationItemProps {
  notification: NotificationResponse;
  role: PreviewRole;
  mutating?: boolean;
  compact?: boolean;
  onMarkRead: (notificationId: string) => Promise<unknown>;
  onNavigate?: (path: string) => void;
}

export function NotificationItem({
  notification,
  role,
  mutating = false,
  compact = false,
  onMarkRead,
  onNavigate,
}: NotificationItemProps) {
  const targetPath = resolveNotificationTargetPath(notification, role);

  async function handleOpenTarget() {
    if (!targetPath) {
      return;
    }
    if (!notification.is_read && !mutating) {
      try {
        await onMarkRead(notification.id);
      } catch {
        // Error surfaced by hook; still allow navigation to target view
      }
    }
    onNavigate?.(targetPath);
  }

  return (
    <li
      className={`rounded-md border transition-colors ${
        compact ? "p-2.5" : "p-4"
      } ${
        notification.is_read
          ? "border-borderSubtle bg-surface"
          : "border-primary/30 bg-primary/5"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            {!notification.is_read ? (
              <span
                aria-label="Unread notification"
                className="h-2 w-2 shrink-0 rounded-full bg-primary"
              />
            ) : null}
            <p className="text-xs font-semibold text-ink">
              {notification.title}
            </p>
            <StatusBadge
              label={notification.category}
              tone="neutral"
              withDot={false}
            />
          </div>
          <p className="text-xs text-inkMuted">{notification.body}</p>
          <p className="text-[11px] text-inkSubtle">
            {formatTicketTimestamp(notification.created_at)}
          </p>
        </div>

        <div className="flex shrink-0 flex-col items-end gap-1.5">
          {!notification.is_read ? (
            <button
              type="button"
              disabled={mutating}
              onClick={() => void onMarkRead(notification.id)}
              className="rounded border border-borderSubtle bg-elevated px-2 py-1 text-[11px] font-medium text-ink transition-colors hover:border-borderStrong disabled:cursor-not-allowed disabled:opacity-50"
            >
              Mark as read
            </button>
          ) : (
            <span className="text-[11px] text-inkSubtle">Read</span>
          )}

          {targetPath && onNavigate ? (
            <button
              type="button"
              disabled={mutating}
              onClick={() => void handleOpenTarget()}
              className="text-[11px] font-medium text-primary hover:underline disabled:opacity-50"
            >
              View Ticket
            </button>
          ) : null}
        </div>
      </div>
    </li>
  );
}
