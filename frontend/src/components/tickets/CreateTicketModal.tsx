import { useEffect, useId, useState, type FormEvent } from "react";
import { CloseIcon } from "@/components/icons";
import {
  generateIdempotencyKey,
  TICKET_CATEGORY_LABELS,
  validateTicketDraft,
} from "@/lib/ticketFormatters";
import type {
  TicketCategory,
  TicketCreateRequest,
  TicketDetailResponse,
  TicketPriority,
} from "@/types/tickets";

export interface CreateTicketModalProps {
  open: boolean;
  submitting?: boolean;
  onClose: () => void;
  onSubmit: (payload: TicketCreateRequest) => Promise<TicketDetailResponse>;
}

const CATEGORIES: TicketCategory[] = [
  "hardware",
  "software",
  "network",
  "account_access",
  "email",
  "other",
];

const PRIORITIES: Array<{ value: TicketPriority; label: string }> = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "critical", label: "Critical" },
];

export function CreateTicketModal({
  open,
  submitting = false,
  onClose,
  onSubmit,
}: CreateTicketModalProps) {
  const headingId = useId();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState<TicketCategory>("software");
  const [priority, setPriority] = useState<TicketPriority>("medium");
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() =>
    generateIdempotencyKey(),
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !submitting) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, submitting, onClose]);

  if (!open) {
    return null;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) {
      return;
    }

    const validationError = validateTicketDraft({ title, description });
    if (validationError) {
      setErrorMessage(validationError);
      return;
    }

    setErrorMessage(null);
    try {
      await onSubmit({
        title: title.trim(),
        description: description.trim(),
        category,
        priority,
        source: "web",
        idempotency_key: idempotencyKey,
      });
      setTitle("");
      setDescription("");
      setCategory("software");
      setPriority("medium");
      setIdempotencyKey(generateIdempotencyKey());
      onClose();
    } catch (err: unknown) {
      setErrorMessage(
        err instanceof Error && err.message.trim().length > 0
          ? err.message
          : "Unable to submit support ticket. Please try again.",
      );
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby={headingId}
    >
      <div className="w-full max-w-lg rounded-lg border border-borderStrong bg-surface shadow-popover">
        <div className="flex items-center justify-between border-b border-borderSubtle px-5 py-4">
          <div>
            <h2 id={headingId} className="text-base font-semibold text-ink">
              New IT Support Ticket
            </h2>
            <p className="text-xs text-inkMuted">
              Submit a request to the Enterprise IT Service Desk.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close modal"
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-borderSubtle bg-elevated text-inkMuted transition-colors hover:border-borderStrong hover:text-ink disabled:opacity-50"
          >
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-4">
          {errorMessage ? (
            <div
              role="alert"
              className="rounded-md border border-rose-600/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:border-rose-400/30 dark:text-rose-300"
            >
              {errorMessage}
            </div>
          ) : null}

          <div>
            <label
              htmlFor="ticket-title"
              className="block text-xs font-medium text-ink"
            >
              Title
            </label>
            <input
              id="ticket-title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Corporate VPN disconnects after sleep"
              minLength={5}
              maxLength={200}
              required
              disabled={submitting}
              className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink placeholder:text-inkSubtle focus:border-primary focus:outline-none disabled:opacity-60"
            />
            <p className="mt-1 text-[11px] text-inkSubtle">
              5–200 characters.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="ticket-category"
                className="block text-xs font-medium text-ink"
              >
                Category
              </label>
              <select
                id="ticket-category"
                value={category}
                onChange={(e) =>
                  setCategory(e.target.value as TicketCategory)
                }
                disabled={submitting}
                className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink focus:border-primary focus:outline-none disabled:opacity-60"
              >
                {CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {TICKET_CATEGORY_LABELS[cat]}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="ticket-priority"
                className="block text-xs font-medium text-ink"
              >
                Priority
              </label>
              <select
                id="ticket-priority"
                value={priority}
                onChange={(e) =>
                  setPriority(e.target.value as TicketPriority)
                }
                disabled={submitting}
                className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink focus:border-primary focus:outline-none disabled:opacity-60"
              >
                {PRIORITIES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label
              htmlFor="ticket-description"
              className="block text-xs font-medium text-ink"
            >
              Description
            </label>
            <textarea
              id="ticket-description"
              rows={4}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe the issue, affected system, and any troubleshooting steps already tried..."
              minLength={10}
              maxLength={10000}
              required
              disabled={submitting}
              className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink placeholder:text-inkSubtle focus:border-primary focus:outline-none disabled:opacity-60"
            />
            <p className="mt-1 text-[11px] text-inkSubtle">
              Minimum 10 characters.
            </p>
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-borderSubtle pt-3">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="rounded-md border border-borderSubtle bg-elevated px-3.5 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-md bg-primary px-4 py-1.5 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? "Submitting..." : "Submit Ticket"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
