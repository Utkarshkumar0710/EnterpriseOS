import { useMemo, useState, type FormEvent } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ErrorState, LoadingState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import { CitationCard } from "@/components/knowledge/CitationCard";
import {
  AccessLevelBadge,
  DocumentStatusBadge,
} from "@/components/knowledge/KnowledgeBadges";
import { useKnowledgeDocuments, useKnowledgeQuery } from "@/hooks/useKnowledge";
import type {
  DocumentAccessLevel,
  DocumentSummaryResponse,
} from "@/types/knowledge";

function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

export function KnowledgeBasePage() {
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState(5);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [docSearch, setDocSearch] = useState("");
  const [accessFilter, setAccessFilter] = useState<DocumentAccessLevel | "all">(
    "all",
  );

  const { result, isQuerying, error: queryError, ask, clear } = useKnowledgeQuery();
  const {
    items,
    total,
    params,
    isLoading: docsLoading,
    error: docsError,
    updateParams,
    reload,
  } = useKnowledgeDocuments({ limit: 10, offset: 0 });

  async function handleAsk(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = question.trim();
    if (trimmed.length < 3 || trimmed.length > 1000) {
      setValidationError(
        "Please enter a question between 3 and 1000 characters.",
      );
      return;
    }
    setValidationError(null);
    await ask({ query: trimmed, top_k: topK });
  }

  function handleClear() {
    setQuestion("");
    setValidationError(null);
    clear();
  }

  const filteredDocs = useMemo(() => {
    const q = docSearch.trim().toLowerCase();
    return items.filter((doc) => {
      if (!q) {
        return true;
      }
      return (
        doc.title.toLowerCase().includes(q) ||
        doc.file_name.toLowerCase().includes(q)
      );
    });
  }, [items, docSearch]);

  const columns: TableColumn<DocumentSummaryResponse>[] = [
    {
      key: "title",
      header: "Document",
      render: (row) => (
        <div>
          <p className="font-medium text-ink">{row.title}</p>
          <p className="text-[11px] text-inkMuted">{row.file_name}</p>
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
      header: "Version",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">v{row.version}</span>
      ),
    },
    {
      key: "pages",
      header: "Pages",
      align: "right",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">{row.page_count ?? "—"}</span>
      ),
    },
    {
      key: "updated",
      header: "Updated",
      nowrap: true,
      render: (row) => (
        <span className="text-xs text-inkMuted">
          {formatDate(row.updated_at)}
        </span>
      ),
    },
  ];

  const offset = params.offset ?? 0;
  const limit = params.limit ?? 10;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-semibold tracking-tight text-ink">
          Enterprise Knowledge Base
        </h1>
        <p className="mt-1 text-xs text-inkMuted">
          Ask questions grounded in authorized company documents and browse
          available resources.
        </p>
      </header>

      <section className="rounded-lg border border-borderSubtle bg-surface p-5 shadow-card">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-ink">
              AI Knowledge Search
            </h2>
            <p className="text-xs text-inkMuted">
              Answers are strictly synthesized from documents you are authorized
              to access.
            </p>
          </div>
          {result ? (
            <div className="flex items-center gap-2">
              <StatusBadge
                label={`Confidence: ${Math.round(result.confidence * 100)}%`}
                tone={result.is_fallback ? "warning" : "success"}
              />
              <span className="text-[11px] text-inkSubtle">
                {result.latency_ms.toFixed(1)} ms
              </span>
            </div>
          ) : null}
        </div>

        <form onSubmit={handleAsk} className="mt-4 space-y-3">
          <div className="flex flex-col gap-3 sm:flex-row">
            <label htmlFor="kb-query-input" className="sr-only">
              Ask a Knowledge Base question
            </label>
            <input
              id="kb-query-input"
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              maxLength={1000}
              disabled={isQuerying}
              placeholder="Ask about security policies, VPN setup, onboarding, or IT procedures..."
              className="flex-1 rounded-md border border-borderSubtle bg-elevated px-3.5 py-2 text-sm text-ink placeholder:text-inkSubtle focus:border-accent focus:outline-none"
            />
            <div className="flex items-center gap-2">
              <label
                htmlFor="kb-topk-select"
                className="text-xs text-inkMuted whitespace-nowrap"
              >
                Sources
              </label>
              <select
                id="kb-topk-select"
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
                disabled={isQuerying}
                className="rounded-md border border-borderSubtle bg-elevated px-2.5 py-2 text-xs text-ink"
              >
                {[1, 3, 5, 8, 10].map((k) => (
                  <option key={k} value={k}>
                    Top {k}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={isQuerying}
                className="rounded-md bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent/90 disabled:opacity-50"
              >
                {isQuerying ? "Searching..." : "Ask"}
              </button>
              <button
                type="button"
                onClick={handleClear}
                disabled={isQuerying}
                className="rounded-md border border-borderSubtle bg-elevated px-3 py-2 text-xs font-medium text-ink hover:border-borderStrong disabled:opacity-50"
              >
                Clear
              </button>
            </div>
          </div>

          {validationError ? (
            <p
              role="alert"
              className="text-xs text-rose-600 dark:text-rose-400"
            >
              {validationError}
            </p>
          ) : null}
        </form>

        {isQuerying ? (
          <div className="mt-4">
            <LoadingState label="Retrieving authorized knowledge sources..." />
          </div>
        ) : queryError ? (
          <div className="mt-4">
            <ErrorState
              title="Knowledge query failed"
              message={queryError}
              onRetry={() => {
                if (question.trim().length >= 3) {
                  void ask({ query: question.trim(), top_k: topK });
                }
              }}
            />
          </div>
        ) : result ? (
          <div className="mt-5 space-y-4 border-t border-borderSubtle pt-4">
            {result.is_fallback ? (
              <div
                role="status"
                className="rounded-lg border border-amber-600/30 bg-amber-500/10 p-4 text-xs text-amber-900 dark:border-amber-400/30 dark:text-amber-200"
              >
                <p className="font-semibold">Low-Confidence Fallback</p>
                <p className="mt-1">{result.answer}</p>
              </div>
            ) : (
              <div className="rounded-lg border border-borderSubtle bg-elevated/40 p-4">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-inkSubtle">
                  Grounded Answer
                </p>
                <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-ink">
                  {result.answer}
                </p>
              </div>
            )}

            {result.citations.length > 0 ? (
              <div className="space-y-2.5">
                <p className="text-xs font-semibold text-ink">
                  Verified Citations ({result.citations.length})
                </p>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {result.citations.map((citation, idx) => (
                    <CitationCard
                      key={citation.chunk_id}
                      citation={citation}
                      index={idx + 1}
                    />
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        ) : null}
      </section>

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-1 flex-wrap items-center gap-2">
            <input
              type="search"
              value={docSearch}
              onChange={(e) => setDocSearch(e.target.value)}
              placeholder="Filter authorized documents..."
              aria-label="Filter authorized documents"
              className="w-full max-w-xs rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs text-ink"
            />
            <select
              aria-label="Filter by access level"
              value={accessFilter}
              onChange={(e) => {
                const val = e.target.value as DocumentAccessLevel | "all";
                setAccessFilter(val);
                updateParams({
                  access_level: val === "all" ? undefined : val,
                });
              }}
              className="rounded-md border border-borderSubtle bg-surface px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="all">All Access Levels</option>
              <option value="public">Public</option>
              <option value="department">Department</option>
              <option value="role">Role</option>
              <option value="restricted">Restricted</option>
            </select>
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
          title="Authorized Documents"
          subtitle={`${total} document(s) accessible with your current permissions`}
          badgeLabel="Live RBAC"
          columns={columns}
          rows={filteredDocs}
          rowKey={(r) => r.id}
          isLoading={docsLoading}
          error={docsError}
          emptyTitle="No authorized documents available"
          emptyDescription="Documents published for your role or department will appear here."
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
      </section>
    </div>
  );
}
