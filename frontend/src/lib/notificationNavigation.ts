import type { NotificationResponse } from "@/types/notifications";
import type { PreviewRole } from "@/types/operations";

const ROLE_TICKET_PATHS: Record<PreviewRole, string> = {
  employee: "/tickets",
  manager: "/manager/tickets",
  administrator: "/admin/tickets",
};

export function resolveNotificationTargetPath(
  notification: Pick<NotificationResponse, "resource_type" | "resource_id">,
  role: PreviewRole,
): string | null {
  if (
    notification.resource_type !== "ticket" ||
    typeof notification.resource_id !== "string" ||
    notification.resource_id.trim().length === 0
  ) {
    return null;
  }
  return ROLE_TICKET_PATHS[role] ?? null;
}
