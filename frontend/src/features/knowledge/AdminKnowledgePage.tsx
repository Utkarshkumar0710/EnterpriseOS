import { useMemo, useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { DocumentPermissionsModal } from "@/components/knowledge/DocumentPermissionsModal";
import { DocumentUploadModal } from "@/components/knowledge/DocumentUploadModal";
import {
  AccessLevelBadge,
  DocumentStatusBadge,
} from "@/components/knowledge/KnowledgeBadges";
import { useKnowledgeDocuments } from "@/hooks/useKnowledge";
import { ApiError } from "@/lib/apiClient";
import type { DocumentSummaryResponse } from "@/types/knowledge";

function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function AdminKnowledgePage() {
  const [search, setSearch] = useState("");
  const [includeArchived, setIncludeArchived] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [permTarget, setPermTarget] = useState<DocumentSummaryResponse | null>(
    null,
  );
  const [archiveTarget, setArchiveTarget] =
    useState<DocumentSummaryResponse | null>(null);
  const [feedback, setFeedback] = useState<{
    tone: "success" | "error";
    message: string;
  } | null>(null);

  const {
    items,
    total,
    params,
    isLoading,
    error,
    isMutating,
    updateParams,
    reload,
    uploadDocument,
    updatePermissions,
    archiveDocument,
  } = useKnowledgeDocuments({ limit: 20, offset: 0, include_archived: false });

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) {
      return items;
    }
    return items.filter(
      (doc) =>
        doc.title.toLowerCase().includes(q) ||
        doc.file_name.toLowerCase().includes(q),
    );
  }, [items, search]);

  async function confirmArchive() {
    if (!archiveTarget || isMutating) {
      return;
    }
    try {
      await archiveDocument(archiveTarget.id);
      setFeedback({
        tone: "success",
        message: `Archived "${archiveTarget.title}".`,
      });
      setArchiveTarget(null);
    } catch (err) {
      setFeedback({
        tone: "error",
        message:
          err instanceof ApiError
            ? err.message
            : "Unable to archive document.",
      });
    }
  }

  const columns: TableColumn<DocumentSummaryResponse>[] = [
    {
      key: "title",
      header: "Document",
      render: (row) => (
        <div>
          <p className="font-medium text-ink">{row.title}</p>
          <p className="text-[11px] text-inkMuted">
            {row.file_name} · {formatBytes(row.size_bytes)}
          </p>
        </div>
      ),
    },
    {
      key: "access",
      header: "Access",
      nowrap: true,
      render: (row) => <AccessLevelBadge level={row.access_level} />,
    },
    {
      key: "status",
      header: "Status",
      nowrap: true,
      render: (row) => <DocumentStatusBadge status={row.status} />,
    },
    {
      key: "version",
      header: "Ver",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">
          v{row.version}
          {row.is_latest ? " (Latest)" : ""}
        </span>
      ),
    },
    {
      key: "counts",
      header: "Pages / Chunks",
      align: "right",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {row.page_count ?? "—"} / {row.chunk_count ?? "—"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      nowrap: true,
      render: (row) => (
        <div className="inline-flex items-center gap-2">
          <button
            type="button"
            disabled={isMutating || row.status === "archived"}
            onClick={() => setPermTarget(row)}
            className="rounded border border-borderSubtle bg-elevated px-2.5 py-1 text-[11px] font-medium text-ink hover:border-borderStrong disabled:opacity-40"
          >
            Permissions
          </button>
          <button
            type="button"
            disabled={isMutating || row.status === "archived"}
            onClick={() => setArchiveTarget(row)}
            className="rounded border border-rose-600/30 bg-rose-500/10 px-2.5 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-500/20 disabled:opacity-40 dark:text-rose-300"
          >
            Archive
          </button>
        </div>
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
            Knowledge Document Management
          </h1>
          <p className="mt-1 text-xs text-inkMuted">
            Upload, govern access permissions, and manage document versions.
            Restricted document contents remain hidden without an explicit
            grant.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setUploadOpen(true)}
          className="rounded-md bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent/90"
        >
          Upload Document
        </button>
      </header>

      {feedback ? (
        <div
          role="status"
          className={`rounded-md border px-3.5 py-2.5 text-xs ${
            feedback.tone === "success"
              ? "border-teal-600/30 bg-teal-500/10 text-teal-800 dark:text-teal-200"
              : "border-rose-600/30 bg-rose-500/10 text-rose-700 dark:text-rose-300"
          }`}
        >
          {feedback.message}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by title or filename..."
            aria-label="Search knowledge documents"
            className="w-64 rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs text-ink"
          />
          <label className="inline-flex items-center gap-2 text-xs text-inkMuted">
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => {
                const checked = e.target.checked;
                setIncludeArchived(checked);
                updateParams({ include_archived: checked });
              }}
              className="h-4 w-4 rounded border-borderStrong"
            />
            Show archived & non-ready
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
        title="Knowledge Repository"
        subtitle={`${total} document record(s)`}
        badgeLabel="Admin Governance"
        columns={columns}
        rows={filteredRows}
        rowKey={(r) => r.id}
        isLoading={isLoading}
        error={error}
        emptyTitle="No documents uploaded yet"
        emptyDescription="Upload a PDF or TXT document to index it for enterprise RAG."
      />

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

      <DocumentUploadModal
        open={uploadOpen}
        submitting={isMutating}
        onClose={() => setUploadOpen(false)}
        onSubmit={async (input) => {
          const created = await uploadDocument(input);
          setFeedback({
            tone: "success",
            message: `Uploaded and indexed "${created.title}" (v${created.version}).`,
          });
          return created;
        }}
      />

      <DocumentPermissionsModal
        key={permTarget?.id ?? "closed"}
        document={permTarget}
        submitting={isMutating}
        onClose={() => setPermTarget(null)}
        onSubmit={async (docId, payload) => {
          const updated = await updatePermissions(docId, payload);
          setFeedback({
            tone: "success",
            message: `Updated permissions for "${updated.title}".`,
          });
          return updated;
        }}
      />

      {archiveTarget ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="Confirm document archive"
        >
          <div className="w-full max-w-md rounded-lg border border-borderSubtle bg-surface p-5 shadow-elevated">
            <h2 className="text-base font-semibold text-ink">
              Archive Document?
            </h2>
            <p className="mt-2 text-xs text-inkMuted">
              Archiving <strong>{archiveTarget.title}</strong> removes it from
              active Knowledge Base search and RAG citations.
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                disabled={isMutating}
                onClick={() => setArchiveTarget(null)}
                className="rounded-md border border-borderSubtle bg-elevated px-3.5 py-1.5 text-xs font-medium text-ink"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={isMutating}
                onClick={() => void confirmArchive()}
                className="rounded-md bg-rose-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {isMutating ? "Archiving..." : "Confirm Archive"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
