import { StatusBadge } from "@/components/StatusBadge";
import type { ActivityEvent } from "@/types/operations";

export function ActivityFeed({
  title,
  events,
}: {
  title: string;
  events: ActivityEvent[];
}) {
  return (
    <section className="rounded-lg border border-borderSubtle bg-surface shadow-card">
      <div className="flex items-center justify-between border-b border-borderSubtle px-4 py-3">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        <span className="text-[11px] font-medium text-inkSubtle">
          Synthetic Feed
        </span>
      </div>
      <ul className="divide-y divide-borderSubtle">
        {events.map((ev) => (
          <li
            key={ev.id}
            className="flex items-start justify-between gap-3 px-4 py-3"
          >
            <div className="min-w-0 space-y-0.5">
              <p className="text-xs leading-relaxed text-ink">
                <span className="font-medium">{ev.actor}</span>{" "}
                <span className="text-inkMuted">{ev.action}</span>{" "}
                <span className="whitespace-nowrap font-mono text-xs font-medium text-blue-600 dark:text-blue-400">
                  {ev.target}
                </span>
              </p>
              <p className="text-[11px] tabular-nums text-inkSubtle">
                {ev.timestamp}
              </p>
            </div>
            <StatusBadge
              label={
                ev.tone === "success"
                  ? "Recorded"
                  : ev.tone === "warning"
                    ? "Pending"
                    : ev.tone === "danger"
                      ? "Denied"
                      : "Notice"
              }
              tone={ev.tone}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}
