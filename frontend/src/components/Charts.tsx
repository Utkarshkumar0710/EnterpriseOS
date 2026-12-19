import { useState } from "react";

export interface DailyWorkflowPoint {
  day: string;
  completed: number;
  pending: number;
  denied: number;
}

export function WorkflowVolumeChart({
  title,
  subtitle,
  data,
}: {
  title: string;
  subtitle: string;
  data: DailyWorkflowPoint[];
}) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  const maxTotal = Math.max(
    1,
    ...data.map((d) => d.completed + d.pending + d.denied),
  );
  const activePoint = hoveredIndex !== null ? data[hoveredIndex] : null;

  return (
    <section className="rounded-lg border border-borderSubtle bg-surface p-4 shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-borderSubtle pb-3">
        <div>
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          <p className="text-xs text-inkMuted">{subtitle}</p>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-inkMuted">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-sm bg-teal-500" />
            Completed
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-sm bg-amber-500" />
            Pending
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-sm bg-rose-500" />
            Denied
          </span>
        </div>
      </div>

      <div className="mt-4">
        <div
          className="flex h-40 items-end justify-between gap-2 px-1"
          role="img"
          aria-label="7-day workflow volume bar chart"
        >
          {data.map((point, idx) => {
            const total = point.completed + point.pending + point.denied;
            const heightPct = Math.round((total / maxTotal) * 100);
            const completedPct = total ? (point.completed / total) * 100 : 0;
            const pendingPct = total ? (point.pending / total) * 100 : 0;
            const deniedPct = total ? (point.denied / total) * 100 : 0;
            const isHovered = hoveredIndex === idx;

            return (
              <button
                key={point.day}
                type="button"
                onMouseEnter={() => setHoveredIndex(idx)}
                onMouseLeave={() => setHoveredIndex(null)}
                onFocus={() => setHoveredIndex(idx)}
                onBlur={() => setHoveredIndex(null)}
                aria-label={`${point.day}: ${point.completed} completed, ${point.pending} pending, ${point.denied} denied`}
                className="group flex h-full flex-1 flex-col items-center justify-end gap-1.5 rounded-md px-0.5 focus:outline-none"
              >
                <div
                  className={`flex w-full max-w-[32px] flex-col justify-end overflow-hidden rounded-t-sm border transition-colors ${
                    isHovered ? "border-blue-400/80" : "border-transparent"
                  }`}
                  style={{ height: `${Math.max(heightPct, 8)}%` }}
                >
                  {point.denied > 0 ? (
                    <div
                      className="w-full bg-rose-500/85"
                      style={{ height: `${deniedPct}%` }}
                    />
                  ) : null}
                  {point.pending > 0 ? (
                    <div
                      className="w-full bg-amber-500/85"
                      style={{ height: `${pendingPct}%` }}
                    />
                  ) : null}
                  <div
                    className="w-full bg-teal-500/85"
                    style={{ height: `${completedPct}%` }}
                  />
                </div>
                <span className="font-mono text-[11px] text-inkSubtle group-hover:text-ink">
                  {point.day}
                </span>
              </button>
            );
          })}
        </div>

        <div className="mt-3 flex min-h-[30px] items-center justify-between rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs">
          {activePoint ? (
            <>
              <span className="font-medium text-ink">
                {activePoint.day} Breakdown (Synthetic)
              </span>
              <span className="font-mono text-[11px] tabular-nums text-inkMuted">
                {activePoint.completed} completed · {activePoint.pending}{" "}
                pending · {activePoint.denied} denied
              </span>
            </>
          ) : (
            <>
              <span className="text-inkMuted">
                Hover or focus a day bar to inspect counts
              </span>
              <span className="font-mono text-[11px] text-inkSubtle">
                Synthetic 7d series
              </span>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

export interface PolicySegment {
  label: string;
  count: number;
  tone: "success" | "warning" | "danger";
}

const SEGMENT_COLORS: Record<PolicySegment["tone"], string> = {
  success: "bg-teal-500",
  warning: "bg-amber-500",
  danger: "bg-rose-500",
};

export function PolicyDecisionChart({
  title,
  segments,
}: {
  title: string;
  segments: PolicySegment[];
}) {
  const total = Math.max(
    1,
    segments.reduce((acc, s) => acc + s.count, 0),
  );

  return (
    <section className="rounded-lg border border-borderSubtle bg-surface p-4 shadow-card">
      <div className="flex items-center justify-between border-b border-borderSubtle pb-3">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        <span className="font-mono text-xs tabular-nums text-inkSubtle">
          {total} evals · Synthetic
        </span>
      </div>

      <div className="mt-4 space-y-4">
        <div
          className="flex h-2.5 w-full overflow-hidden rounded-full bg-elevated"
          role="img"
          aria-label="OPA policy decision distribution"
        >
          {segments.map((seg) => (
            <div
              key={seg.label}
              title={`${seg.label}: ${seg.count}`}
              className={SEGMENT_COLORS[seg.tone]}
              style={{ width: `${(seg.count / total) * 100}%` }}
            />
          ))}
        </div>

        <ul className="space-y-2.5 text-xs">
          {segments.map((seg) => {
            const pct = Math.round((seg.count / total) * 100);
            return (
              <li key={seg.label} className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-inkMuted">
                  <span
                    className={`h-2.5 w-2.5 rounded-sm ${SEGMENT_COLORS[seg.tone]}`}
                  />
                  {seg.label}
                </span>
                <span className="font-mono font-medium tabular-nums text-ink">
                  {seg.count} ({pct}%)
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
