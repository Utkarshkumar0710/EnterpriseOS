import { useEffect, useId, useState, type FormEvent } from "react";
import { CloseIcon } from "@/components/icons";
import { PrincipalGrantPicker } from "@/components/knowledge/PrincipalGrantPicker";
import { ApiError } from "@/lib/apiClient";
import {
  getDocumentPermissions,
  listActiveDepartments,
  listRoles,
} from "@/lib/knowledgeApi";
import type {
  DepartmentOption,
  DocumentAccessLevel,
  DocumentDetailResponse,
  DocumentPermissionGrant,
  DocumentPermissionResponse,
  DocumentPermissionsUpdateRequest,
  DocumentSummaryResponse,
  RoleOption,
} from "@/types/knowledge";

function mapPermissionToGrant(
  perm: DocumentPermissionResponse,
): DocumentPermissionGrant | null {
  if (perm.principal_type === "user" && perm.user_id) {
    return { principal_type: "user", principal_id: perm.user_id };
  }
  if (perm.principal_type === "role" && perm.role_id) {
    return { principal_type: "role", principal_id: perm.role_id };
  }
  if (perm.principal_type === "department" && perm.department_id) {
    return { principal_type: "department", principal_id: perm.department_id };
  }
  return null;
}

export interface DocumentPermissionsModalProps {
  document: DocumentSummaryResponse | null;
  submitting?: boolean;
  onClose: () => void;
  onSubmit: (
    documentId: string,
    payload: DocumentPermissionsUpdateRequest,
  ) => Promise<DocumentDetailResponse>;
}

export function DocumentPermissionsModal({
  document,
  submitting = false,
  onClose,
  onSubmit,
}: DocumentPermissionsModalProps) {
  const headingId = useId();
  const [accessLevel, setAccessLevel] = useState<DocumentAccessLevel>(
    document?.access_level ?? "public",
  );
  const [departmentId, setDepartmentId] = useState(
    document?.department_id ?? "",
  );
  const [grants, setGrants] = useState<DocumentPermissionGrant[]>([]);
  const [permissionsLoading, setPermissionsLoading] = useState(Boolean(document));
  const [permissionsReady, setPermissionsReady] = useState(false);
  const [permissionsLoadError, setPermissionsLoadError] = useState<string | null>(
    null,
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [departments, setDepartments] = useState<DepartmentOption[]>([]);
  const [roles, setRoles] = useState<RoleOption[]>([]);

  useEffect(() => {
    if (!document) {
      return;
    }
    let active = true;
    const controller = new AbortController();

    Promise.all([
      getDocumentPermissions(document.id, { signal: controller.signal }),
      listActiveDepartments({ signal: controller.signal }).catch(() => []),
      listRoles({ signal: controller.signal }).catch(() => []),
    ])
      .then(([permRes, deptList, roleList]) => {
        if (!active) {
          return;
        }
        setAccessLevel(permRes.access_level);
        setDepartmentId(permRes.department_id ?? "");
        const mapped = permRes.permissions
          .map(mapPermissionToGrant)
          .filter((g): g is DocumentPermissionGrant => g !== null);
        setGrants(mapped);
        setDepartments(deptList);
        setRoles(roleList);
        setPermissionsLoadError(null);
        setPermissionsReady(true);
      })
      .catch((err) => {
        if (!active || (err instanceof Error && err.name === "AbortError")) {
          return;
        }
        setPermissionsReady(false);
        setPermissionsLoadError(
          err instanceof ApiError
            ? err.message
            : "Unable to load existing document permissions.",
        );
      })
      .finally(() => {
        if (active) {
          setPermissionsLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [document]);

  if (!document) {
    return null;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!document || submitting || !permissionsReady || permissionsLoading) {
      return;
    }
    if (accessLevel === "department" && !departmentId) {
      setErrorMessage("Department is required for department-level documents.");
      return;
    }
    if (
      (accessLevel === "role" || accessLevel === "restricted") &&
      grants.length === 0
    ) {
      setErrorMessage(
        "At least one explicit permission grant is required for role or restricted documents.",
      );
      return;
    }
    setErrorMessage(null);
    try {
      await onSubmit(document.id, {
        access_level: accessLevel,
        department_id: accessLevel === "department" ? departmentId : null,
        permissions:
          accessLevel === "role" || accessLevel === "restricted" ? grants : [],
      });
      onClose();
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Unable to update permissions.",
      );
    }
  }

  const saveDisabled =
    submitting ||
    permissionsLoading ||
    !permissionsReady ||
    Boolean(permissionsLoadError);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby={headingId}
    >
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-lg border border-borderSubtle bg-surface shadow-elevated">
        <div className="flex items-center justify-between border-b border-borderSubtle px-5 py-4">
          <div>
            <h2 id={headingId} className="text-base font-semibold text-ink">
              Manage Document Permissions
            </h2>
            <p className="text-xs text-inkMuted">{document.title}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close permissions dialog"
            className="rounded-md p-1.5 text-inkMuted hover:bg-elevated hover:text-ink"
          >
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-5">
          {permissionsLoading ? (
            <div
              role="status"
              className="rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-xs text-inkMuted"
            >
              Loading existing document permissions...
            </div>
          ) : null}

          {permissionsLoadError ? (
            <div
              role="alert"
              className="rounded-md border border-rose-600/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
            >
              {permissionsLoadError}
            </div>
          ) : null}

          {errorMessage ? (
            <div
              role="alert"
              className="rounded-md border border-rose-600/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
            >
              {errorMessage}
            </div>
          ) : null}

          <div>
            <label
              htmlFor="kb-perm-access"
              className="block text-xs font-medium text-ink"
            >
              Access Level
            </label>
            <select
              id="kb-perm-access"
              value={accessLevel}
              onChange={(e) =>
                setAccessLevel(e.target.value as DocumentAccessLevel)
              }
              disabled={submitting || permissionsLoading}
              className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink"
            >
              <option value="public">Public</option>
              <option value="department">Department</option>
              <option value="role">Role</option>
              <option value="restricted">Restricted</option>
            </select>
          </div>

          {accessLevel === "department" ? (
            <div>
              <label
                htmlFor="kb-perm-dept"
                className="block text-xs font-medium text-ink"
              >
                Department
              </label>
              <select
                id="kb-perm-dept"
                value={departmentId}
                onChange={(e) => setDepartmentId(e.target.value)}
                disabled={submitting || permissionsLoading}
                className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink"
              >
                <option value="">Select department...</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.code} — {d.name}
                  </option>
                ))}
              </select>
            </div>
          ) : null}

          {accessLevel === "role" || accessLevel === "restricted" ? (
            <PrincipalGrantPicker
              open={Boolean(document)}
              grants={grants}
              departments={departments}
              roles={roles}
              onChangeGrants={setGrants}
              onValidationError={setErrorMessage}
            />
          ) : null}

          <div className="flex items-center justify-end gap-2 border-t border-borderSubtle pt-4">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="rounded-md border border-borderSubtle bg-elevated px-4 py-2 text-xs font-medium text-ink"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saveDisabled}
              className="rounded-md bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent/90 disabled:opacity-50"
            >
              {submitting ? "Saving..." : "Save Permissions"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
