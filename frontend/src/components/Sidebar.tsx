import { NavLink } from "react-router-dom";
import {
  BrandLogoIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CloseIcon,
  NavIcon,
} from "@/components/icons";
import { BackendHealthBadge } from "@/components/StatusBadge";
import { getGroupedNavItemsForRole, ROLE_LABELS } from "@/lib/navigation";
import type { BackendHealthStatus, PreviewRole } from "@/types/operations";

interface SidebarProps {
  role: PreviewRole;
  healthStatus: BackendHealthStatus;
  onRefreshHealth: () => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

function SidebarContent({
  role,
  healthStatus,
  onRefreshHealth,
  collapsed,
  onToggleCollapse,
  onNavigate,
}: {
  role: PreviewRole;
  healthStatus: BackendHealthStatus;
  onRefreshHealth: () => void;
  collapsed: boolean;
  onToggleCollapse?: () => void;
  onNavigate?: () => void;
}) {
  const grouped = getGroupedNavItemsForRole(role);

  return (
    <div
      className="flex h-full flex-col bg-sidebar text-ink"
      style={{ backgroundColor: "rgb(var(--eos-sidebar))" }}
    >
      <div
        className={`flex h-16 items-center border-b border-borderSubtle ${
          collapsed ? "justify-center px-2" : "justify-between px-3.5"
        }`}
      >
        {!collapsed ? (
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-primary/25 bg-primary/10 text-primary">
              <BrandLogoIcon className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold tracking-tight text-ink">
                EnterpriseOS
              </p>
              <p className="truncate text-[11px] text-inkSubtle">
                {ROLE_LABELS[role]} Console
              </p>
            </div>
          </div>
        ) : null}

        {onToggleCollapse ? (
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="hidden h-7 w-7 shrink-0 items-center justify-center rounded-md border border-borderSubtle bg-surface text-inkMuted transition-colors hover:border-borderStrong hover:text-ink lg:inline-flex"
          >
            {collapsed ? (
              <ChevronRightIcon className="h-3.5 w-3.5" />
            ) : (
              <ChevronLeftIcon className="h-3.5 w-3.5" />
            )}
          </button>
        ) : null}
      </div>

      <nav
        aria-label="Role navigation"
        className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4"
      >
        {grouped.map((section) => (
          <div key={section.group} className="space-y-1">
            {!collapsed ? (
              <p className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-wider text-inkSubtle">
                {section.group}
              </p>
            ) : null}
            {section.items.map((item) => (
              <NavLink
                key={item.id}
                to={item.path}
                end={item.path === "/"}
                onClick={onNavigate}
                title={collapsed ? item.label : undefined}
                aria-label={item.label}
                className={({ isActive }) =>
                  `group relative flex items-center ${
                    collapsed ? "justify-center px-2" : "justify-between px-3"
                  } rounded-md py-2 text-[13px] font-medium transition-colors ${
                    isActive
                      ? "border border-primary/25 bg-primary/10 text-primary"
                      : "border border-transparent text-inkMuted hover:bg-elevated hover:text-ink"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    {isActive && !collapsed ? (
                      <span
                        aria-hidden="true"
                        className="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-primary"
                      />
                    ) : null}
                    <span className="flex min-w-0 items-center gap-2.5">
                      <NavIcon name={item.icon} className="h-4 w-4 shrink-0" />
                      {!collapsed ? (
                        <span className="truncate">{item.label}</span>
                      ) : null}
                    </span>
                    {!collapsed && item.badge ? (
                      <span className="ml-2 rounded-full border border-borderSubtle bg-elevated px-2 py-0.5 font-mono text-[11px] tabular-nums text-inkMuted">
                        {item.badge}
                      </span>
                    ) : null}
                  </>
                )}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      <div className="space-y-1.5 border-t border-borderSubtle p-3">
        {collapsed ? (
          <div className="flex justify-center">
            <BackendHealthBadge
              status={healthStatus}
              onRefresh={onRefreshHealth}
              compact
            />
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-inkMuted">
                Live API
              </span>
              <BackendHealthBadge
                status={healthStatus}
                onRefresh={onRefreshHealth}
                compact
              />
            </div>
            <p className="font-mono text-[10px] text-inkSubtle">
              GET /api/v1/health/live
            </p>
          </>
        )}
      </div>
    </div>
  );
}

export function Sidebar({
  role,
  healthStatus,
  onRefreshHealth,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  return (
    <>
      <aside
        className={`sticky top-0 hidden h-screen shrink-0 border-r border-borderSubtle transition-[width] duration-150 lg:block ${
          collapsed ? "w-[72px]" : "w-64"
        }`}
      >
        <SidebarContent
          role={role}
          healthStatus={healthStatus}
          onRefreshHealth={onRefreshHealth}
          collapsed={collapsed}
          onToggleCollapse={onToggleCollapse}
        />
      </aside>

      {mobileOpen ? (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation"
        >
          <div
            className="fixed inset-0 bg-slate-950/60"
            onClick={onCloseMobile}
          />
          <aside
            className="relative z-10 flex w-72 max-w-[85vw] flex-col border-r border-borderStrong bg-popover shadow-popover"
            style={{ backgroundColor: "rgb(var(--eos-popover))" }}
          >
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              className="absolute right-3 top-4 inline-flex h-8 w-8 items-center justify-center rounded-md border border-borderSubtle bg-surface text-inkMuted hover:border-borderStrong hover:text-ink"
            >
              <CloseIcon className="h-4 w-4" />
            </button>
            <SidebarContent
              role={role}
              healthStatus={healthStatus}
              onRefreshHealth={onRefreshHealth}
              collapsed={false}
              onNavigate={onCloseMobile}
            />
          </aside>
        </div>
      ) : null}
    </>
  );
}
