import { useState, type FormEvent } from "react";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import {
  TicketCategoryLabel,
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import { formatTicketTimestamp } from "@/lib/ticketFormatters";
import type {
  TicketCommentCreateRequest,
  TicketCommentResponse,
  TicketDetailResponse,
  TicketEventResponse,
  TicketStatusUpdateRequest,
} from "@/types/tickets";

export interface TicketDetailPanelProps {
  ticket: TicketDetailResponse | null;
  loading?: boolean;
  error?: string | null;
  mutating?: boolean;
  mutationError?: string | null;
  onAddComment: (
    ticketId: string,
    payload: TicketCommentCreateRequest,
  ) => Promise<TicketCommentResponse>;
  onUpdateStatus: (
    ticketId: string,
    payload: TicketStatusUpdateRequest,
  ) => Promise<TicketDetailResponse>;
  onRetry?: () => void;
}

function formatEventLabel(event: TicketEventResponse): string {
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
      return "Public comment added";
    case "ai_suggested":
      return "AI suggestion attached";
    default:
      return event.event_type;
  }
}

export function TicketDetailPanel({
  ticket,
  loading = false,
  error = null,
  mutating = false,
  mutationError = null,
  onAddComment,
  onUpdateStatus,
  onRetry,
}: TicketDetailPanelProps) {
  const [commentBody, setCommentBody] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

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
        description="Choose a support ticket from the list to inspect its details, comments, and timeline."
      />
    );
  }

  const publicComments = ticket.comments.filter((c) => !c.is_internal);
  const visibleEvents = ticket.events.filter(
    (ev) => !(ev.event_type === "commented" && ev.to_value === "internal"),
  );
  const canResume = ticket.status === "waiting_for_employee";
  const canClose = ticket.status === "resolved";
  const isClosed = ticket.status === "closed";

  async function handleCommentSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ticket || mutating || isClosed) {
      return;
    }
    const trimmed = commentBody.trim();
    if (!trimmed) {
      setLocalError("Comment cannot be empty.");
      return;
    }
    setLocalError(null);
    try {
      await onAddComment(ticket.id, { body: trimmed });
      setCommentBody("");
    } catch {
      // Error surfaced via mutationError
    }
  }

  return (
    <section className="space-y-5 rounded-lg border border-borderSubtle bg-surface p-5 shadow-card">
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
            Category: <TicketCategoryLabel category={ticket.category} /> ·
            Created {formatTicketTimestamp(ticket.created_at)}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {canResume ? (
            <button
              type="button"
              disabled={mutating}
              onClick={() =>
                void onUpdateStatus(ticket.id, { status: "in_progress" })
              }
              className="rounded-md bg-primary px-3 py-1.5 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              Resume &amp; Provide Info
            </button>
          ) : null}
          {canClose ? (
            <button
              type="button"
              disabled={mutating}
              onClick={() =>
                void onUpdateStatus(ticket.id, { status: "closed" })
              }
              className="rounded-md border border-teal-600/30 bg-teal-500/10 px-3 py-1.5 text-xs font-semibold text-teal-700 transition-colors hover:bg-teal-500/20 disabled:opacity-50 dark:border-teal-400/30 dark:text-teal-300"
            >
              Confirm Resolution &amp; Close
            </button>
          ) : null}
        </div>
      </div>

      {mutationError || localError ? (
        <div
          role="alert"
          className="rounded-md border border-rose-600/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:border-rose-400/30 dark:text-rose-300"
        >
          {localError ?? mutationError}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-3 rounded-md border border-borderSubtle bg-elevated/60 p-3 text-xs sm:grid-cols-2">
        <div>
          <span className="text-inkSubtle">Requester:</span>{" "}
          <span className="font-medium text-ink">
            {ticket.requester.full_name}
          </span>{" "}
          <span className="font-mono text-[11px] text-inkMuted">
            ({ticket.requester.employee_code})
          </span>
        </div>
        <div>
          <span className="text-inkSubtle">Assigned IT Admin:</span>{" "}
          <span className="font-medium text-ink">
            {ticket.assignee ? ticket.assignee.full_name : "Unassigned"}
          </span>
        </div>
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
          Comments ({publicComments.length})
        </h3>
        {publicComments.length === 0 ? (
          <p className="text-xs text-inkMuted">No public comments yet.</p>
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

        {!isClosed ? (
          <form onSubmit={handleCommentSubmit} className="space-y-2 pt-1">
            <label htmlFor="employee-comment" className="sr-only">
              Add a public comment
            </label>
            <textarea
              id="employee-comment"
              rows={2}
              value={commentBody}
              onChange={(e) => setCommentBody(e.target.value)}
              placeholder="Add a public comment for IT support..."
              disabled={mutating}
              className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-xs text-ink placeholder:text-inkSubtle focus:border-primary focus:outline-none disabled:opacity-60"
            />
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={mutating}
                className="rounded-md border border-borderStrong bg-elevated px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-surface disabled:opacity-50"
              >
                {mutating ? "Posting..." : "Post Comment"}
              </button>
            </div>
          </form>
        ) : (
          <p className="text-[11px] text-inkSubtle">
            This ticket is closed and no longer accepts comments.
          </p>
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
                  {formatEventLabel(ev)}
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
