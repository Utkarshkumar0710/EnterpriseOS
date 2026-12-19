import { RefreshIcon } from "@/components/icons";
import type { BackendHealthStatus, StatusTone } from "@/types/operations";

const TONE_CLASSES: Record<StatusTone, string> = {
  success:
    "border-teal-600/25 bg-teal-500/10 text-teal-700 dark:border-teal-400/25 dark:text-teal-300",
  warning:
    "border-amber-600/25 bg-amber-500/10 text-amber-800 dark:border-amber-400/25 dark:text-amber-300",
  danger:
    "border-rose-600/25 bg-rose-500/10 text-rose-700 dark:border-rose-400/25 dark:text-rose-300",
  info: "border-blue-600/25 bg-blue-500/10 text-blue-700 dark:border-blue-400/25 dark:text-blue-300",
  neutral: "border-borderSubtle bg-elevated text-inkMuted",
};

const DOT_CLASSES: Record<StatusTone, string> = {
  success: "bg-teal-500",
  warning: "bg-amber-500",
  danger: "bg-rose-500",
  info: "bg-blue-500",
  neutral: "bg-slate-400",
};

export function StatusBadge({
  label,
  tone = "neutral",
  withDot = true,
}: {
  label: string;
  tone?: StatusTone;
  withDot?: boolean;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${TONE_CLASSES[tone]}`}
    >
      {withDot ? (
        <span
          className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOT_CLASSES[tone]}`}
        />
      ) : null}
      {label}
    </span>
  );
}

const HEALTH_META: Record<
  BackendHealthStatus,
  { label: string; tone: StatusTone }
> = {
  checking: { label: "Backend: Checking", tone: "warning" },
  connected: { label: "Backend: Ready", tone: "success" },
  disconnected: { label: "Backend: Unavailable", tone: "danger" },
};

export function BackendHealthBadge({
  status,
  onRefresh,
  compact = false,
}: {
  status: BackendHealthStatus;
  onRefresh?: () => void;
  compact?: boolean;
}) {
  const meta = HEALTH_META[status];
  return (
    <div
      className="inline-flex items-center gap-1.5"
      role="status"
      aria-live="polite"
    >
      <StatusBadge
        label={compact ? meta.label.replace("Backend: ", "") : meta.label}
        tone={meta.tone}
      />
      {onRefresh ? (
        <button
          type="button"
          onClick={onRefresh}
          aria-label="Refresh backend readiness status"
          title="Check GET /api/v1/health/ready"
          className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-borderSubtle bg-elevated text-inkMuted transition-colors hover:border-borderStrong hover:text-ink"
        >
          <RefreshIcon
            className={`h-3.5 w-3.5 ${status === "checking" ? "animate-spin" : ""}`}
          />
        </button>
      ) : null}
    </div>
  );
}
