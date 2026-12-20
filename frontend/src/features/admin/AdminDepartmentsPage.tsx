import { useCallback, useEffect, useMemo, useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ApiError } from "@/lib/apiClient";
import {
  createAdminDepartment,
  deleteAdminDepartment,
  listAdminDepartments,
  updateAdminDepartment,
} from "@/lib/adminApi";
import type { AdminDepartment } from "@/types/admin";

export function AdminDepartmentsPage() {
  const [items, setItems] = useState<AdminDepartment[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [isLoading, setIsLoading] = useState(true);
  const [isMutating, setIsMutating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AdminDepartment | null>(null);
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [isActive, setIsActive] = useState(true);

  const [refreshTick, setRefreshTick] = useState(0);

  const reload = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  useEffect(() => {
    let active = true;
    async function fetchDepartments() {
      try {
        const res = await listAdminDepartments(
          statusFilter === "all" ? null : statusFilter === "active",
        );
        if (!active) return;
        setItems(res);
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError ? err.message : "Failed to load departments.",
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void fetchDepartments();
    return () => {
      active = false;
    };
  }, [statusFilter, refreshTick]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (d) =>
        d.name.toLowerCase().includes(q) || d.code.toLowerCase().includes(q),
    );
  }, [items, search]);

  function openCreate() {
    setEditing(null);
    setName("");
    setCode("");
    setIsActive(true);
    setModalOpen(true);
  }

  function openEdit(dept: AdminDepartment) {
    setEditing(dept);
    setName(dept.name);
    setCode(dept.code);
    setIsActive(dept.is_active);
    setModalOpen(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setIsMutating(true);
    setError(null);
    setFeedback(null);
    try {
      if (editing) {
        await updateAdminDepartment(editing.id, {
          name: name.trim(),
          code: code.trim().toUpperCase(),
          is_active: isActive,
        });
        setFeedback(`Updated department ${code.trim().toUpperCase()}.`);
      } else {
        await createAdminDepartment({
          name: name.trim(),
          code: code.trim().toUpperCase(),
          is_active: isActive,
        });
        setFeedback(`Created department ${code.trim().toUpperCase()}.`);
      }
      setModalOpen(false);
      reload();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to save department.",
      );
    } finally {
      setIsMutating(false);
    }
  }

  async function handleDelete(dept: AdminDepartment) {
    setIsMutating(true);
    setError(null);
    setFeedback(null);
    try {
      await deleteAdminDepartment(dept.id);
      setFeedback(`Deleted empty department ${dept.name}.`);
      reload();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Failed to delete department.",
      );
    } finally {
      setIsMutating(false);
    }
  }

  const columns: TableColumn<AdminDepartment>[] = [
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
      key: "name",
      header: "Department",
      render: (row) => <span className="font-medium text-ink">{row.name}</span>,
    },
    {
      key: "employees",
      header: "Employees",
      nowrap: true,
      render: (row) => (
        <span className="text-xs font-medium text-ink">{row.employee_count}</span>
      ),
    },
    {
      key: "teams",
      header: "Teams",
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {row.teams.length > 0 ? row.teams.map((t) => t.name).join(", ") : "—"}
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
            row.is_active
              ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
              : "bg-rose-500/15 text-rose-600 dark:text-rose-400"
          }`}
        >
          {row.is_active ? "Active" : "Inactive"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      nowrap: true,
      render: (row) => {
        const hasDeps = row.employee_count > 0 || row.teams.length > 0;
        return (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => openEdit(row)}
              className="rounded-md border border-border px-2 py-1 text-xs font-medium text-ink hover:bg-surfaceAlt"
            >
              Edit
            </button>
            <button
              type="button"
              disabled={isMutating || hasDeps}
              title={
                hasDeps
                  ? "Cannot delete department with assigned employees or teams"
                  : "Delete empty department"
              }
              onClick={() => void handleDelete(row)}
              className="rounded-md border border-border px-2 py-1 text-xs font-medium text-rose-600 hover:bg-rose-500/10 disabled:cursor-not-allowed disabled:opacity-40 dark:text-rose-400"
            >
              Delete
            </button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            Departments Management
          </h1>
          <p className="mt-1 text-sm text-inkMuted">
            Manage organizational departments, member counts, and dependency-safe lifecycle.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreate}
          className="rounded-lg bg-accent px-4 py-2 text-xs font-semibold text-white hover:opacity-90"
        >
          + New Department
        </button>
      </div>

      {feedback && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          {feedback}
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-border bg-panel p-4 md:grid-cols-2">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search department name or code..."
          aria-label="Search departments"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink outline-none focus:border-accent"
        />
        <select
          value={statusFilter}
          onChange={(e) =>
            setStatusFilter(e.target.value as "all" | "active" | "inactive")
          }
          aria-label="Filter departments by status"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink"
        >
          <option value="all">All Statuses</option>
          <option value="active">Active Only</option>
          <option value="inactive">Inactive Only</option>
        </select>
      </div>

      <DataTable
        title="Departments"
        badgeLabel="Live Data"
        columns={columns}
        rows={filtered}
        rowKey={(r) => r.id}
        isLoading={isLoading}
        emptyDescription="No departments found."
      />

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <form
            onSubmit={handleSubmit}
            className="w-full max-w-md space-y-4 rounded-xl border border-border bg-panel p-6 shadow-xl"
          >
            <h2 className="text-base font-semibold text-ink">
              {editing ? `Edit Department (${editing.code})` : "Create Department"}
            </h2>
            <div className="space-y-3 text-xs">
              <label className="block">
                <span className="text-inkMuted">Department Name</span>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                />
              </label>
              <label className="block">
                <span className="text-inkMuted">Department Code</span>
                <input
                  type="text"
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="e.g. ENG"
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 font-mono uppercase text-ink"
                />
              </label>
              <label className="flex items-center gap-2 pt-1 text-ink">
                <input
                  type="checkbox"
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                />
                <span>Department is active</span>
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-lg border border-border px-3 py-1.5 text-xs text-inkMuted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isMutating}
                className="rounded-lg bg-accent px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
              >
                {isMutating ? "Saving..." : editing ? "Save Changes" : "Create"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
