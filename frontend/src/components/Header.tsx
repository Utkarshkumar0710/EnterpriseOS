import { useEffect, useRef, useState } from "react";
import { CloseIcon, MenuIcon, SearchIcon } from "@/components/icons";
import { NotificationDropdown } from "@/components/notifications/NotificationDropdown";
import { BackendHealthBadge, StatusBadge } from "@/components/StatusBadge";
import { ThemeToggle } from "@/components/ThemeToggle";
import { ROLE_LABELS } from "@/lib/navigation";
import type { AuthenticatedUser } from "@/types/auth";
import type {
  BackendHealthStatus,
  PreviewRole,
  ThemeMode,
} from "@/types/operations";

interface HeaderProps {
  role: PreviewRole;
  user: AuthenticatedUser | null;
  onLogout: () => Promise<void>;
  onNavigateChangePassword: () => void;
  theme: ThemeMode;
  onToggleTheme: () => void;
  healthStatus: BackendHealthStatus;
  onRefreshHealth: () => void;
  searchQuery: string;
  onSearchChange: (value: string) => void;
  onOpenMobileMenu: () => void;
}

export function Header({
  role,
  user,
  onLogout,
  onNavigateChangePassword,
  theme,
  onToggleTheme,
  healthStatus,
  onRefreshHealth,
  searchQuery,
  onSearchChange,
  onOpenMobileMenu,
}: HeaderProps) {
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const displayName = user?.full_name ?? ROLE_LABELS[role];
  const displayEmail = user?.email ?? "";
  const initials = displayName
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("") || ROLE_LABELS[role].slice(0, 2).toUpperCase();

  async function handleSignOutClick() {
    if (loggingOut) {
      return;
    }
    setLogoutError(null);
    setLoggingOut(true);
    try {
      await onLogout();
      setProfileOpen(false);
    } catch {
      setLogoutError("Unable to complete sign out. Please try again.");
    } finally {
      setLoggingOut(false);
    }
  }

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.key === "/" &&
        !(e.target instanceof HTMLInputElement) &&
        !(e.target instanceof HTMLTextAreaElement) &&
        !(e.target instanceof HTMLSelectElement)
      ) {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (e.key === "Escape") {
        setNotifOpen(false);
        setProfileOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-borderSubtle bg-surface px-4 lg:px-6">
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-borderSubtle bg-elevated text-inkMuted transition-colors hover:border-borderStrong hover:text-ink lg:hidden"
        >
          <MenuIcon className="h-4 w-4" />
        </button>

        <div className="relative hidden w-full max-w-md md:block">
          <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-inkSubtle" />
          <input
            ref={searchRef}
            type="text"
            role="searchbox"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            aria-label="Filter dashboard requests and tickets"
            placeholder="Filter requests, IDs, or users... (press /)"
            className="h-9 w-full rounded-md border border-borderSubtle bg-elevated pl-9 pr-10 text-xs text-ink placeholder:text-inkSubtle transition-colors focus:border-primary focus:outline-none"
          />
          {searchQuery ? (
            <button
              type="button"
              onClick={() => onSearchChange("")}
              aria-label="Clear search filter"
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-inkSubtle hover:text-ink"
            >
              <CloseIcon className="h-3.5 w-3.5" />
            </button>
          ) : (
            <kbd className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded border border-borderStrong bg-surface px-1.5 py-0.5 font-mono text-[10px] text-inkSubtle">
              /
            </kbd>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-2.5">
        <div className="hidden xl:flex">
          <BackendHealthBadge
            status={healthStatus}
            onRefresh={onRefreshHealth}
          />
        </div>

        <StatusBadge label={ROLE_LABELS[role]} tone="info" withDot={false} />

        <ThemeToggle theme={theme} onToggle={onToggleTheme} />

        <NotificationDropdown
          role={role}
          open={notifOpen}
          onToggle={() => {
            setNotifOpen((o) => !o);
            setProfileOpen(false);
          }}
          onClose={() => setNotifOpen(false)}
        />

        <div className="relative">
          <button
            type="button"
            onClick={() => {
              setProfileOpen((o) => !o);
              setNotifOpen(false);
            }}
            aria-expanded={profileOpen}
            aria-label="Open account menu"
            className="hidden items-center gap-2 rounded-md border border-borderSubtle bg-elevated px-2.5 py-1.5 text-left transition-colors hover:border-borderStrong sm:flex"
          >
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary/15 font-mono text-[11px] font-semibold text-primary">
              {initials}
            </span>
            <span className="leading-tight">
              <span className="block text-xs font-medium text-ink">
                {displayName}
              </span>
              <span className="block text-[10px] text-inkSubtle">
                {ROLE_LABELS[role]}
              </span>
            </span>
          </button>

          {profileOpen ? (
            <div
              role="region"
              aria-label="Account menu"
              className="absolute right-0 mt-2 w-64 rounded-lg border border-borderStrong bg-popover p-3 shadow-popover"
              style={{ backgroundColor: "rgb(var(--eos-popover))" }}
            >
              <p className="text-xs font-semibold text-ink">{displayName}</p>
              {displayEmail ? (
                <p className="mt-0.5 truncate font-mono text-[11px] text-inkMuted">
                  {displayEmail}
                </p>
              ) : null}
              {user?.employee_code ? (
                <p className="mt-1 font-mono text-[10px] text-inkSubtle">
                  {user.employee_code} · {ROLE_LABELS[role]}
                </p>
              ) : null}

              {logoutError ? (
                <p role="alert" className="mt-2 text-[11px] text-danger">
                  {logoutError}
                </p>
              ) : null}

              <div className="mt-3 flex flex-col gap-1 border-t border-borderSubtle pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setProfileOpen(false);
                    onNavigateChangePassword();
                  }}
                  className="rounded-md px-2.5 py-1.5 text-left text-xs font-medium text-inkMuted transition-colors hover:bg-elevated hover:text-ink"
                >
                  Change password
                </button>
                <button
                  type="button"
                  onClick={handleSignOutClick}
                  disabled={loggingOut}
                  className="rounded-md px-2.5 py-1.5 text-left text-xs font-medium text-danger transition-colors hover:bg-danger/10 disabled:opacity-60"
                >
                  {loggingOut ? "Signing out..." : "Sign out"}
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
