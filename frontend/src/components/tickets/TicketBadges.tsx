import { StatusBadge } from "@/components/StatusBadge";
import {
  TICKET_CATEGORY_LABELS,
  TICKET_PRIORITY_META,
  TICKET_STATUS_META,
} from "@/lib/ticketFormatters";
import type {
  TicketCategory,
  TicketPriority,
  TicketStatus,
} from "@/types/tickets";

export function TicketStatusBadge({ status }: { status: TicketStatus }) {
  const meta = TICKET_STATUS_META[status];
  return <StatusBadge label={meta.label} tone={meta.tone} />;
}

export function TicketPriorityBadge({
  priority,
}: {
  priority: TicketPriority;
}) {
  const meta = TICKET_PRIORITY_META[priority];
  return (
    <StatusBadge label={meta.label} tone={meta.tone} withDot={false} />
  );
}

export function TicketCategoryLabel({
  category,
}: {
  category: TicketCategory;
}) {
  return (
    <span className="text-xs font-medium text-inkMuted">
      {TICKET_CATEGORY_LABELS[category]}
    </span>
  );
}
