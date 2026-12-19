import { useId, useState, type FormEvent } from "react";
import { CloseIcon } from "@/components/icons";
import { ApiError } from "@/lib/apiClient";
import type {
  PolicyCategory,
  PolicyCreateRequest,
  PolicyResponse,
  PolicyUpdateRequest,
} from "@/types/knowledge";

const POLICY_CATEGORIES: Array<{ value: PolicyCategory; label: string }> = [
  { value: "security", label: "Security" },
  { value: "it", label: "IT" },
  { value: "access", label: "Access" },
  { value: "hr", label: "HR" },
  { value: "finance", label: "Finance" },
  { value: "general", label: "General" },
];

export interface PolicyFormModalProps {
  open: boolean;
  editingPolicy: PolicyResponse | null;
  submitting?: boolean;
  onClose: () => void;
  onCreate: (payload: PolicyCreateRequest) => Promise<PolicyResponse>;
  onUpdate: (
    policyId: string,
    payload: PolicyUpdateRequest,
  ) => Promise<PolicyResponse>;
}

export function PolicyFormModal({
  open,
  editingPolicy,
  submitting = false,
  onClose,
  onCreate,
  onUpdate,
}: PolicyFormModalProps) {
  const headingId = useId();
  const [code, setCode] = useState(editingPolicy?.code ?? "");
  const [title, setTitle] = useState(editingPolicy?.title ?? "");
  const [category, setCategory] = useState<PolicyCategory>(
    editingPolicy?.category ?? "security",
  );
  const [body, setBody] = useState(editingPolicy?.body ?? "");
  const [effectiveFrom, setEffectiveFrom] = useState(
    editingPolicy?.effective_from ?? "",
  );
  const [isActive, setIsActive] = useState(editingPolicy?.is_active ?? true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  if (!open) {
    return null;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) {
      return;
    }

    const trimmedTitle = title.trim();
    const trimmedBody = body.trim();
    if (!editingPolicy && code.trim().length < 2) {
      setErrorMessage("Policy code must be at least 2 characters.");
      return;
    }
    if (!trimmedTitle) {
      setErrorMessage("Policy title is required.");
      return;
    }
    if (!trimmedBody) {
      setErrorMessage("Policy body is required.");
      return;
    }

    setErrorMessage(null);
    try {
      if (editingPolicy) {
        await onUpdate(editingPolicy.id, {
          title: trimmedTitle,
          category,
          body: trimmedBody,
          is_active: isActive,
          effective_from: effectiveFrom || null,
        });
      } else {
        await onCreate({
          code: code.trim().toUpperCase(),
          title: trimmedTitle,
          category,
          body: trimmedBody,
          effective_from: effectiveFrom || null,
        });
      }
      onClose();
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Unable to save company policy.",
      );
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby={headingId}
    >
      <div className="w-full max-w-lg rounded-lg border border-borderSubtle bg-surface shadow-elevated">
        <div className="flex items-center justify-between border-b border-borderSubtle px-5 py-4">
          <div>
            <h2 id={headingId} className="text-base font-semibold text-ink">
              {editingPolicy
                ? `Edit Policy (${editingPolicy.code})`
                : "Create Company Policy"}
            </h2>
            <p className="text-xs text-inkMuted">
              {editingPolicy
                ? `Current version v${editingPolicy.version}. Content edits automatically increment version.`
                : "Publish a new governed enterprise policy."}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close policy dialog"
            className="rounded-md p-1.5 text-inkMuted hover:bg-elevated hover:text-ink"
          >
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-5">
          {errorMessage ? (
            <div
              role="alert"
              className="rounded-md border border-rose-600/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
            >
              {errorMessage}
            </div>
          ) : null}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="policy-code"
                className="block text-xs font-medium text-ink"
              >
                Policy Code
              </label>
              <input
                id="policy-code"
                type="text"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                disabled={Boolean(editingPolicy) || submitting}
                placeholder="SEC-001"
                className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink disabled:opacity-60"
              />
            </div>

            <div>
              <label
                htmlFor="policy-category"
                className="block text-xs font-medium text-ink"
              >
                Category
              </label>
              <select
                id="policy-category"
                value={category}
                onChange={(e) => setCategory(e.target.value as PolicyCategory)}
                disabled={submitting}
                className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink"
              >
                {POLICY_CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label
              htmlFor="policy-title"
              className="block text-xs font-medium text-ink"
            >
              Title
            </label>
            <input
              id="policy-title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              disabled={submitting}
              placeholder="e.g. Password & MFA Policy"
              className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink"
            />
          </div>

          <div>
            <label
              htmlFor="policy-body"
              className="block text-xs font-medium text-ink"
            >
              Policy Text
            </label>
            <textarea
              id="policy-body"
              rows={4}
              value={body}
              onChange={(e) => setBody(e.target.value)}
              disabled={submitting}
              placeholder="Full enterprise policy statement..."
              className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="policy-effective"
                className="block text-xs font-medium text-ink"
              >
                Effective Date (optional)
              </label>
              <input
                id="policy-effective"
                type="date"
                value={effectiveFrom}
                onChange={(e) => setEffectiveFrom(e.target.value)}
                disabled={submitting}
                className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink"
              />
            </div>

            {editingPolicy ? (
              <div className="flex items-end pb-2">
                <label className="inline-flex items-center gap-2 text-xs font-medium text-ink">
                  <input
                    type="checkbox"
                    checked={isActive}
                    onChange={(e) => setIsActive(e.target.checked)}
                    disabled={submitting}
                    className="h-4 w-4 rounded border-borderStrong"
                  />
                  Active policy
                </label>
              </div>
            ) : null}
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-borderSubtle pt-4">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="rounded-md border border-borderSubtle bg-elevated px-4 py-2 text-xs font-medium text-ink"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-md bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent/90 disabled:opacity-50"
            >
              {submitting
                ? "Saving..."
                : editingPolicy
                  ? "Save Changes"
                  : "Create Policy"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
