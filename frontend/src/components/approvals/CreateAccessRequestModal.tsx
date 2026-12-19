import { useState, type FormEvent } from "react";
import { ErrorState } from "@/components/StateViews";
import { formatApprovalApiError } from "@/hooks/useApprovals";
import type {
  AccessRequestCreateInput,
  AccessRequestResponse,
  RequestableResource,
} from "@/types/approvals";

interface CreateAccessRequestModalProps {
  isOpen: boolean;
  resources: RequestableResource[];
  isSubmitting: boolean;
  onClose: () => void;
  onSubmit: (
    payload: Omit<AccessRequestCreateInput, "idempotency_key">,
  ) => Promise<AccessRequestResponse | null>;
}

export function CreateAccessRequestModal({
  isOpen,
  resources,
  isSubmitting,
  onClose,
  onSubmit,
}: CreateAccessRequestModalProps) {
  const [selectedResourceId, setSelectedResourceId] = useState(
    resources[0]?.resource_id ?? "",
  );
  const [selectedLevel, setSelectedLevel] = useState(
    resources[0]?.allowed_access_levels[0] ?? "",
  );
  const [justification, setJustification] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  if (!isOpen) {
    return null;
  }

  const activeResource =
    resources.find((r) => r.resource_id === selectedResourceId) ??
    resources[0] ??
    null;
  const effectiveResourceId = activeResource?.resource_id ?? "";
  const allowedLevels = activeResource?.allowed_access_levels ?? [];
  const effectiveLevel = allowedLevels.includes(selectedLevel)
    ? selectedLevel
    : (allowedLevels[0] ?? "");

  function handleResourceChange(nextResourceId: string) {
    setSelectedResourceId(nextResourceId);
    const nextRes = resources.find((r) => r.resource_id === nextResourceId);
    setSelectedLevel(nextRes?.allowed_access_levels[0] ?? "");
    setFormError(null);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }
    const trimmed = justification.trim();
    if (!effectiveResourceId || !effectiveLevel) {
      setFormError("Please select a valid resource and access level.");
      return;
    }
    if (trimmed.length < 10) {
      setFormError(
        "Business justification must be at least 10 characters.",
      );
      return;
    }

    setFormError(null);
    try {
      const created = await onSubmit({
        resource_id: effectiveResourceId,
        requested_access_level: effectiveLevel,
        justification: trimmed,
      });
      if (created) {
        setJustification("");
        onClose();
      }
    } catch (err) {
      setFormError(formatApprovalApiError(err).message);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-access-request-title"
    >
      <div className="w-full max-w-lg rounded-xl border border-borderSubtle bg-surface p-5 shadow-card">
        <div className="flex items-start justify-between gap-3 border-b border-borderSubtle pb-3">
          <div>
            <h2
              id="create-access-request-title"
              className="text-base font-semibold text-ink"
            >
              Request Enterprise Access
            </h2>
            <p className="mt-0.5 text-xs text-inkMuted">
              Requests start as pending and require human approval before any
              access is granted.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            className="rounded-md border border-borderSubtle px-2.5 py-1 text-xs text-inkMuted hover:bg-elevated hover:text-ink disabled:opacity-50"
          >
            Close
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
          {formError ? (
            <ErrorState title="Unable to submit request" message={formError} />
          ) : null}

          <div>
            <label
              htmlFor="access-resource-select"
              className="block text-xs font-medium text-ink"
            >
              Enterprise Resource
            </label>
            <select
              id="access-resource-select"
              value={effectiveResourceId}
              onChange={(e) => handleResourceChange(e.target.value)}
              disabled={isSubmitting || resources.length === 0}
              className="mt-1 w-full rounded-lg border border-borderStrong bg-canvas px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            >
              {resources.map((res) => (
                <option key={res.resource_id} value={res.resource_id}>
                  {res.name} ({res.category})
                </option>
              ))}
            </select>
            {activeResource ? (
              <p className="mt-1 text-xs text-inkMuted">
                {activeResource.description}
              </p>
            ) : null}
          </div>

          <div>
            <label
              htmlFor="access-level-select"
              className="block text-xs font-medium text-ink"
            >
              Requested Access Level
            </label>
            <select
              id="access-level-select"
              value={effectiveLevel}
              onChange={(e) => setSelectedLevel(e.target.value)}
              disabled={isSubmitting || allowedLevels.length === 0}
              className="mt-1 w-full rounded-lg border border-borderStrong bg-canvas px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            >
              {allowedLevels.map((lvl) => (
                <option key={lvl} value={lvl}>
                  {lvl}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="access-justification-input"
              className="block text-xs font-medium text-ink"
            >
              Business Justification
            </label>
            <textarea
              id="access-justification-input"
              rows={3}
              maxLength={2000}
              value={justification}
              onChange={(e) => setJustification(e.target.value)}
              disabled={isSubmitting}
              placeholder="Explain why you need this access (minimum 10 characters)..."
              className="mt-1 w-full rounded-lg border border-borderStrong bg-canvas px-3 py-2 text-sm text-ink placeholder:text-inkSubtle focus:border-accent focus:outline-none"
            />
          </div>

          <div className="flex justify-end gap-2 border-t border-borderSubtle pt-3">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="rounded-lg border border-borderStrong bg-surface px-3.5 py-1.5 text-xs font-medium text-ink hover:bg-elevated disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting || resources.length === 0}
              className="rounded-lg bg-accent px-4 py-1.5 text-xs font-semibold text-white hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isSubmitting ? "Submitting..." : "Submit Request"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
