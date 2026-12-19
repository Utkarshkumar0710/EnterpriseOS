import { useMemo, useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import {
  PolicyCategoryBadge,
  PolicyStatusBadge,
} from "@/components/knowledge/KnowledgeBadges";
import { PolicyFormModal } from "@/components/knowledge/PolicyFormModal";
import { usePolicies } from "@/hooks/usePolicies";
import type { PolicyCategory, PolicyResponse } from "@/types/knowledge";

export function AdminPoliciesPage() {
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<PolicyCategory | "all">(
    "all",
  );
  const [activeOnly, setActiveOnly] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingPolicy, setEditingPolicy] = useState<PolicyResponse | null>(
    null,
  );
  const [selectedPolicy, setSelectedPolicy] = useState<PolicyResponse | null>(
    null,
  );
  const [feedback, setFeedback] = useState<string | null>(null);

  const {
    items,
    total,
    params,
    isLoading,
    error,
    isMutating,
    updateParams,
    reload,
    createPolicy,
    updatePolicy,
  } = usePolicies({ active_only: true, limit: 20, offset: 0 });

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) {
      return items;
    }
    return items.filter(
      (p) =>
        p.code.toLowerCase().includes(q) ||
        p.title.toLowerCase().includes(q) ||
        p.body.toLowerCase().includes(q),
    );
  }, [items, search]);

  const columns: TableColumn<PolicyResponse>[] = [
    {
      key: "code",
      header: "Code",
      nowrap: true,
      render: (row) => (
        <span className="font-mono text-xs font-semibold text-ink">
          {row.code}
        </span>
      ),
    },
    {
      key: "title",
      header: "Policy",
      render: (row) => (
        <div>
          <p className="font-medium text-ink">{row.title}</p>
          <p className="line-clamp-1 text-[11px] text-inkMuted">{row.body}</p>
        </div>
      ),
    },
    {
      key: "category",
      header: "Category",
      nowrap: true,
      render: (row) => <PolicyCategoryBadge category={row.category} />,
    },
    {
      key: "status",
      header: "Status",
      nowrap: true,
      render: (row) => <PolicyStatusBadge isActive={row.is_active} />,
    },
    {
      key: "version",
      header: "Version",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">v{row.version}</span>
      ),
    },
    {
      key: "effective",
      header: "Effective",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {row.effective_from ?? "—"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      nowrap: true,
      render: (row) => (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            setEditingPolicy(row);
            setModalOpen(true);
          }}
          className="rounded border border-borderSubtle bg-elevated px-2.5 py-1 text-[11px] font-medium text-ink hover:border-borderStrong"
        >
          Edit
        </button>
      ),
    },
  ];

  const offset = params.offset ?? 0;
  const limit = params.limit ?? 20;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            Company Policy Management
          </h1>
          <p className="mt-1 text-xs text-inkMuted">
            Create, version, and govern enterprise policies across departments.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setEditingPolicy(null);
            setModalOpen(true);
          }}
          className="rounded-md bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent/90"
        >
          New Policy
        </button>
      </header>

      {feedback ? (
        <div
          role="status"
          className="rounded-md border border-teal-600/30 bg-teal-500/10 px-3.5 py-2.5 text-xs text-teal-800 dark:text-teal-200"
        >
          {feedback}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search policies by code or title..."
            aria-label="Search policies"
            className="w-64 rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs text-ink"
          />
          <select
            aria-label="Filter by policy category"
            value={categoryFilter}
            onChange={(e) => {
              const val = e.target.value as PolicyCategory | "all";
              setCategoryFilter(val);
              updateParams({ category: val === "all" ? undefined : val });
            }}
            className="rounded-md border border-borderSubtle bg-surface px-2.5 py-1.5 text-xs text-ink"
          >
            <option value="all">All Categories</option>
            <option value="security">Security</option>
            <option value="it">IT</option>
            <option value="access">Access</option>
            <option value="hr">HR</option>
            <option value="finance">Finance</option>
            <option value="general">General</option>
          </select>
          <label className="inline-flex items-center gap-2 text-xs text-inkMuted">
            <input
              type="checkbox"
              checked={activeOnly}
              onChange={(e) => {
                const checked = e.target.checked;
                setActiveOnly(checked);
                updateParams({ active_only: checked });
              }}
              className="h-4 w-4 rounded border-borderStrong"
            />
            Active only
          </label>
        </div>
        <button
          type="button"
          onClick={() => void reload()}
          className="rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:border-borderStrong"
        >
          Refresh
        </button>
      </div>

      <DataTable
        title="Enterprise Policies"
        subtitle={`${total} policy record(s)`}
        badgeLabel="Governance"
        columns={columns}
        rows={filteredRows}
        rowKey={(r) => r.id}
        isLoading={isLoading}
        error={error}
        emptyTitle="No company policies found"
        emptyDescription="Create an enterprise policy to establish governance rules."
        onRowClick={(row) => setSelectedPolicy(row)}
      />

      {selectedPolicy ? (
        <section className="rounded-lg border border-borderSubtle bg-surface p-5 shadow-card">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borderSubtle pb-3">
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-semibold text-accent">
                  {selectedPolicy.code}
                </span>
                <h2 className="text-sm font-semibold text-ink">
                  {selectedPolicy.title}
                </h2>
              </div>
              <p className="mt-0.5 text-[11px] text-inkMuted">
                Version v{selectedPolicy.version} · Effective:{" "}
                {selectedPolicy.effective_from ?? "Immediate"}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <PolicyCategoryBadge category={selectedPolicy.category} />
              <PolicyStatusBadge isActive={selectedPolicy.is_active} />
            </div>
          </div>
          <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-ink">
            {selectedPolicy.body}
          </p>
        </section>
      ) : null}

      {total > limit ? (
        <div className="flex items-center justify-between text-xs text-inkMuted">
          <span>
            Showing {offset + 1}–{Math.min(offset + limit, total)} of {total}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={offset === 0}
              onClick={() =>
                updateParams({ offset: Math.max(0, offset - limit) })
              }
              className="rounded-md border border-borderSubtle bg-surface px-3 py-1 text-ink disabled:opacity-50"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={offset + limit >= total}
              onClick={() => updateParams({ offset: offset + limit })}
              className="rounded-md border border-borderSubtle bg-surface px-3 py-1 text-ink disabled:opacity-50"
            >
              Next
            </button>
          </div>
        </div>
      ) : null}

      <PolicyFormModal
        key={editingPolicy?.id ?? (modalOpen ? "new" : "closed")}
        open={modalOpen}
        editingPolicy={editingPolicy}
        submitting={isMutating}
        onClose={() => setModalOpen(false)}
        onCreate={async (payload) => {
          const created = await createPolicy(payload);
          setFeedback(`Created policy ${created.code} (v${created.version}).`);
          setSelectedPolicy(created);
          return created;
        }}
        onUpdate={async (policyId, payload) => {
          const updated = await updatePolicy(policyId, payload);
          setFeedback(`Updated policy ${updated.code} (v${updated.version}).`);
          setSelectedPolicy(updated);
          return updated;
        }}
      />
    </div>
  );
}
