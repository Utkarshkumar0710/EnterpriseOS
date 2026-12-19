import { useState } from "react";
import { Outlet } from "react-router-dom";
import { Header } from "@/components/Header";
import { Sidebar } from "@/components/Sidebar";
import { StatusBadge } from "@/components/StatusBadge";
import type { AuthenticatedUser } from "@/types/auth";
import type {
  BackendHealthStatus,
  PreviewRole,
  ThemeMode,
} from "@/types/operations";

interface CommandCenterLayoutProps {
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
}

export function CommandCenterLayout({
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
}: CommandCenterLayoutProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  return (
    <div className="flex min-h-screen bg-canvas text-ink">
      <Sidebar
        role={role}
        healthStatus={healthStatus}
        onRefreshHealth={onRefreshHealth}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((c) => !c)}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Header
          role={role}
          user={user}
          onLogout={onLogout}
          onNavigateChangePassword={onNavigateChangePassword}
          theme={theme}
          onToggleTheme={onToggleTheme}
          healthStatus={healthStatus}
          onRefreshHealth={onRefreshHealth}
          searchQuery={searchQuery}
          onSearchChange={onSearchChange}
          onOpenMobileMenu={() => setMobileOpen(true)}
        />

        <div className="border-b border-borderSubtle bg-elevated px-4 py-2 lg:px-6">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 text-xs text-inkMuted">
            <span>
              <strong className="font-semibold text-ink">
                Workspace Preview:
              </strong>{" "}
              Authentication is live; dashboard figures, charts, and queues
              remain synthetic demonstration data until Phases 4–9.
            </span>
            <StatusBadge
              label="Authenticated · Demo Data"
              tone="info"
              withDot={false}
            />
          </div>
        </div>

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
