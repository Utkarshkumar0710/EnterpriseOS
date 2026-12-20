import { useEffect, useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ApiError } from "@/lib/apiClient";
import {
  getAdminWorkflowDetail,
  listAdminWorkflows,
} from "@/lib/adminApi";
import type {
  AdminWorkflowDetail,
  AdminWorkflowSummary,
} from "@/types/admin";

const PAGE_SIZE = 20;

export function AdminWorkflowsPage() {
  const [items, setItems] = useState<AdminWorkflowSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [agentFilter, setAgentFilter] = useState("");
  const [selectedDetail, setSelectedDetail] =
    useState<AdminWorkflowDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function fetchWorkflows() {
      try {
        const res = await listAdminWorkflows({
          limit: PAGE_SIZE,
          offset,
          status: statusFilter || undefined,
          agent: agentFilter || undefined,
          q: search.trim() || undefined,
        });
        if (!active) return;
        setItems(res.items);
        setTotal(res.total);
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError ? err.message : "Failed to load workflows.",
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void fetchWorkflows();
    return () => {
      active = false;
    };
  }, [offset, statusFilter, agentFilter, search]);

  async function openDetail(row: AdminWorkflowSummary) {
    setDetailLoading(true);
    setError(null);
    try {
      const detail = await getAdminWorkflowDetail(row.id);
      setSelectedDetail(detail);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Failed to load workflow detail.",
      );
    } finally {
      setDetailLoading(false);
    }
  }

  const columns: TableColumn<AdminWorkflowSummary>[] = [
    {
      key: "id",
      header: "Workflow ID",
      nowrap: true,
      render: (row) => (
        <span className="font-mono text-xs text-ink">
          {row.id.slice(0, 8)}…
        </span>
      ),
    },
    {
      key: "actor",
      header: "Initiator",
      render: (row) => (
        <span className="text-xs text-ink">
          {row.actor_email ?? row.actor_user_id}
        </span>
      ),
    },
    {
      key: "agent",
      header: "Agent",
      nowrap: true,
      render: (row) => (
        <span className="font-mono text-xs text-inkMuted">
          {row.selected_agent ?? "—"}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      nowrap: true,
      render: (row) => (
        <span
          className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-medium ${
            row.status === "completed"
              ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
              : row.status === "failed"
                ? "bg-rose-500/15 text-rose-600 dark:text-rose-400"
                : "bg-amber-500/15 text-amber-600 dark:text-amber-400"
          }`}
        >
          {row.status}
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
      key: "started",
      header: "Started",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {new Date(row.started_at).toLocaleString()}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">
          Workflow Monitoring
        </h1>
        <p className="mt-1 text-sm text-inkMuted">
          Inspect LangGraph workflow execution metadata, agent steps, and errors. Private user conversation content is never exposed.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-border bg-panel p-4 md:grid-cols-3">
        <input
          type="search"
          value={search}
          onChange={(e) => {
            setOffset(0);
            setSearch(e.target.value);
          }}
          placeholder="Search workflow ID, actor email, or error..."
          aria-label="Search workflows"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink outline-none focus:border-accent"
        />
        <select
          value={statusFilter}
          onChange={(e) => {
            setOffset(0);
            setStatusFilter(e.target.value);
          }}
          aria-label="Filter by status"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink"
        >
          <option value="">All Statuses</option>
          <option value="completed">Completed</option>
          <option value="awaiting_approval">Awaiting Approval</option>
          <option value="running">Running</option>
          <option value="failed">Failed</option>
          <option value="cancelled">Cancelled</option>
        </select>
        <select
          value={agentFilter}
          onChange={(e) => {
            setOffset(0);
            setAgentFilter(e.target.value);
          }}
          aria-label="Filter by agent"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink"
        >
          <option value="">All Agents</option>
          <option value="knowledge_agent">knowledge_agent</option>
          <option value="it_support_agent">it_support_agent</option>
          <option value="access_request_agent">access_request_agent</option>
        </select>
      </div>

      <DataTable
        title="Workflow Executions"
        badgeLabel="Live Data"
        columns={columns}
        rows={items}
        rowKey={(r) => r.id}
        isLoading={isLoading}
        onRowClick={(r) => void openDetail(r)}
        emptyDescription="No workflow executions match the current filters."
      />

      <div className="flex items-center justify-between text-xs text-inkMuted">
        <span>
          Showing {items.length} of {total} workflow(s)
        </span>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            className="rounded-md border border-border px-3 py-1.5 disabled:opacity-40"
          >
            Previous
          </button>
          <button
            type="button"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
            className="rounded-md border border-border px-3 py-1.5 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>

      {(detailLoading || selectedDetail) && (
        <div className="rounded-xl border border-border bg-panel p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink">
              Workflow Execution Details
            </h2>
            <button
              type="button"
              onClick={() => setSelectedDetail(null)}
              className="text-xs text-inkMuted hover:text-ink"
            >
              Close
            </button>
          </div>
          {detailLoading ? (
            <p className="text-xs text-inkMuted">Loading tool steps...</p>
          ) : (
            selectedDetail && (
              <div className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                  <div>
                    <span className="text-inkMuted">Workflow ID</span>
                    <p className="font-mono text-ink">{selectedDetail.id}</p>
                  </div>
                  <div>
                    <span className="text-inkMuted">Status</span>
                    <p className="font-medium text-ink">
                      {selectedDetail.status}
                    </p>
                  </div>
                  <div>
                    <span className="text-inkMuted">Agent</span>
                    <p className="font-mono text-ink">
                      {selectedDetail.selected_agent ?? "—"}
                    </p>
                  </div>
                  <div>
                    <span className="text-inkMuted">Error Code</span>
                    <p className="font-mono text-rose-500">
                      {selectedDetail.error_code ?? "None"}
                    </p>
                  </div>
                </div>
                <div>
                  <p className="font-semibold text-ink">
                    Tool Execution Steps ({selectedDetail.tool_executions.length})
                  </p>
                  {selectedDetail.tool_executions.length === 0 ? (
                    <p className="mt-1 text-inkMuted">
                      No tool calls recorded for this workflow.
                    </p>
                  ) : (
                    <div className="mt-2 space-y-2">
                      {selectedDetail.tool_executions.map((t) => (
                        <div
                          key={t.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-surface px-3 py-2"
                        >
                          <div>
                            <span className="font-mono font-medium text-ink">
                              {t.tool_name}
                            </span>
                            <span className="ml-2 text-inkMuted">
                              ({t.agent_name})
                            </span>
                          </div>
                          <div className="flex items-center gap-3">
                            <span>{t.outcome}</span>
                            <span className="text-inkMuted">
                              {t.latency_ms != null ? `${t.latency_ms} ms` : "—"}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )
          )}
        </div>
      )}
    </div>
  );
}
