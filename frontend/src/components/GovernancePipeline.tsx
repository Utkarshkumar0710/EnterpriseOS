import { StatusBadge } from "@/components/StatusBadge";
import type { StatusTone } from "@/types/operations";

export interface GovernanceStage {
  id: string;
  stage: string;
  component: string;
  status: string;
  tone: StatusTone;
}

export function GovernancePipeline({
  title,
  subtitle,
  stages,
}: {
  title: string;
  subtitle: string;
  stages: GovernanceStage[];
}) {
  return (
    <section className="rounded-lg border border-borderSubtle bg-surface p-4 shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borderSubtle pb-3">
        <div>
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          <p className="text-xs text-inkMuted">{subtitle}</p>
        </div>
        <span className="rounded-md border border-borderSubtle bg-elevated px-2 py-0.5 text-[11px] font-medium text-inkSubtle">
          Architecture Preview
        </span>
      </div>

      <ol className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {stages.map((stage, index) => (
          <li
            key={stage.id}
            className="flex flex-col justify-between rounded-md border border-borderSubtle bg-elevated p-3.5"
          >
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[11px] font-semibold tabular-nums text-blue-600 dark:text-blue-400">
                  0{index + 1}
                </span>
                <StatusBadge label={stage.status} tone={stage.tone} />
              </div>
              <p className="pt-0.5 text-xs font-semibold text-ink">
                {stage.stage}
              </p>
            </div>
            <p className="mt-2 text-[11px] leading-relaxed text-inkMuted">
              {stage.component}
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}
