import { Link, useInRouterContext, useNavigate } from "react-router-dom";
import { BellIcon } from "@/components/icons";
import { NotificationItem } from "@/components/notifications/NotificationItem";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { useNotifications } from "@/hooks/useNotifications";
import type { PreviewRole } from "@/types/operations";

export interface NotificationDropdownProps {
  role: PreviewRole;
  open: boolean;
  onToggle: () => void;
  onClose: () => void;
}

function NotificationDropdownInner({
  role,
  open,
  onToggle,
  onClose,
  inRouter,
  onNavigate,
}: NotificationDropdownProps & {
  inRouter: boolean;
  onNavigate: (path: string) => void;
}) {
  const {
    items,
    unreadCount,
    loading,
    error,
    mutating,
    refreshNotifications,
    markAsRead,
    markAllAsRead,
  } = useNotifications({
    initialParams: { limit: 8, offset: 0 },
    autoFetchList: false,
    autoFetchUnreadCount: true,
  });

  function handleBellClick() {
    if (!open) {
      refreshNotifications();
    }
    onToggle();
  }

  return (
    <div className="relative">
      <button
        type="button"
        onClick={handleBellClick}
        aria-expanded={open}
        aria-label="Toggle notifications"
        className="relative inline-flex h-9 w-9 items-center justify-center rounded-md border border-borderSubtle bg-elevated text-inkMuted transition-colors hover:border-borderStrong hover:text-ink"
      >
        <BellIcon className="h-4 w-4" />
        {unreadCount > 0 ? (
          <span
            aria-label={`${unreadCount} unread notifications`}
            className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 font-mono text-[10px] font-semibold text-white"
          >
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          role="region"
          aria-label="Notifications popover"
          className="absolute right-0 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-lg border border-borderStrong bg-popover p-3 shadow-popover sm:w-96"
          style={{ backgroundColor: "rgb(var(--eos-popover))" }}
        >
          <div className="flex items-center justify-between border-b border-borderSubtle pb-2">
            <p className="text-xs font-semibold text-ink">
              Notifications ({unreadCount} unread)
            </p>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                disabled={mutating || unreadCount === 0}
                onClick={() => void markAllAsRead()}
                className="text-[11px] font-medium text-primary hover:underline disabled:cursor-not-allowed disabled:opacity-50"
              >
                Mark all read
              </button>
              {inRouter ? (
                <Link
                  to="/notifications"
                  onClick={onClose}
                  className="text-[11px] font-medium text-inkMuted hover:text-ink hover:underline"
                >
                  View All
                </Link>
              ) : (
                <a
                  href="/notifications"
                  onClick={onClose}
                  className="text-[11px] font-medium text-inkMuted hover:text-ink hover:underline"
                >
                  View All
                </a>
              )}
            </div>
          </div>

          <div className="mt-2 max-h-80 overflow-y-auto">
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
                title="No notifications"
                description="You are all caught up."
              />
            ) : (
              <ul className="space-y-2">
                {items.map((n) => (
                  <NotificationItem
                    key={n.id}
                    notification={n}
                    role={role}
                    mutating={mutating}
                    compact
                    onMarkRead={markAsRead}
                    onNavigate={(path) => {
                      onClose();
                      onNavigate(path);
                    }}
                  />
                ))}
              </ul>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function RouterNotificationDropdown(props: NotificationDropdownProps) {
  const navigate = useNavigate();
  return (
    <NotificationDropdownInner
      {...props}
      inRouter
      onNavigate={(path) => navigate(path)}
    />
  );
}

export function NotificationDropdown(props: NotificationDropdownProps) {
  const inRouter = useInRouterContext();
  if (inRouter) {
    return <RouterNotificationDropdown {...props} />;
  }
  return (
    <NotificationDropdownInner
      {...props}
      inRouter={false}
      onNavigate={(path) => {
        if (typeof window !== "undefined") {
          window.location.assign(path);
        }
      }}
    />
  );
}
