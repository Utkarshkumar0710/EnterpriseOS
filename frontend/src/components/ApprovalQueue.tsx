import { StatusBadge } from "@/components/StatusBadge";
import type { ApprovalItem } from "@/types/operations";

export function ApprovalQueue({
  title,
  items,
}: {
  title: string;
  items: ApprovalItem[];
}) {
  return (
    <section className="rounded-lg border border-borderSubtle bg-surface shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borderSubtle px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          <p className="text-xs text-inkMuted">
            Human approval actions are preview-only until Phase 7 backend
            integration.
          </p>
        </div>
        <StatusBadge label={`${items.length} Pending`} tone="warning" />
      </div>

      <div className="divide-y divide-borderSubtle">
        {items.map((item) => (
          <div
            key={item.id}
            className="flex flex-col gap-3 p-4 lg:flex-row lg:items-center lg:justify-between"
          >
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="whitespace-nowrap font-mono text-xs font-semibold text-blue-600 dark:text-blue-400">
                  {item.requestNumber}
                </span>
                <span className="text-sm font-medium text-ink">
                  {item.resource}
                </span>
                <StatusBadge
                  label={item.accessLevel}
                  tone="info"
                  withDot={false}
                />
                <StatusBadge label={item.policyCheck} tone="success" />
              </div>
              <p className="text-xs text-inkMuted tabular-nums">
                Requester:{" "}
                <span className="font-medium text-ink">{item.requester}</span> (
                {item.department}) · Expires in {item.expiresIn}
              </p>
              <p className="text-xs text-inkSubtle">{item.justification}</p>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                disabled
                title="Preview only — backend approval engine implemented in Phase 7"
                className="cursor-not-allowed rounded-md border border-teal-600/25 bg-teal-500/10 px-3 py-1.5 text-xs font-medium text-teal-700 opacity-70 dark:border-teal-400/25 dark:text-teal-300"
              >
                Approve (Preview)
              </button>
              <button
                type="button"
                disabled
                title="Preview only — backend approval engine implemented in Phase 7"
                className="cursor-not-allowed rounded-md border border-rose-600/25 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-700 opacity-70 dark:border-rose-400/25 dark:text-rose-300"
              >
                Reject (Preview)
              </button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
