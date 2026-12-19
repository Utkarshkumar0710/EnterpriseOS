import { useEffect, useId, useState, type FormEvent } from "react";
import { CloseIcon } from "@/components/icons";
import { PrincipalGrantPicker } from "@/components/knowledge/PrincipalGrantPicker";
import { ApiError } from "@/lib/apiClient";
import { listActiveDepartments, listRoles } from "@/lib/knowledgeApi";
import type {
  DepartmentOption,
  DocumentAccessLevel,
  DocumentDetailResponse,
  DocumentPermissionGrant,
  RoleOption,
  UploadDocumentInput,
} from "@/types/knowledge";

export interface DocumentUploadModalProps {
  open: boolean;
  submitting?: boolean;
  onClose: () => void;
  onSubmit: (input: UploadDocumentInput) => Promise<DocumentDetailResponse>;
}

export function DocumentUploadModal({
  open,
  submitting = false,
  onClose,
  onSubmit,
}: DocumentUploadModalProps) {
  const headingId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [accessLevel, setAccessLevel] = useState<DocumentAccessLevel>("public");
  const [departmentId, setDepartmentId] = useState("");
  const [grants, setGrants] = useState<DocumentPermissionGrant[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [departments, setDepartments] = useState<DepartmentOption[]>([]);
  const [roles, setRoles] = useState<RoleOption[]>([]);

  useEffect(() => {
    if (!open) {
      return;
    }
    let active = true;
    Promise.allSettled([listActiveDepartments(), listRoles()]).then(
      ([deptRes, roleRes]) => {
        if (!active) {
          return;
        }
        if (deptRes.status === "fulfilled") {
          setDepartments(deptRes.value);
        }
        if (roleRes.status === "fulfilled") {
          setRoles(roleRes.value);
        }
      },
    );
    return () => {
      active = false;
    };
  }, [open]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !submitting) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, submitting, onClose]);

  if (!open) {
    return null;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) {
      return;
    }
    if (!file) {
      setErrorMessage("Please select a PDF or TXT file to upload.");
      return;
    }
    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      setErrorMessage("Document title is required.");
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
      await onSubmit({
        file,
        title: trimmedTitle,
        description: description.trim() || undefined,
        access_level: accessLevel,
        department_id: accessLevel === "department" ? departmentId : undefined,
        permissions:
          accessLevel === "role" || accessLevel === "restricted"
            ? grants
            : undefined,
      });
      setFile(null);
      setTitle("");
      setDescription("");
      setAccessLevel("public");
      setDepartmentId("");
      setGrants([]);
      onClose();
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Unable to upload document.",
      );
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby={headingId}
    >
      <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-lg border border-borderSubtle bg-surface shadow-elevated">
        <div className="flex items-center justify-between border-b border-borderSubtle px-5 py-4">
          <div>
            <h2 id={headingId} className="text-base font-semibold text-ink">
              Upload Knowledge Document
            </h2>
            <p className="text-xs text-inkMuted">
              Ingest a PDF or UTF-8 TXT document into the Knowledge Base.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close upload dialog"
            className="rounded-md p-1.5 text-inkMuted hover:bg-elevated hover:text-ink disabled:opacity-50"
          >
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-5">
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
              htmlFor="kb-upload-file"
              className="block text-xs font-medium text-ink"
            >
              Document File (PDF or TXT)
            </label>
            <input
              id="kb-upload-file"
              type="file"
              accept=".pdf,.txt,application/pdf,text/plain"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              disabled={submitting}
              className="mt-1.5 block w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-xs text-ink file:mr-3 file:rounded file:border-0 file:bg-accent/15 file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-accent"
            />
          </div>

          <div>
            <label
              htmlFor="kb-upload-title"
              className="block text-xs font-medium text-ink"
            >
              Title
            </label>
            <input
              id="kb-upload-title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={255}
              disabled={submitting}
              placeholder="e.g. Enterprise Security & MFA Standard"
              className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="kb-upload-desc"
              className="block text-xs font-medium text-ink"
            >
              Description (optional)
            </label>
            <textarea
              id="kb-upload-desc"
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={2000}
              disabled={submitting}
              placeholder="Summary of scope and audience"
              className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="kb-upload-access"
              className="block text-xs font-medium text-ink"
            >
              Access Level
            </label>
            <select
              id="kb-upload-access"
              value={accessLevel}
              onChange={(e) =>
                setAccessLevel(e.target.value as DocumentAccessLevel)
              }
              disabled={submitting}
              className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            >
              <option value="public">Public (all active users)</option>
              <option value="department">Department (department members)</option>
              <option value="role">Role (explicit role/principal grants)</option>
              <option value="restricted">
                Restricted (explicit grants only; Admins not exempt)
              </option>
            </select>
          </div>

          {accessLevel === "department" ? (
            <div>
              <label
                htmlFor="kb-upload-dept"
                className="block text-xs font-medium text-ink"
              >
                Department
              </label>
              <select
                id="kb-upload-dept"
                value={departmentId}
                onChange={(e) => setDepartmentId(e.target.value)}
                disabled={submitting}
                className="mt-1.5 w-full rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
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
              open={open}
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
              className="rounded-md border border-borderSubtle bg-elevated px-4 py-2 text-xs font-medium text-ink hover:border-borderStrong disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-md bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent/90 disabled:opacity-50"
            >
              {submitting ? "Uploading & Indexing..." : "Upload Document"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
