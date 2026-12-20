import type { StatusTone } from "@/types/operations";
import type {
  TicketCategory,
  TicketPriority,
  TicketStatus,
} from "@/types/tickets";

export const TICKET_STATUS_META: Record<
  TicketStatus,
  { label: string; tone: StatusTone }
> = {
  open: { label: "Open", tone: "info" },
  assigned: { label: "Assigned", tone: "info" },
  in_progress: { label: "In Progress", tone: "warning" },
  waiting_for_employee: { label: "Waiting for Employee", tone: "warning" },
  resolved: { label: "Resolved", tone: "success" },
  closed: { label: "Closed", tone: "neutral" },
};

export const TICKET_PRIORITY_META: Record<
  TicketPriority,
  { label: string; tone: StatusTone }
> = {
  low: { label: "Low", tone: "neutral" },
  medium: { label: "Medium", tone: "info" },
  high: { label: "High", tone: "warning" },
  critical: { label: "Critical", tone: "danger" },
};

export const TICKET_CATEGORY_LABELS: Record<TicketCategory, string> = {
  hardware: "Hardware",
  software: "Software",
  network: "Network",
  account_access: "Account Access",
  email: "Email",
  other: "Other",
};

export function formatTicketTimestamp(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function generateIdempotencyKey(): string {
  if (
    typeof globalThis.crypto !== "undefined" &&
    typeof globalThis.crypto.randomUUID === "function"
  ) {
    return `tkt-${globalThis.crypto.randomUUID()}`;
  }
  return `tkt-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function validateTicketDraft(draft: {
  title: string;
  description: string;
}): string | null {
  const trimmedTitle = draft.title.trim();
  if (trimmedTitle.length < 5 || trimmedTitle.length > 200) {
    return "Title must be between 5 and 200 characters.";
  }
  const trimmedDesc = draft.description.trim();
  if (trimmedDesc.length < 10 || trimmedDesc.length > 10000) {
    return "Description must be between 10 and 10,000 characters.";
  }
  return null;
}
