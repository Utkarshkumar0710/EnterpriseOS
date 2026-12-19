import { useEffect, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import { listActiveUsers } from "@/lib/knowledgeApi";
import type {
  DepartmentOption,
  DocumentPermissionGrant,
  PrincipalType,
  RoleOption,
  UserOption,
} from "@/types/knowledge";

const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const USER_PAGE_SIZE = 20;

export function PrincipalGrantPicker({
  open,
  grants,
  departments,
  roles,
  onChangeGrants,
  onValidationError,
}: {
  open: boolean;
  grants: DocumentPermissionGrant[];
  departments: DepartmentOption[];
  roles: RoleOption[];
  onChangeGrants: (next: DocumentPermissionGrant[]) => void;
  onValidationError: (message: string | null) => void;
}) {
  const [grantType, setGrantType] = useState<PrincipalType>("user");
  const [grantPrincipalId, setGrantPrincipalId] = useState("");
  const [manualUuid, setManualUuid] = useState("");

  const [userSearchInput, setUserSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [users, setUsers] = useState<UserOption[]>([]);
  const [usersTotal, setUsersTotal] = useState(0);
  const [usersLoading, setUsersLoading] = useState(false);
  const [usersError, setUsersError] = useState<string | null>(null);

  useEffect(() => {
    const handle = window.setTimeout(() => {
      setDebouncedQuery(userSearchInput.trim());
    }, 250);
    return () => window.clearTimeout(handle);
  }, [userSearchInput]);

  useEffect(() => {
    if (!open || grantType !== "user") {
      return;
    }
    let active = true;
    const controller = new AbortController();
    Promise.resolve()
      .then(() => {
        if (!active) {
          return null;
        }
        setUsersLoading(true);
        setUsersError(null);
        return listActiveUsers(
          {
            q: debouncedQuery || undefined,
            limit: USER_PAGE_SIZE,
            offset: 0,
          },
          { signal: controller.signal },
        );
      })
      .then((res) => {
        if (!active || !res) {
          return;
        }
        setUsers(res.items);
        setUsersTotal(res.total);
      })
      .catch((err) => {
        if (!active || (err instanceof Error && err.name === "AbortError")) {
          return;
        }
        setUsersError(
          err instanceof ApiError
            ? err.message
            : "Unable to search active users.",
        );
      })
      .finally(() => {
        if (active) {
          setUsersLoading(false);
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [open, grantType, debouncedQuery]);

  async function handleLoadMoreUsers() {
    if (usersLoading || users.length >= usersTotal) {
      return;
    }
    setUsersLoading(true);
    setUsersError(null);
    try {
      const res = await listActiveUsers({
        q: debouncedQuery || undefined,
        limit: USER_PAGE_SIZE,
        offset: users.length,
      });
      setUsers((prev) => {
        const seen = new Set(prev.map((u) => u.id));
        return [...prev, ...res.items.filter((u) => !seen.has(u.id))];
      });
      setUsersTotal(res.total);
    } catch (err) {
      setUsersError(
        err instanceof ApiError
          ? err.message
          : "Unable to load additional users.",
      );
    } finally {
      setUsersLoading(false);
    }
  }

  function handleAddGrant() {
    const candidate = (grantPrincipalId || manualUuid).trim();
    if (!UUID_REGEX.test(candidate)) {
      onValidationError("Please select a principal or enter a valid UUID.");
      return;
    }
    if (
      grants.some(
        (g) => g.principal_type === grantType && g.principal_id === candidate,
      )
    ) {
      return;
    }
    onValidationError(null);
    onChangeGrants([
      ...grants,
      { principal_type: grantType, principal_id: candidate },
    ]);
    setGrantPrincipalId("");
    setManualUuid("");
  }

  const principalOptions =
    grantType === "user"
      ? users.map((u) => ({ id: u.id, label: `${u.full_name} (${u.email})` }))
      : grantType === "role"
        ? roles.map((r) => ({ id: r.id, label: r.name }))
        : departments.map((d) => ({ id: d.id, label: `${d.code} — ${d.name}` }));

  return (
    <div className="space-y-2 rounded-md border border-borderSubtle bg-elevated/50 p-3">
      <p className="text-xs font-medium text-ink">Explicit Permission Grants</p>
      <p className="text-[11px] text-inkMuted">
        Restricted content requires an explicit user, role, or department grant.
        Administrators do not receive automatic read access to restricted
        contents.
      </p>

      {grantType === "user" ? (
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="search"
            value={userSearchInput}
            onChange={(e) => setUserSearchInput(e.target.value)}
            placeholder="Search employees by name, email, or code..."
            aria-label="Search employees"
            className="flex-1 rounded-md border border-borderSubtle bg-surface px-2.5 py-1.5 text-xs text-ink"
          />
          {usersLoading ? (
            <span className="text-[11px] text-inkMuted">Searching...</span>
          ) : null}
        </div>
      ) : null}

      {usersError && grantType === "user" ? (
        <p role="alert" className="text-[11px] text-rose-600 dark:text-rose-400">
          {usersError}
        </p>
      ) : null}

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        <select
          aria-label="Principal type"
          value={grantType}
          onChange={(e) => {
            setGrantType(e.target.value as PrincipalType);
            setGrantPrincipalId("");
          }}
          className="rounded-md border border-borderSubtle bg-surface px-2.5 py-1.5 text-xs text-ink"
        >
          <option value="user">User</option>
          <option value="role">Role</option>
          <option value="department">Department</option>
        </select>
        <select
          aria-label="Select principal"
          value={grantPrincipalId}
          onChange={(e) => setGrantPrincipalId(e.target.value)}
          className="rounded-md border border-borderSubtle bg-surface px-2.5 py-1.5 text-xs text-ink sm:col-span-2"
        >
          <option value="">
            {grantType === "user" && !usersLoading && users.length === 0
              ? "No matching users found — paste UUID below"
              : "Select principal or paste UUID below..."}
          </option>
          {principalOptions.map((opt) => (
            <option key={opt.id} value={opt.id}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>

      {grantType === "user" && users.length < usersTotal ? (
        <div className="flex items-center justify-between text-[11px] text-inkMuted">
          <span>
            Showing {users.length} of {usersTotal} active employees
          </span>
          <button
            type="button"
            disabled={usersLoading}
            onClick={() => void handleLoadMoreUsers()}
            className="font-medium text-accent hover:underline disabled:opacity-50"
          >
            Load More Users
          </button>
        </div>
      ) : null}

      <div className="flex gap-2">
        <input
          type="text"
          value={manualUuid}
          onChange={(e) => setManualUuid(e.target.value)}
          placeholder="Optional principal UUID fallback"
          aria-label="Principal UUID"
          className="flex-1 rounded-md border border-borderSubtle bg-surface px-2.5 py-1.5 text-xs text-ink"
        />
        <button
          type="button"
          onClick={handleAddGrant}
          className="rounded-md border border-borderStrong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-elevated"
        >
          Add Grant
        </button>
      </div>

      {grants.length > 0 ? (
        <ul className="space-y-1 pt-1">
          {grants.map((g, idx) => (
            <li
              key={`${g.principal_type}-${g.principal_id}`}
              className="flex items-center justify-between rounded border border-borderSubtle bg-surface px-2.5 py-1 text-xs"
            >
              <span className="font-mono text-[11px] text-ink">
                {g.principal_type}: {g.principal_id}
              </span>
              <button
                type="button"
                onClick={() =>
                  onChangeGrants(grants.filter((_, i) => i !== idx))
                }
                className="text-[11px] font-medium text-rose-600 hover:underline dark:text-rose-400"
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
