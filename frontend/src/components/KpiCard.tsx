import { StatusBadge } from "@/components/StatusBadge";
import type { KpiMetric } from "@/types/operations";

export function KpiCard({ metric }: { metric: KpiMetric }) {
  return (
    <article className="rounded-lg border border-borderSubtle bg-surface p-4 shadow-card transition-colors hover:border-borderStrong">
      <div className="flex items-start justify-between gap-2">
        <p className="text-[11px] font-medium uppercase tracking-wider text-inkSubtle">
          {metric.label}
        </p>
        {metric.trend ? (
          <StatusBadge
            label={metric.trend}
            tone={metric.tone ?? "neutral"}
            withDot={false}
          />
        ) : null}
      </div>
      <p className="mt-2.5 font-mono text-2xl font-semibold tracking-tight tabular-nums text-ink">
        {metric.value}
      </p>
      <p className="mt-1 text-xs text-inkMuted">{metric.helper}</p>
    </article>
  );
}
