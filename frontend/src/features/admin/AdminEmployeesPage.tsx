import { useCallback, useEffect, useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ApiError } from "@/lib/apiClient";
import {
  activateAdminUser,
  createAdminUser,
  deactivateAdminUser,
  listAdminDepartments,
  listAdminUsers,
  updateAdminUser,
  updateAdminUserRoles,
} from "@/lib/adminApi";
import type {
  AdminDepartment,
  AdminUserListItem,
  RoleLiteral,
} from "@/types/admin";

const PAGE_SIZE = 20;

export function AdminEmployeesPage() {
  const [items, setItems] = useState<AdminUserListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [departments, setDepartments] = useState<AdminDepartment[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isMutating, setIsMutating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [newEmail, setNewEmail] = useState("");
  const [newName, setNewName] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [newRole, setNewRole] = useState<RoleLiteral>("employee");
  const [newDeptId, setNewDeptId] = useState("");

  const [selected, setSelected] = useState<AdminUserListItem | null>(null);
  const [editName, setEditName] = useState("");
  const [editTitle, setEditTitle] = useState("");
  const [editRole, setEditRole] = useState<RoleLiteral>("employee");

  const [refreshTick, setRefreshTick] = useState(0);

  const reload = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  useEffect(() => {
    let active = true;
    async function fetchAll() {
      try {
        const [usersRes, deptRes] = await Promise.all([
          listAdminUsers({
            limit: PAGE_SIZE,
            offset,
            q: search.trim() || undefined,
            role: roleFilter || undefined,
            department_id: deptFilter || undefined,
            is_active:
              statusFilter === "all" ? null : statusFilter === "active",
          }),
          listAdminDepartments(true),
        ]);
        if (!active) return;
        setItems(usersRes.items);
        setTotal(usersRes.total);
        setDepartments(deptRes);
        setNewDeptId((prev) => prev || (deptRes[0]?.id ?? ""));
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError ? err.message : "Failed to load employees.",
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void fetchAll();
    return () => {
      active = false;
    };
  }, [offset, search, roleFilter, deptFilter, statusFilter, refreshTick]);

  function openEdit(user: AdminUserListItem) {
    setSelected(user);
    setEditName(user.full_name);
    setEditTitle(user.job_title ?? "");
    const primary =
      user.roles.find((r) => r.is_primary)?.name ??
      user.roles[0]?.name ??
      "employee";
    setEditRole(
      primary === "admin" || primary === "manager" ? primary : "employee",
    );
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!newDeptId) {
      setError("Please select a department.");
      return;
    }
    setIsMutating(true);
    setError(null);
    setFeedback(null);
    try {
      const created = await createAdminUser({
        email: newEmail.trim(),
        full_name: newName.trim(),
        job_title: newTitle.trim() || null,
        role_names: [newRole],
        primary_role: newRole,
        department_id: newDeptId,
      });
      setCreateOpen(false);
      setNewEmail("");
      setNewName("");
      setNewTitle("");
      setFeedback(
        `Provisioned ${created.employee_code} (${created.email}) with password-change enforcement.`,
      );
      reload();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to create employee.",
      );
    } finally {
      setIsMutating(false);
    }
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!selected) return;
    setIsMutating(true);
    setError(null);
    setFeedback(null);
    try {
      await updateAdminUser(selected.id, {
        full_name: editName.trim(),
        job_title: editTitle.trim() || null,
      });
      await updateAdminUserRoles(selected.id, {
        role_names: [editRole],
        primary_role: editRole,
      });
      setFeedback(`Updated profile and role for ${selected.email}.`);
      setSelected(null);
      reload();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to update employee.",
      );
    } finally {
      setIsMutating(false);
    }
  }

  async function handleToggleActive(user: AdminUserListItem) {
    setIsMutating(true);
    setError(null);
    setFeedback(null);
    try {
      if (user.is_active) {
        await deactivateAdminUser(user.id);
        setFeedback(`Deactivated ${user.email}.`);
      } else {
        await activateAdminUser(user.id);
        setFeedback(`Activated ${user.email}.`);
      }
      reload();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Failed to update account status.",
      );
    } finally {
      setIsMutating(false);
    }
  }

  const columns: TableColumn<AdminUserListItem>[] = [
    {
      key: "code",
      header: "Code",
      nowrap: true,
      render: (row) => (
        <span className="font-mono text-xs font-semibold text-ink">
          {row.employee_code}
        </span>
      ),
    },
    {
      key: "employee",
      header: "Employee",
      render: (row) => (
        <div>
          <p className="font-medium text-ink">{row.full_name}</p>
          <p className="text-[11px] text-inkMuted">{row.email}</p>
        </div>
      ),
    },
    {
      key: "role",
      header: "Role",
      nowrap: true,
      render: (row) => (
        <span className="rounded-md bg-surfaceAlt px-2 py-0.5 text-xs font-medium capitalize text-ink">
          {row.roles.map((r) => r.name).join(", ") || "employee"}
        </span>
      ),
    },
    {
      key: "department",
      header: "Department",
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {row.departments.map((d) => d.department_name).join(", ") || "—"}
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
      render: (row) => (
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              openEdit(row);
            }}
            className="rounded-md border border-border px-2 py-1 text-xs font-medium text-ink hover:bg-surfaceAlt"
          >
            Edit
          </button>
          <button
            type="button"
            disabled={isMutating}
            onClick={(e) => {
              e.stopPropagation();
              void handleToggleActive(row);
            }}
            className="rounded-md border border-border px-2 py-1 text-xs font-medium text-inkMuted hover:bg-surfaceAlt disabled:opacity-50"
          >
            {row.is_active ? "Deactivate" : "Activate"}
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            Employee Management
          </h1>
          <p className="mt-1 text-sm text-inkMuted">
            Provision, search, and govern enterprise user accounts, roles, and active status.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="rounded-lg bg-accent px-4 py-2 text-xs font-semibold text-white hover:opacity-90"
        >
          + Provision Employee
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

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-border bg-panel p-4 md:grid-cols-4">
        <input
          type="search"
          value={search}
          onChange={(e) => {
            setOffset(0);
            setSearch(e.target.value);
          }}
          placeholder="Search name, email, or code..."
          aria-label="Search employees"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink outline-none focus:border-accent"
        />
        <select
          value={roleFilter}
          onChange={(e) => {
            setOffset(0);
            setRoleFilter(e.target.value);
          }}
          aria-label="Filter by role"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink"
        >
          <option value="">All Roles</option>
          <option value="employee">Employee</option>
          <option value="manager">Manager</option>
          <option value="admin">Administrator</option>
        </select>
        <select
          value={deptFilter}
          onChange={(e) => {
            setOffset(0);
            setDeptFilter(e.target.value);
          }}
          aria-label="Filter by department"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink"
        >
          <option value="">All Departments</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => {
            setOffset(0);
            setStatusFilter(e.target.value as "all" | "active" | "inactive");
          }}
          aria-label="Filter by status"
          className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-ink"
        >
          <option value="all">All Statuses</option>
          <option value="active">Active Only</option>
          <option value="inactive">Inactive Only</option>
        </select>
      </div>

      <DataTable
        title="Employee Directory"
        badgeLabel="Live Data"
        columns={columns}
        rows={items}
        rowKey={(r) => r.id}
        isLoading={isLoading}
        emptyDescription="No employees match the selected filters."
      />

      <div className="flex items-center justify-between text-xs text-inkMuted">
        <span>
          Showing {items.length} of {total} employee(s)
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

      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <form
            onSubmit={handleCreate}
            className="w-full max-w-md space-y-4 rounded-xl border border-border bg-panel p-6 shadow-xl"
          >
            <h2 className="text-base font-semibold text-ink">
              Provision New Employee
            </h2>
            <div className="space-y-3 text-xs">
              <label className="block">
                <span className="text-inkMuted">Corporate Email</span>
                <input
                  type="email"
                  required
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                />
              </label>
              <label className="block">
                <span className="text-inkMuted">Full Name</span>
                <input
                  type="text"
                  required
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                />
              </label>
              <label className="block">
                <span className="text-inkMuted">Job Title (optional)</span>
                <input
                  type="text"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                />
              </label>
              <label className="block">
                <span className="text-inkMuted">Primary Role</span>
                <select
                  value={newRole}
                  onChange={(e) => setNewRole(e.target.value as RoleLiteral)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                >
                  <option value="employee">Employee</option>
                  <option value="manager">Manager</option>
                  <option value="admin">Administrator</option>
                </select>
              </label>
              <label className="block">
                <span className="text-inkMuted">Primary Department</span>
                <select
                  value={newDeptId}
                  onChange={(e) => setNewDeptId(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                >
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name} ({d.code})
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="rounded-lg border border-border px-3 py-1.5 text-xs text-inkMuted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isMutating}
                className="rounded-lg bg-accent px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
              >
                {isMutating ? "Provisioning..." : "Create Account"}
              </button>
            </div>
          </form>
        </div>
      )}

      {selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <form
            onSubmit={handleSaveEdit}
            className="w-full max-w-md space-y-4 rounded-xl border border-border bg-panel p-6 shadow-xl"
          >
            <h2 className="text-base font-semibold text-ink">
              Edit Employee ({selected.employee_code})
            </h2>
            <div className="space-y-3 text-xs">
              <label className="block">
                <span className="text-inkMuted">Full Name</span>
                <input
                  type="text"
                  required
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                />
              </label>
              <label className="block">
                <span className="text-inkMuted">Job Title</span>
                <input
                  type="text"
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                />
              </label>
              <label className="block">
                <span className="text-inkMuted">Primary Role</span>
                <select
                  value={editRole}
                  onChange={(e) => setEditRole(e.target.value as RoleLiteral)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                >
                  <option value="employee">Employee</option>
                  <option value="manager">Manager</option>
                  <option value="admin">Administrator</option>
                </select>
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="rounded-lg border border-border px-3 py-1.5 text-xs text-inkMuted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isMutating}
                className="rounded-lg bg-accent px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
              >
                {isMutating ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
