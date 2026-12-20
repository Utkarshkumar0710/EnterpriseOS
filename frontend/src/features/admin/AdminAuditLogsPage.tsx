import { useEffect, useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ApiError } from "@/lib/apiClient";
import { listAdminAuditLogs } from "@/lib/adminApi";
import type { AuditLogItem } from "@/types/admin";

const PAGE_SIZE = 20;

export function AdminAuditLogsPage() {
  const [items, setItems] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [outcomeFilter, setOutcomeFilter] = useState("");
  const [selected, setSelected] = useState<AuditLogItem | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function fetchLogs() {
      try {
        const res = await listAdminAuditLogs({
          limit: PAGE_SIZE,
          offset,
          category: categoryFilter || undefined,
          outcome: outcomeFilter || undefined,
          q: search.trim() || undefined,
        });
        if (!active) return;
        setItems(res.items);
        setTotal(res.total);
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError ? err.message : "Failed to load audit logs.",
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void fetchLogs();
    return () => {
      active = false;
    };
  }, [offset, categoryFilter, outcomeFilter, search]);

  const columns: TableColumn<AuditLogItem>[] = [
    {
      key: "occurred",
      header: "Timestamp",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {new Date(row.occurred_at).toLocaleString()}
        </span>
      ),
    },
    {
      key: "actor",
      header: "Actor",
      render: (row) => (
        <div>
          <p className="text-xs font-medium text-ink">
            {row.actor_email ?? row.actor_agent ?? row.actor_type}
          </p>
          <p className="text-[10px] text-inkMuted">{row.actor_type}</p>
        </div>
      ),
    },
    {
      key: "action",
      header: "Action",
      nowrap: true,
      render: (row) => (
        <span className="font-mono text-xs text-ink">{row.action}</span>
      ),
    },
    {
      key: "category",
      header: "Category",
      nowrap: true,
      render: (row) => (
        <span className="rounded-md bg-surfaceAlt px-2 py-0.5 text-[11px] text-ink">
          {row.category}
        </span>
      ),
    },
    {
      key: "outcome",
      header: "Outcome",
      nowrap: true,
      render: (row) => (
        <span
          className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-medium ${
            row.outcome === "success"
              ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
              : row.outcome === "denied"
                ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                : "bg-rose-500/15 text-rose-600 dark:text-rose-400"
          }`}
        >
          {row.outcome}
        </span>
      ),
    },
    {
      key: "resource",
      header: "Resource",
      render: (row) => (
        <span className="font-mono text-[11px] text-inkMuted">
          {row.resource_type
            ? `${row.resource_type}${row.resource_id ? `:${row.resource_id.slice(0, 8)}…` : ""}`
            : "—"}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            Audit Logs
          </h1>
          <p className="mt-1 text-sm text-inkMuted">
            Immutable append-only security and governance audit trail with server-side sensitive payload redaction.
          </p>
        </div>
        <span className="rounded-full border border-border bg-panel px-3 py-1 text-[11px] font-medium text-inkMuted">
          Immutable Append-Only Log
        </span>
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
          placeholder="Search actor, action, or resource..."
          aria-label="Search audit logs"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink outline-none focus:border-accent"
        />
        <select
          value={categoryFilter}
          onChange={(e) => {
            setOffset(0);
            setCategoryFilter(e.target.value);
          }}
          aria-label="Filter by category"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink"
        >
          <option value="">All Categories</option>
          <option value="auth">auth</option>
          <option value="admin">admin</option>
          <option value="permission">permission</option>
          <option value="approval">approval</option>
          <option value="tool">tool</option>
          <option value="workflow">workflow</option>
          <option value="user_action">user_action</option>
          <option value="security">security</option>
        </select>
        <select
          value={outcomeFilter}
          onChange={(e) => {
            setOffset(0);
            setOutcomeFilter(e.target.value);
          }}
          aria-label="Filter by outcome"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink"
        >
          <option value="">All Outcomes</option>
          <option value="success">success</option>
          <option value="denied">denied</option>
          <option value="failure">failure</option>
        </select>
      </div>

      <DataTable
        title="Security & Governance Audit Trail"
        badgeLabel="Live Data"
        columns={columns}
        rows={items}
        rowKey={(r) => String(r.id)}
        isLoading={isLoading}
        onRowClick={(r) => setSelected(r)}
        emptyDescription="No audit events match the selected filters."
      />

      <div className="flex items-center justify-between text-xs text-inkMuted">
        <span>
          Showing {items.length} of {total} event(s)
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

      {selected && (
        <div className="rounded-xl border border-border bg-panel p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink">
              Audit Event #{selected.id} — {selected.action}
            </h2>
            <button
              type="button"
              onClick={() => setSelected(null)}
              className="text-xs text-inkMuted hover:text-ink"
            >
              Close
            </button>
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs md:grid-cols-4">
            <div>
              <span className="text-inkMuted">Request ID</span>
              <p className="font-mono text-ink">{selected.request_id ?? "—"}</p>
            </div>
            <div>
              <span className="text-inkMuted">Resource</span>
              <p className="font-mono text-ink">
                {selected.resource_type ?? "—"} / {selected.resource_id ?? "—"}
              </p>
            </div>
            <div>
              <span className="text-inkMuted">Workflow ID</span>
              <p className="font-mono text-ink">
                {selected.workflow_execution_id ?? "—"}
              </p>
            </div>
            <div>
              <span className="text-inkMuted">Client IP</span>
              <p className="font-mono text-ink">{selected.ip_address ?? "—"}</p>
            </div>
          </div>
          <div>
            <p className="text-xs font-medium text-inkMuted">
              Sanitized Metadata Payload
            </p>
            <pre className="mt-1 overflow-x-auto rounded-lg border border-border bg-surface p-3 font-mono text-[11px] text-ink">
              {JSON.stringify(selected.details ?? {}, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
