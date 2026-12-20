import { useCallback, useEffect, useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ApiError } from "@/lib/apiClient";
import { getAdminAgentsOverview } from "@/lib/adminApi";
import type { AdminWorkflowSummary, AgentDirectoryItem } from "@/types/admin";

export function AdminAgentsPage() {
  const [agents, setAgents] = useState<AgentDirectoryItem[]>([]);
  const [recent, setRecent] = useState<AdminWorkflowSummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [refreshTick, setRefreshTick] = useState(0);

  const reload = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  useEffect(() => {
    let active = true;
    async function fetchOverview() {
      try {
        const res = await getAdminAgentsOverview();
        if (!active) return;
        setAgents(res.agents);
        setRecent(res.recent_workflows);
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "Failed to load agent monitoring data.",
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void fetchOverview();
    return () => {
      active = false;
    };
  }, [refreshTick]);

  const recentColumns: TableColumn<AdminWorkflowSummary>[] = [
    {
      key: "agent",
      header: "Agent",
      nowrap: true,
      render: (row) => (
        <span className="font-mono text-xs font-medium text-ink">
          {row.selected_agent ?? "unassigned"}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      nowrap: true,
      render: (row) => (
        <span className="rounded-full bg-surfaceAlt px-2 py-0.5 text-[11px] font-medium text-ink">
          {row.status}
        </span>
      ),
    },
    {
      key: "actor",
      header: "Actor",
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {row.actor_email ?? row.actor_user_id}
        </span>
      ),
    },
    {
      key: "duration",
      header: "Duration",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {row.duration_ms != null ? `${row.duration_ms} ms` : "—"}
        </span>
      ),
    },
    {
      key: "error",
      header: "Error Code",
      nowrap: true,
      render: (row) => (
        <span className="font-mono text-xs text-rose-500">
          {row.error_code ?? "—"}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            AI Agents Monitoring
          </h1>
          <p className="mt-1 text-sm text-inkMuted">
            Read-only directory of governed LangGraph agents, OPA tool allowlists, and measured runtime executions.
          </p>
        </div>
        <button
          type="button"
          onClick={reload}
          className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium text-ink hover:bg-surfaceAlt"
        >
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      {isLoading ? (
        <div className="rounded-xl border border-border bg-panel p-8 text-center text-sm text-inkMuted">
          Loading governed AI agents...
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            {agents.map((agent) => (
              <div
                key={agent.agent_name}
                className="flex flex-col justify-between rounded-xl border border-border bg-panel p-5"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-semibold text-ink">
                        {agent.display_name}
                      </h2>
                      <p className="font-mono text-[11px] text-inkMuted">
                        {agent.agent_name}
                      </p>
                    </div>
                    <span className="rounded-md bg-accent/10 px-2 py-0.5 text-[11px] font-medium text-accent">
                      {agent.agent_type}
                    </span>
                  </div>
                  <p className="text-xs leading-relaxed text-inkMuted">
                    {agent.description}
                  </p>
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-inkMuted">
                      Responsibilities (Static)
                    </p>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-ink">
                      {agent.responsibilities.map((r) => (
                        <li key={r}>{r}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-inkMuted">
                      OPA-Allowed Tools
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {agent.allowed_tools.map((t) => (
                        <span
                          key={t.tool_name}
                          title={t.description}
                          className="rounded-md border border-border bg-surface px-2 py-0.5 font-mono text-[11px] text-ink"
                        >
                          {t.tool_name} ({t.action})
                        </span>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="mt-4 border-t border-border pt-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-inkMuted">
                    Measured Runtime Activity
                  </p>
                  <div className="mt-2 grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-lg bg-surface p-2">
                      <p className="text-sm font-semibold text-ink">
                        {agent.runtime_stats.total_executions}
                      </p>
                      <p className="text-[10px] text-inkMuted">Total</p>
                    </div>
                    <div className="rounded-lg bg-surface p-2">
                      <p className="text-sm font-semibold text-emerald-600 dark:text-emerald-400">
                        {agent.runtime_stats.completed_count}
                      </p>
                      <p className="text-[10px] text-inkMuted">Completed</p>
                    </div>
                    <div className="rounded-lg bg-surface p-2">
                      <p className="text-sm font-semibold text-rose-600 dark:text-rose-400">
                        {agent.runtime_stats.failed_count}
                      </p>
                      <p className="text-[10px] text-inkMuted">Failed</p>
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="space-y-3">
            <h2 className="text-sm font-semibold text-ink">
              Recent Agent Execution History
            </h2>
            <DataTable
              title="Recent Agent Executions"
              badgeLabel="Live Data"
              columns={recentColumns}
              rows={recent}
              rowKey={(r) => r.id}
              emptyDescription="No agent workflow executions recorded yet."
            />
          </div>
        </>
      )}
    </div>
  );
}
