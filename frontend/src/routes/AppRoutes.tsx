import {
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { AccessDeniedPage } from "@/features/auth/AccessDeniedPage";
import { AdminAgentsPage } from "@/features/admin/AdminAgentsPage";
import { AdminAuditLogsPage } from "@/features/admin/AdminAuditLogsPage";
import { AdminDepartmentsPage } from "@/features/admin/AdminDepartmentsPage";
import { AdminEmployeesPage } from "@/features/admin/AdminEmployeesPage";
import { AdminSettingsPage } from "@/features/admin/AdminSettingsPage";
import { AdminWorkflowsPage } from "@/features/admin/AdminWorkflowsPage";
import { AccessRequestsPage } from "@/features/approvals/AccessRequestsPage";
import { AdminAccessPage } from "@/features/approvals/AdminAccessPage";
import { ManagerApprovalsPage } from "@/features/approvals/ManagerApprovalsPage";
import { AssistantPage } from "@/features/assistant/AssistantPage";
import { ChangePasswordPage } from "@/features/auth/ChangePasswordPage";
import { LoginPage } from "@/features/auth/LoginPage";
import { AdminDashboard } from "@/features/dashboard/AdminDashboard";
import { EmployeeDashboard } from "@/features/dashboard/EmployeeDashboard";
import { ManagerDashboard } from "@/features/dashboard/ManagerDashboard";
import { PreviewSubpage } from "@/features/dashboard/PreviewSubpage";
import { NotificationsPage } from "@/features/notifications/NotificationsPage";
import { AdminKnowledgePage } from "@/features/knowledge/AdminKnowledgePage";
import { AdminPoliciesPage } from "@/features/knowledge/AdminPoliciesPage";
import { KnowledgeBasePage } from "@/features/knowledge/KnowledgeBasePage";
import { ResearchDashboardPage } from "@/features/research/ResearchDashboardPage";
import { AdminTicketsPage } from "@/features/tickets/AdminTicketsPage";
import { ManagerTicketsPage } from "@/features/tickets/ManagerTicketsPage";
import { MyTicketsPage } from "@/features/tickets/MyTicketsPage";
import { useAuth } from "@/hooks/useAuth";
import { CommandCenterLayout } from "@/layouts/CommandCenterLayout";
import {
  resolveUserDashboardRole,
  sanitizeRedirectPath,
} from "@/lib/authRole";
import { getNavItemsForRole, ROLE_LABELS } from "@/lib/navigation";
import { ProtectedRoute } from "@/routes/ProtectedRoute";
import type {
  BackendHealthStatus,
  PreviewRole,
  ThemeMode,
} from "@/types/operations";

interface AppRoutesProps {
  theme: ThemeMode;
  onToggleTheme: () => void;
  healthStatus: BackendHealthStatus;
  lastCheckedAt: string | null;
  onRefreshHealth: () => void;
  searchQuery: string;
  onSearchChange: (value: string) => void;
}

const ALL_ROLES: PreviewRole[] = ["administrator", "manager", "employee"];

export function AppRoutes({
  theme,
  onToggleTheme,
  healthStatus,
  lastCheckedAt,
  onRefreshHealth,
  searchQuery,
  onSearchChange,
}: AppRoutesProps) {
  const { user, status, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const role = resolveUserDashboardRole(user);
  const rawFrom = (location.state as { from?: string } | null)?.from;
  const postLoginTarget = sanitizeRedirectPath(rawFrom, "/");

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <Routes>
      <Route
        path="/login"
        element={
          status === "authenticated" ? (
            <Navigate to={postLoginTarget} replace />
          ) : status === "must_change_password" ? (
            <Navigate to="/change-password" replace />
          ) : (
            <LoginPage theme={theme} onToggleTheme={onToggleTheme} />
          )
        }
      />

      <Route
        path="/change-password"
        element={
          <ProtectedRoute allowDuringPasswordChange>
            <ChangePasswordPage theme={theme} onToggleTheme={onToggleTheme} />
          </ProtectedRoute>
        }
      />

      <Route element={<ProtectedRoute />}>
        <Route
          element={
            <CommandCenterLayout
              role={role}
              user={user}
              onLogout={handleLogout}
              onNavigateChangePassword={() => navigate("/change-password")}
              theme={theme}
              onToggleTheme={onToggleTheme}
              healthStatus={healthStatus}
              onRefreshHealth={onRefreshHealth}
              searchQuery={searchQuery}
              onSearchChange={onSearchChange}
            />
          }
        >
          <Route
            path="/"
            element={
              role === "administrator" ? (
                <AdminDashboard
                  healthStatus={healthStatus}
                  lastCheckedAt={lastCheckedAt}
                  onRefreshHealth={onRefreshHealth}
                  searchQuery={searchQuery}
                />
              ) : role === "manager" ? (
                <ManagerDashboard searchQuery={searchQuery} />
              ) : (
                <EmployeeDashboard searchQuery={searchQuery} />
              )
            }
          />

          <Route
            path="/notifications"
            element={<NotificationsPage role={role} />}
          />

          <Route path="/knowledge" element={<KnowledgeBasePage />} />
          <Route path="/assistant" element={<AssistantPage />} />

          {ALL_ROLES.flatMap((targetRole) =>
            getNavItemsForRole(targetRole)
              .filter(
                (item) =>
                  item.path !== "/" &&
                  item.path !== "/notifications" &&
                  item.path !== "/knowledge" &&
                  item.path !== "/assistant",
              )
              .map((item) => (
                <Route
                  key={`${targetRole}-${item.id}`}
                  path={item.path}
                  element={
                    targetRole === role ? (
                      item.path === "/tickets" && role === "employee" ? (
                        <MyTicketsPage />
                      ) : item.path === "/manager/tickets" &&
                        role === "manager" ? (
                        <ManagerTicketsPage />
                      ) : item.path === "/admin/tickets" &&
                        role === "administrator" ? (
                        <AdminTicketsPage />
                      ) : item.path === "/knowledge" ? (
                        <KnowledgeBasePage />
                      ) : item.path === "/admin/knowledge" &&
                        role === "administrator" ? (
                        <AdminKnowledgePage />
                      ) : item.path === "/admin/policies" &&
                        role === "administrator" ? (
                        <AdminPoliciesPage />
                      ) : item.path === "/access-requests" &&
                        role === "employee" ? (
                        <AccessRequestsPage />
                      ) : item.path === "/manager/approvals" &&
                        role === "manager" ? (
                        <ManagerApprovalsPage />
                      ) : item.path === "/manager/requests" &&
                        role === "manager" ? (
                        <AccessRequestsPage
                          title="Team Access Requests"
                          subtitle="Track your own and direct-report enterprise access requests."
                        />
                      ) : item.path === "/manager/history" &&
                        role === "manager" ? (
                        <ManagerApprovalsPage
                          defaultStatus=""
                          title="Approval History"
                          subtitle="Review past approved, rejected, and expired approval decisions."
                        />
                      ) : item.path === "/admin/access" &&
                        role === "administrator" ? (
                        <AdminAccessPage />
                      ) : item.path === "/admin/analytics" &&
                        role === "administrator" ? (
                        <ResearchDashboardPage />
                      ) : item.path === "/admin/employees" &&
                        role === "administrator" ? (
                        <AdminEmployeesPage />
                      ) : item.path === "/admin/departments" &&
                        role === "administrator" ? (
                        <AdminDepartmentsPage />
                      ) : item.path === "/admin/agents" &&
                        role === "administrator" ? (
                        <AdminAgentsPage />
                      ) : item.path === "/admin/workflows" &&
                        role === "administrator" ? (
                        <AdminWorkflowsPage />
                      ) : item.path === "/admin/audit" &&
                        role === "administrator" ? (
                        <AdminAuditLogsPage />
                      ) : item.path === "/admin/settings" &&
                        role === "administrator" ? (
                        <AdminSettingsPage />
                      ) : (
                        <PreviewSubpage
                          title={item.label}
                          role={role}
                          phaseNote="Full backend APIs and interactive workflows for this section are scheduled in Phases 3–9"
                        />
                      )
                    ) : (
                      <AccessDeniedPage
                        requiredRoleLabel={ROLE_LABELS[targetRole]}
                      />
                    )
                  }
                />
              )),
          )}

          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Route>
    </Routes>
  );
}
