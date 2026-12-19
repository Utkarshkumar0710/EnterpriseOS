import { EmptyState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import { ROLE_LABELS } from "@/lib/navigation";
import type { PreviewRole } from "@/types/operations";

export function PreviewSubpage({
  title,
  role,
  phaseNote,
}: {
  title: string;
  role: PreviewRole;
  phaseNote: string;
}) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            {title}
          </h1>
          <p className="text-sm text-inkMuted">
            {ROLE_LABELS[role]} navigation target — preview shell only.
          </p>
        </div>
        <StatusBadge label="Phase 1.3.1 Shell" tone="info" />
      </div>

      <EmptyState
        title={`${title} is not yet implemented`}
        description={`${phaseNote}. Use the Overview link in the sidebar to inspect the ${ROLE_LABELS[role]} dashboard preview.`}
      />
    </div>
  );
}
