import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import {
  TicketCategoryLabel,
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import { formatTicketTimestamp } from "@/lib/ticketFormatters";
import type {
  TicketDetailResponse,
  TicketEventResponse,
} from "@/types/tickets";

export interface ManagerTicketDetailPanelProps {
  ticket: TicketDetailResponse | null;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  onBackToList?: () => void;
}

function formatManagerEventLabel(event: TicketEventResponse): string {
  switch (event.event_type) {
    case "created":
      return `Ticket created (${event.to_value ?? "open"})`;
    case "status_changed":
      return `Status changed from ${event.from_value ?? "—"} to ${event.to_value ?? "—"}`;
    case "assigned":
      return "Ticket assigned to IT support";
    case "priority_changed":
      return `Priority changed from ${event.from_value ?? "—"} to ${event.to_value ?? "—"}`;
    case "commented":
      return "Comment activity recorded";
    case "ai_suggested":
      return "AI suggestion attached";
    default:
      return event.event_type;
  }
}

export function ManagerTicketDetailPanel({
  ticket,
  loading = false,
  error = null,
  onRetry,
  onBackToList,
}: ManagerTicketDetailPanelProps) {
  if (loading) {
    return <LoadingState label="Loading ticket details..." />;
  }

  if (error) {
    return (
      <ErrorState
        title="Unable to load ticket"
        message={error}
        onRetry={onRetry}
      />
    );
  }

  if (!ticket) {
    return (
      <EmptyState
        title="Select a ticket"
        description="Choose a team support ticket from the list to inspect its read-only details, public comments, and timeline."
      />
    );
  }

  const publicComments = ticket.comments.filter((c) => c.is_internal === false);
  const visibleEvents = ticket.events.filter(
    (ev) => !(ev.event_type === "commented" && ev.to_value === "internal"),
  );

  return (
    <section
      aria-label="Read-only ticket details"
      className="space-y-5 rounded-lg border border-borderSubtle bg-surface p-5 shadow-card"
    >
      {onBackToList ? (
        <div className="xl:hidden">
          <button
            type="button"
            onClick={onBackToList}
            className="rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong"
          >
            Back to ticket list
          </button>
        </div>
      ) : null}

      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-borderSubtle pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-semibold text-blue-600 dark:text-blue-400">
              TKT-{ticket.ticket_number}
            </span>
            <TicketStatusBadge status={ticket.status} />
            <TicketPriorityBadge priority={ticket.priority} />
          </div>
          <h2 className="text-base font-semibold text-ink">{ticket.title}</h2>
          <p className="text-xs text-inkMuted">
            Category: <TicketCategoryLabel category={ticket.category} /> · Read-only
            manager view
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 rounded-md border border-borderSubtle bg-elevated/60 p-3 text-xs sm:grid-cols-2">
        <div>
          <span className="text-inkSubtle">Requester:</span>{" "}
          <span className="font-medium text-ink">
            {ticket.requester.full_name}
          </span>{" "}
          <span className="font-mono text-[11px] text-inkMuted">
            ({ticket.requester.employee_code})
          </span>
          <p className="mt-0.5 truncate font-mono text-[11px] text-inkMuted">
            {ticket.requester.email}
          </p>
        </div>

        <div>
          <span className="text-inkSubtle">Assignee:</span>{" "}
          <span className="font-medium text-ink">
            {ticket.assignee
              ? `${ticket.assignee.full_name} (${ticket.assignee.employee_code})`
              : "Unassigned"}
          </span>
        </div>

        <div>
          <span className="text-inkSubtle">Created:</span>{" "}
          <span className="text-ink">
            {formatTicketTimestamp(ticket.created_at)}
          </span>
        </div>
        <div>
          <span className="text-inkSubtle">Updated:</span>{" "}
          <span className="text-ink">
            {formatTicketTimestamp(ticket.updated_at)}
          </span>
        </div>
        {ticket.resolved_at ? (
          <div>
            <span className="text-inkSubtle">Resolved:</span>{" "}
            <span className="text-ink">
              {formatTicketTimestamp(ticket.resolved_at)}
            </span>
          </div>
        ) : null}
        {ticket.closed_at ? (
          <div>
            <span className="text-inkSubtle">Closed:</span>{" "}
            <span className="text-ink">
              {formatTicketTimestamp(ticket.closed_at)}
            </span>
          </div>
        ) : null}
      </div>

      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wider text-inkSubtle">
          Description
        </h3>
        <p className="mt-1.5 whitespace-pre-wrap text-sm text-ink">
          {ticket.description}
        </p>
      </div>

      <div className="space-y-3 border-t border-borderSubtle pt-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-inkSubtle">
          Public Comments ({publicComments.length})
        </h3>
        {publicComments.length === 0 ? (
          <p className="text-xs text-inkMuted">No public comments recorded.</p>
        ) : (
          <ul className="space-y-2.5">
            {publicComments.map((comment) => (
              <li
                key={comment.id}
                className="rounded-md border border-borderSubtle bg-elevated/50 p-3"
              >
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="font-semibold text-ink">
                    {comment.author.full_name}
                  </span>
                  <span className="text-inkSubtle">
                    {formatTicketTimestamp(comment.created_at)}
                  </span>
                </div>
                <p className="mt-1 whitespace-pre-wrap text-xs text-inkMuted">
                  {comment.body}
                </p>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="space-y-2.5 border-t border-borderSubtle pt-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-inkSubtle">
          Event Timeline
        </h3>
        {visibleEvents.length === 0 ? (
          <p className="text-xs text-inkMuted">No timeline events recorded.</p>
        ) : (
          <ol className="space-y-2">
            {visibleEvents.map((ev) => (
              <li
                key={ev.id}
                className="flex flex-wrap items-center justify-between gap-2 text-xs"
              >
                <span className="text-ink">
                  {formatManagerEventLabel(ev)}
                  {ev.actor ? (
                    <span className="text-inkSubtle">
                      {" "}
                      · {ev.actor.full_name}
                    </span>
                  ) : null}
                </span>
                <span className="text-[11px] text-inkSubtle">
                  {formatTicketTimestamp(ev.created_at)}
                </span>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
