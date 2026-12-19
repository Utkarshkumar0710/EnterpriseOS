import type { ReactNode } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { AccessDeniedPage } from "@/features/auth/AccessDeniedPage";
import { useAuth } from "@/hooks/useAuth";
import {
  isPathAuthorizedForRole,
  resolveUserDashboardRole,
  sanitizeRedirectPath,
} from "@/lib/authRole";
import type { PreviewRole } from "@/types/operations";

interface ProtectedRouteProps {
  allowDuringPasswordChange?: boolean;
  allowedRoles?: PreviewRole[];
  children?: ReactNode;
}

export function ProtectedRoute({
  allowDuringPasswordChange = false,
  allowedRoles,
  children,
}: ProtectedRouteProps) {
  const { user, status } = useAuth();
  const location = useLocation();

  if (status === "unauthenticated") {
    const safeFrom = sanitizeRedirectPath(
      `${location.pathname}${location.search}`,
      "/",
    );
    return <Navigate to="/login" state={{ from: safeFrom }} replace />;
  }

  if (status === "must_change_password" && !allowDuringPasswordChange) {
    return <Navigate to="/change-password" replace />;
  }

  const activeRole = resolveUserDashboardRole(user);
  if (allowedRoles && !allowedRoles.includes(activeRole)) {
    return <AccessDeniedPage />;
  }

  if (!allowDuringPasswordChange && !isPathAuthorizedForRole(location.pathname, activeRole)) {
    return <AccessDeniedPage />;
  }

  return children ? <>{children}</> : <Outlet />;
}
