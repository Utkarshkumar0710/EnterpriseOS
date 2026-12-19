import type { ReactNode } from "react";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";

export interface TableColumn<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  align?: "left" | "right";
  nowrap?: boolean;
}

export function DataTable<T>({
  title,
  subtitle,
  columns,
  rows,
  rowKey,
  isLoading = false,
  error = null,
  emptyTitle = "No records found",
  emptyDescription = "No demonstration items match the current view.",
  badgeLabel = "Synthetic Preview",
  onRowClick,
}: {
  title: string;
  subtitle?: string;
  columns: TableColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  isLoading?: boolean;
  error?: string | null;
  emptyTitle?: string;
  emptyDescription?: string;
  badgeLabel?: string;
  onRowClick?: (row: T) => void;
}) {
  return (
    <section className="rounded-lg border border-borderSubtle bg-surface shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borderSubtle px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          {subtitle ? (
            <p className="text-xs text-inkMuted">{subtitle}</p>
          ) : null}
        </div>
        <span className="rounded-md border border-borderSubtle bg-elevated px-2 py-0.5 text-[11px] font-medium text-inkSubtle">
          {badgeLabel}
        </span>
      </div>

      {isLoading ? (
        <div className="p-4">
          <LoadingState label="Loading preview table..." />
        </div>
      ) : error ? (
        <div className="p-4">
          <ErrorState title="Unable to load table" message={error} />
        </div>
      ) : rows.length === 0 ? (
        <div className="p-4">
          <EmptyState title={emptyTitle} description={emptyDescription} />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-borderSubtle bg-elevated text-[11px] font-semibold uppercase tracking-wider text-inkSubtle">
                {columns.map((col) => (
                  <th
                    key={col.key}
                    className={`px-4 py-2.5 whitespace-nowrap ${
                      col.align === "right" ? "text-right" : "text-left"
                    }`}
                  >
                    {col.header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-borderSubtle">
              {rows.map((row) => (
                <tr
                  key={rowKey(row)}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  onKeyDown={
                    onRowClick
                      ? (e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onRowClick(row);
                          }
                        }
                      : undefined
                  }
                  tabIndex={onRowClick ? 0 : undefined}
                  className={`transition-colors hover:bg-elevated/60 ${
                    onRowClick ? "cursor-pointer focus:bg-elevated/80 focus:outline-none" : ""
                  }`}
                >
                  {columns.map((col) => (
                    <td
                      key={col.key}
                      className={`px-4 py-3 text-xs text-ink tabular-nums ${
                        col.align === "right" ? "text-right" : "text-left"
                      } ${col.nowrap ? "whitespace-nowrap" : ""}`}
                    >
                      {col.render(row)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
