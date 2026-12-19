import type { RAGCitationResponse } from "@/types/knowledge";

export function CitationCard({
  citation,
  index,
}: {
  citation: RAGCitationResponse;
  index: number;
}) {
  const scorePct = Math.round(Math.max(0, Math.min(1, citation.score)) * 100);
  const pageLabel =
    citation.page_number !== null ? `Page ${citation.page_number}` : "Document";

  return (
    <article className="rounded-lg border border-borderSubtle bg-elevated/60 p-3.5 transition-colors hover:border-borderStrong">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="inline-flex h-5 min-w-5 items-center justify-center rounded bg-accent/15 px-1.5 text-[11px] font-semibold text-accent">
            [{index}]
          </span>
          <h3 className="text-xs font-semibold text-ink">
            {citation.document_title}
          </h3>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-inkMuted">
          <span>v{citation.version}</span>
          <span aria-hidden="true">·</span>
          <span>{pageLabel}</span>
          <span aria-hidden="true">·</span>
          <span className="font-medium text-ink">{scorePct}% match</span>
        </div>
      </div>
      <p className="mt-2 text-xs leading-relaxed text-inkMuted">
        {citation.snippet}
      </p>
    </article>
  );
}
