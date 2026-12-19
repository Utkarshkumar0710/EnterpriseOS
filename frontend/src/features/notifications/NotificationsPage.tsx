import { useNavigate } from "react-router-dom";
import { NotificationItem } from "@/components/notifications/NotificationItem";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import { useNotifications } from "@/hooks/useNotifications";
import type { PreviewRole } from "@/types/operations";

const PAGE_SIZE = 10;

export function NotificationsPage({ role }: { role: PreviewRole }) {
  const navigate = useNavigate();
  const {
    params,
    setParams,
    items,
    total,
    unreadCount,
    loading,
    error,
    mutating,
    refreshNotifications,
    markAsRead,
    markAllAsRead,
  } = useNotifications({
    initialParams: { limit: PAGE_SIZE, offset: 0, unread_only: false },
    autoFetchList: true,
    autoFetchUnreadCount: true,
  });

  const currentOffset = params.offset ?? 0;
  const currentLimit = params.limit ?? PAGE_SIZE;
  const currentPage = Math.floor(currentOffset / currentLimit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / currentLimit));
  const unreadOnly = Boolean(params.unread_only);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-ink">
              Notifications
            </h1>
            <StatusBadge label="Live Data" tone="success" />
            <span className="rounded-md border border-borderSubtle bg-surface px-2.5 py-0.5 font-mono text-xs text-ink">
              {unreadCount} unread
            </span>
          </div>
          <p className="mt-1 text-sm text-inkMuted">
            Real-time ticket and workflow updates scoped to your account.
          </p>
        </div>

        <button
          type="button"
          disabled={mutating || unreadCount === 0}
          onClick={() => void markAllAsRead()}
          className="rounded-md bg-primary px-4 py-2 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Mark All Read
        </button>
      </div>

      <div
        className="flex flex-wrap items-center gap-2"
        role="group"
        aria-label="Filter notifications"
      >
        <button
          type="button"
          onClick={() =>
            setParams((prev) => ({ ...prev, offset: 0, unread_only: false }))
          }
          className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
            !unreadOnly
              ? "border-blue-600/35 bg-blue-500/10 text-blue-600 dark:border-blue-400/35 dark:text-blue-400"
              : "border-borderSubtle bg-surface text-inkMuted hover:border-borderStrong hover:text-ink"
          }`}
        >
          All
        </button>
        <button
          type="button"
          onClick={() =>
            setParams((prev) => ({ ...prev, offset: 0, unread_only: true }))
          }
          className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
            unreadOnly
              ? "border-blue-600/35 bg-blue-500/10 text-blue-600 dark:border-blue-400/35 dark:text-blue-400"
              : "border-borderSubtle bg-surface text-inkMuted hover:border-borderStrong hover:text-ink"
          }`}
        >
          Unread Only
        </button>
      </div>

      {loading ? (
        <LoadingState label="Loading notifications..." />
      ) : error ? (
        <ErrorState
          title="Unable to load notifications"
          message={error}
          onRetry={refreshNotifications}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title={unreadOnly ? "No unread notifications" : "No notifications yet"}
          description={
            unreadOnly
              ? "All of your notifications have been read."
              : "Ticket updates and assignments will appear here."
          }
        />
      ) : (
        <ul className="space-y-3">
          {items.map((notification) => (
            <NotificationItem
              key={notification.id}
              notification={notification}
              role={role}
              mutating={mutating}
              onMarkRead={markAsRead}
              onNavigate={(path) => navigate(path)}
            />
          ))}
        </ul>
      )}

      <div className="flex items-center justify-between rounded-lg border border-borderSubtle bg-surface px-4 py-2.5 text-xs text-inkMuted">
        <span>
          Page {currentPage} of {totalPages} · {total} total
        </span>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={currentOffset <= 0 || loading}
            onClick={() =>
              setParams((prev) => ({
                ...prev,
                offset: Math.max(0, (prev.offset ?? 0) - currentLimit),
              }))
            }
            className="rounded-md border border-borderSubtle bg-elevated px-3 py-1 font-medium text-ink transition-colors hover:border-borderStrong disabled:opacity-50"
          >
            Previous
          </button>
          <button
            type="button"
            disabled={currentOffset + currentLimit >= total || loading}
            onClick={() =>
              setParams((prev) => ({
                ...prev,
                offset: (prev.offset ?? 0) + currentLimit,
              }))
            }
            className="rounded-md border border-borderSubtle bg-elevated px-3 py-1 font-medium text-ink transition-colors hover:border-borderStrong disabled:opacity-50"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
