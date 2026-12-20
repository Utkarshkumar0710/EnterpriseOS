import type { AuthenticatedUser } from "@/types/auth";
import type { PreviewRole } from "@/types/operations";

function mapBackendRoleName(name: string): PreviewRole | null {
  switch (name) {
    case "admin":
      return "administrator";
    case "manager":
      return "manager";
    case "employee":
      return "employee";
    default:
      return null;
  }
}

/**
 * Deterministic role mapping for UI navigation:
 * 1. Prefer the user's backend primary role (`is_primary === true`).
 * 2. Fallback to highest-precedence assigned role (`admin` > `manager` > `employee`).
 */
export function resolveUserDashboardRole(
  user: AuthenticatedUser | null,
): PreviewRole {
  if (!user || user.roles.length === 0) {
    return "employee";
  }

  const primary = user.roles.find((r) => r.is_primary);
  if (primary) {
    const mapped = mapBackendRoleName(primary.name);
    if (mapped) {
      return mapped;
    }
  }

  const roleNames = new Set(user.roles.map((r) => r.name));
  if (roleNames.has("admin")) {
    return "administrator";
  }
  if (roleNames.has("manager")) {
    return "manager";
  }
  return "employee";
}

/**
 * Prevent open redirects by allowing only relative internal paths starting with a single `/`.
 */
export function sanitizeRedirectPath(
  candidate: string | undefined,
  fallback = "/",
): string {
  if (!candidate) {
    return fallback;
  }
  const trimmed = candidate.trim();
  if (
    !trimmed.startsWith("/") ||
    trimmed.startsWith("//") ||
    trimmed.startsWith("/\\") ||
    trimmed.includes("://")
  ) {
    return fallback;
  }
  if (trimmed === "/login" || trimmed === "/change-password") {
    return fallback;
  }
  return trimmed;
}

export function isPathAuthorizedForRole(
  pathname: string,
  role: PreviewRole,
): boolean {
  if (pathname.startsWith("/admin")) {
    return role === "administrator";
  }
  if (pathname.startsWith("/manager")) {
    return role === "manager";
  }
  if (pathname.startsWith("/employee")) {
    return role === "employee";
  }
  return true;
}
