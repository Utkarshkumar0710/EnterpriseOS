import { useState, type FormEvent } from "react";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import {
  TicketCategoryLabel,
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import { formatTicketTimestamp } from "@/lib/ticketFormatters";
import type {
  ItAdminUserSummary,
  TicketAssignRequest,
  TicketCommentCreateRequest,
  TicketCommentResponse,
  TicketDetailResponse,
  TicketEventResponse,
  TicketPriority,
  TicketPriorityUpdateRequest,
  TicketStatus,
  TicketStatusUpdateRequest,
} from "@/types/tickets";

export interface AdminTicketDetailPanelProps {
  ticket: TicketDetailResponse | null;
  itAdmins: ItAdminUserSummary[];
  itAdminsLoading?: boolean;
  itAdminsError?: string | null;
  loading?: boolean;
  error?: string | null;
  mutating?: boolean;
  mutationError?: string | null;
  onAssign: (
    ticketId: string,
    payload: TicketAssignRequest,
  ) => Promise<TicketDetailResponse>;
  onUpdatePriority: (
    ticketId: string,
    payload: TicketPriorityUpdateRequest,
  ) => Promise<TicketDetailResponse>;
  onUpdateStatus: (
    ticketId: string,
    payload: TicketStatusUpdateRequest,
  ) => Promise<TicketDetailResponse>;
  onAddComment: (
    ticketId: string,
    payload: TicketCommentCreateRequest,
  ) => Promise<TicketCommentResponse>;
  onRetry?: () => void;
  onBackToList?: () => void;
}

const PRIORITY_OPTIONS: Array<{ value: TicketPriority; label: string }> = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "critical", label: "Critical" },
];

const NEXT_TRANSITIONS: Record<
  TicketStatus,
  Array<{ status: TicketStatus; label: string; requiresConfirm?: boolean }>
> = {
  open: [],
  assigned: [{ status: "in_progress", label: "Start Work (In Progress)" }],
  in_progress: [
    { status: "waiting_for_employee", label: "Wait for Employee" },
    { status: "resolved", label: "Resolve Ticket", requiresConfirm: true },
  ],
  waiting_for_employee: [
    { status: "in_progress", label: "Resume Work (In Progress)" },
  ],
  resolved: [{ status: "closed", label: "Close Ticket", requiresConfirm: true }],
  closed: [],
};

function formatAdminEventLabel(event: TicketEventResponse): string {
  switch (event.event_type) {
    case "created":
      return `Ticket created (${event.to_value ?? "open"})`;
    case "status_changed":
      return `Status changed from ${event.from_value ?? "—"} to ${event.to_value ?? "—"}`;
    case "assigned":
      return `Assigned (${event.to_value ?? "IT Admin"})`;
    case "priority_changed":
      return `Priority changed from ${event.from_value ?? "—"} to ${event.to_value ?? "—"}`;
    case "commented":
      return event.to_value === "internal"
        ? "Internal note added"
        : "Public comment added";
    case "ai_suggested":
      return "AI suggestion recorded";
    default:
      return event.event_type;
  }
}

export function AdminTicketDetailPanel({
  ticket,
  itAdmins,
  itAdminsLoading = false,
  itAdminsError = null,
  loading = false,
  error = null,
  mutating = false,
  mutationError = null,
  onAssign,
  onUpdatePriority,
  onUpdateStatus,
  onAddComment,
  onRetry,
  onBackToList,
}: AdminTicketDetailPanelProps) {
  const [selectedAssigneeId, setSelectedAssigneeId] = useState("");
  const [confirmAssignOpen, setConfirmAssignOpen] = useState(false);
  const [selectedPriority, setSelectedPriority] = useState<TicketPriority | "">(
    "",
  );
  const [pendingStatusConfirm, setPendingStatusConfirm] =
    useState<TicketStatus | null>(null);
  const [commentMode, setCommentMode] = useState<"public" | "internal">(
    "public",
  );
  const [commentBody, setCommentBody] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const [statusFeedback, setStatusFeedback] = useState<string | null>(null);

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
        description="Choose a ticket from the IT Service Desk queue to assign, prioritize, transition, or add notes."
      />
    );
  }

  const isClosed = ticket.status === "closed";
  const isResolvedOrClosed =
    ticket.status === "resolved" || ticket.status === "closed";
  const effectiveAssigneeId = selectedAssigneeId || ticket.assignee?.id || "";
  const effectivePriority = (selectedPriority ||
    ticket.priority) as TicketPriority;
  const availableTransitions = NEXT_TRANSITIONS[ticket.status];

  async function handleConfirmAssign() {
    if (!ticket || !effectiveAssigneeId || mutating || isResolvedOrClosed) {
      return;
    }
    setLocalError(null);
    setStatusFeedback(null);
    try {
      await onAssign(ticket.id, { assignee_id: effectiveAssigneeId });
      setConfirmAssignOpen(false);
      setSelectedAssigneeId("");
      setStatusFeedback("Ticket assignment updated.");
    } catch {
      setConfirmAssignOpen(false);
    }
  }

  async function handlePrioritySubmit() {
    if (!ticket || mutating || isClosed) {
      return;
    }
    setLocalError(null);
    setStatusFeedback(null);
    try {
      await onUpdatePriority(ticket.id, { priority: effectivePriority });
      setSelectedPriority("");
      setStatusFeedback("Ticket priority updated.");
    } catch {
      // Surfacing via mutationError
    }
  }

  async function handleStatusTransition(nextStatus: TicketStatus) {
    if (!ticket || mutating) {
      return;
    }
    setLocalError(null);
    setStatusFeedback(null);
    try {
      await onUpdateStatus(ticket.id, { status: nextStatus });
      setPendingStatusConfirm(null);
      setStatusFeedback(`Ticket status updated to ${nextStatus}.`);
    } catch {
      setPendingStatusConfirm(null);
    }
  }

  async function handleCommentSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ticket || mutating || isClosed) {
      return;
    }
    const trimmed = commentBody.trim();
    if (!trimmed) {
      setLocalError("Comment body cannot be empty.");
      return;
    }
    setLocalError(null);
    setStatusFeedback(null);
    try {
      await onAddComment(ticket.id, {
        body: trimmed,
        is_internal: commentMode === "internal",
      });
      setCommentBody("");
      setStatusFeedback(
        commentMode === "internal"
          ? "Internal note saved."
          : "Public comment posted.",
      );
    } catch {
      // Surfacing via mutationError
    }
  }

  return (
    <section
      aria-label="Administrator ticket management panel"
      className="space-y-5 rounded-lg border border-borderSubtle bg-surface p-5 shadow-card"
    >
      {onBackToList ? (
        <div className="xl:hidden">
          <button
            type="button"
            onClick={onBackToList}
            className="rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong"
          >
            Back to ticket queue
          </button>
        </div>
      ) : null}

      <div className="space-y-1 border-b border-borderSubtle pb-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs font-semibold text-blue-600 dark:text-blue-400">
            TKT-{ticket.ticket_number}
          </span>
          <TicketStatusBadge status={ticket.status} />
          <TicketPriorityBadge priority={ticket.priority} />
        </div>
        <h2 className="text-base font-semibold text-ink">{ticket.title}</h2>
        <p className="text-xs text-inkMuted">
          Category: <TicketCategoryLabel category={ticket.category} /> · Source:{" "}
          <span className="font-mono">{ticket.source}</span>
        </p>
      </div>

      {mutationError || localError ? (
        <div
          role="alert"
          className="rounded-md border border-rose-600/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:border-rose-400/30 dark:text-rose-300"
        >
          {localError ?? mutationError}
        </div>
      ) : null}

      {statusFeedback ? (
        <div
          role="status"
          className="rounded-md border border-teal-600/30 bg-teal-500/10 px-3 py-2 text-xs text-teal-700 dark:border-teal-400/30 dark:text-teal-300"
        >
          {statusFeedback}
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

      {ticket.ai_suggestion ? (
        <div className="rounded-md border border-blue-600/25 bg-blue-500/10 p-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-semibold text-blue-700 dark:text-blue-300">
              AI Triage Suggestion
            </h3>
            <StatusBadge label="Advisory" tone="info" withDot={false} />
          </div>
          <p className="mt-1 whitespace-pre-wrap text-xs text-ink">
            {ticket.ai_suggestion}
          </p>
        </div>
      ) : null}

      <div className="space-y-4 rounded-md border border-borderSubtle bg-elevated/40 p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-inkSubtle">
          IT Administration Controls
        </h3>

        <div className="space-y-2">
          <label
            htmlFor="admin-ticket-assignee"
            className="block text-xs font-medium text-ink"
          >
            Assign to Active IT Administrator
          </label>
          {itAdminsError ? (
            <p className="text-xs text-rose-600 dark:text-rose-400">
              {itAdminsError}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <select
              id="admin-ticket-assignee"
              value={effectiveAssigneeId}
              onChange={(e) => {
                setSelectedAssigneeId(e.target.value);
                setConfirmAssignOpen(false);
              }}
              disabled={mutating || isResolvedOrClosed || itAdminsLoading}
              className="min-w-0 flex-1 rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs text-ink focus:border-primary focus:outline-none disabled:opacity-60"
            >
              <option value="">
                {itAdminsLoading
                  ? "Loading active IT Administrators..."
                  : "Select an active IT Administrator"}
              </option>
              {itAdmins.map((admin) => (
                <option key={admin.id} value={admin.id}>
                  {admin.full_name} ({admin.employee_code})
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={
                mutating ||
                isResolvedOrClosed ||
                !effectiveAssigneeId ||
                effectiveAssigneeId === ticket.assignee?.id
              }
              onClick={() => setConfirmAssignOpen(true)}
              className="rounded-md bg-primary px-3 py-1.5 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Assign Ticket
            </button>
          </div>
          {confirmAssignOpen ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-600/30 bg-amber-500/10 p-2.5 text-xs">
              <span className="text-amber-800 dark:text-amber-200">
                Confirm ticket assignment to selected IT Administrator?
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={mutating}
                  onClick={() => setConfirmAssignOpen(false)}
                  className="rounded border border-borderSubtle bg-surface px-2.5 py-1 text-xs text-ink"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={mutating}
                  onClick={() => void handleConfirmAssign()}
                  className="rounded bg-primary px-2.5 py-1 text-xs font-semibold text-white disabled:opacity-50"
                >
                  Confirm Assign
                </button>
              </div>
            </div>
          ) : null}
        </div>

        <div className="space-y-2">
          <label
            htmlFor="admin-ticket-priority"
            className="block text-xs font-medium text-ink"
          >
            Priority
          </label>
          <div className="flex flex-wrap gap-2">
            <select
              id="admin-ticket-priority"
              value={effectivePriority}
              onChange={(e) =>
                setSelectedPriority(e.target.value as TicketPriority)
              }
              disabled={mutating || isClosed}
              className="min-w-0 flex-1 rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs text-ink focus:border-primary focus:outline-none disabled:opacity-60"
            >
              {PRIORITY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={
                mutating || isClosed || effectivePriority === ticket.priority
              }
              onClick={() => void handlePrioritySubmit()}
              className="rounded-md border border-borderStrong bg-surface px-3 py-1.5 text-xs font-semibold text-ink transition-colors hover:bg-elevated disabled:cursor-not-allowed disabled:opacity-50"
            >
              Update Priority
            </button>
          </div>
        </div>

        <div className="space-y-2">
          <span className="block text-xs font-medium text-ink">
            Lifecycle Transitions
          </span>
          {ticket.status === "open" ? (
            <p className="text-xs text-inkMuted">
              Assign this ticket to an active IT Administrator to move it to{" "}
              <span className="font-mono">assigned</span>.
            </p>
          ) : ticket.status === "closed" ? (
            <p className="text-xs text-inkMuted">
              Closed tickets are terminal and cannot transition further.
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {availableTransitions.map((item) => (
                <button
                  key={item.status}
                  type="button"
                  disabled={mutating}
                  onClick={() => {
                    if (item.requiresConfirm) {
                      setPendingStatusConfirm(item.status);
                    } else {
                      void handleStatusTransition(item.status);
                    }
                  }}
                  className="rounded-md border border-blue-600/30 bg-blue-500/10 px-3 py-1.5 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-500/20 disabled:opacity-50 dark:border-blue-400/30 dark:text-blue-300"
                >
                  {item.label}
                </button>
              ))}
            </div>
          )}

          {pendingStatusConfirm ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-600/30 bg-amber-500/10 p-2.5 text-xs">
              <span className="text-amber-800 dark:text-amber-200">
                Confirm changing status to{" "}
                <span className="font-mono font-semibold">
                  {pendingStatusConfirm}
                </span>
                ?
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={mutating}
                  onClick={() => setPendingStatusConfirm(null)}
                  className="rounded border border-borderSubtle bg-surface px-2.5 py-1 text-xs text-ink"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={mutating}
                  onClick={() =>
                    void handleStatusTransition(pendingStatusConfirm)
                  }
                  className="rounded bg-primary px-2.5 py-1 text-xs font-semibold text-white disabled:opacity-50"
                >
                  Confirm
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </div>

      <div className="space-y-3 border-t border-borderSubtle pt-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-inkSubtle">
          Comments &amp; Internal Notes ({ticket.comments.length})
        </h3>
        {ticket.comments.length === 0 ? (
          <p className="text-xs text-inkMuted">No comments recorded yet.</p>
        ) : (
          <ul className="space-y-2.5">
            {ticket.comments.map((comment) => (
              <li
                key={comment.id}
                className={`rounded-md border p-3 ${
                  comment.is_internal
                    ? "border-amber-600/35 bg-amber-500/10 dark:border-amber-400/35"
                    : "border-borderSubtle bg-elevated/50"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-ink">
                      {comment.author.full_name}
                    </span>
                    {comment.is_internal ? (
                      <StatusBadge
                        label="Internal Note"
                        tone="warning"
                        withDot={false}
                      />
                    ) : (
                      <StatusBadge
                        label="Public"
                        tone="neutral"
                        withDot={false}
                      />
                    )}
                  </div>
                  <span className="text-inkSubtle">
                    {formatTicketTimestamp(comment.created_at)}
                  </span>
                </div>
                <p className="mt-1 whitespace-pre-wrap text-xs text-ink">
                  {comment.body}
                </p>
              </li>
            ))}
          </ul>
        )}

        {!isClosed ? (
          <form onSubmit={handleCommentSubmit} className="space-y-2.5 pt-1">
            <div
              className="flex flex-wrap gap-2"
              role="group"
              aria-label="Comment visibility mode"
            >
              <button
                type="button"
                onClick={() => setCommentMode("public")}
                className={`rounded-md border px-3 py-1 text-xs font-medium transition-colors ${
                  commentMode === "public"
                    ? "border-blue-600/35 bg-blue-500/10 text-blue-600 dark:border-blue-400/35 dark:text-blue-400"
                    : "border-borderSubtle bg-elevated text-inkMuted hover:text-ink"
                }`}
              >
                Public Comment
              </button>
              <button
                type="button"
                onClick={() => setCommentMode("internal")}
                className={`rounded-md border px-3 py-1 text-xs font-medium transition-colors ${
                  commentMode === "internal"
                    ? "border-amber-600/40 bg-amber-500/15 text-amber-800 dark:border-amber-400/40 dark:text-amber-300"
                    : "border-borderSubtle bg-elevated text-inkMuted hover:text-ink"
                }`}
              >
                Internal Note
              </button>
            </div>

            {commentMode === "internal" ? (
              <div
                role="note"
                className="rounded-md border border-amber-600/35 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:border-amber-400/35 dark:text-amber-200"
              >
                Internal notes are visible only to authorized IT Administrators.
                Employees and Managers cannot see them.
              </div>
            ) : null}

            <label htmlFor="admin-ticket-comment" className="sr-only">
              {commentMode === "internal"
                ? "Internal IT note"
                : "Public comment"}
            </label>
            <textarea
              id="admin-ticket-comment"
              rows={3}
              value={commentBody}
              onChange={(e) => setCommentBody(e.target.value)}
              placeholder={
                commentMode === "internal"
                  ? "Write an internal IT-only diagnostic note..."
                  : "Write a public response visible to the requester..."
              }
              disabled={mutating}
              className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-xs text-ink placeholder:text-inkSubtle focus:border-primary focus:outline-none disabled:opacity-60"
            />
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={mutating}
                className={`rounded-md px-3.5 py-1.5 text-xs font-semibold transition-opacity disabled:cursor-not-allowed disabled:opacity-50 ${
                  commentMode === "internal"
                    ? "border border-amber-600/40 bg-amber-500/20 text-amber-900 dark:text-amber-200"
                    : "bg-primary text-white hover:opacity-90"
                }`}
              >
                {mutating
                  ? "Submitting..."
                  : commentMode === "internal"
                    ? "Post Internal Note"
                    : "Post Public Comment"}
              </button>
            </div>
          </form>
        ) : (
          <p className="text-[11px] text-inkSubtle">
            This ticket is closed and no longer accepts comments or notes.
          </p>
        )}
      </div>

      <div className="space-y-2.5 border-t border-borderSubtle pt-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-inkSubtle">
          Event Timeline
        </h3>
        {ticket.events.length === 0 ? (
          <p className="text-xs text-inkMuted">No timeline events recorded.</p>
        ) : (
          <ol className="space-y-2">
            {ticket.events.map((ev) => (
              <li
                key={ev.id}
                className="flex flex-wrap items-center justify-between gap-2 text-xs"
              >
                <span className="text-ink">
                  {formatAdminEventLabel(ev)}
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
