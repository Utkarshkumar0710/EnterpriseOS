import { useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ErrorState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import { CreateTicketModal } from "@/components/tickets/CreateTicketModal";
import {
  TicketCategoryLabel,
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import { formatTicketTimestamp } from "@/lib/ticketFormatters";
import { TicketDetailPanel } from "@/components/tickets/TicketDetailPanel";
import { useTickets } from "@/hooks/useTickets";
import type {
  TicketPriority,
  TicketStatus,
  TicketSummaryResponse,
} from "@/types/tickets";

const PAGE_SIZE = 10;

const STATUS_OPTIONS: Array<{ value: TicketStatus | ""; label: string }> = [
  { value: "", label: "All Statuses" },
  { value: "open", label: "Open" },
  { value: "assigned", label: "Assigned" },
  { value: "in_progress", label: "In Progress" },
  { value: "waiting_for_employee", label: "Waiting for Employee" },
  { value: "resolved", label: "Resolved" },
  { value: "closed", label: "Closed" },
];

const PRIORITY_OPTIONS: Array<{ value: TicketPriority | ""; label: string }> = [
  { value: "", label: "All Priorities" },
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "critical", label: "Critical" },
];

const TICKET_COLUMNS: TableColumn<TicketSummaryResponse>[] = [
  {
    key: "ticket_number",
    header: "Ticket",
    nowrap: true,
    render: (row) => (
      <span className="font-mono text-xs font-semibold text-blue-600 dark:text-blue-400">
        TKT-{row.ticket_number}
      </span>
    ),
  },
  {
    key: "title",
    header: "Title",
    render: (row) => (
      <div>
        <p className="font-medium text-ink">{row.title}</p>
        <TicketCategoryLabel category={row.category} />
      </div>
    ),
  },
  {
    key: "priority",
    header: "Priority",
    nowrap: true,
    render: (row) => <TicketPriorityBadge priority={row.priority} />,
  },
  {
    key: "status",
    header: "Status",
    nowrap: true,
    render: (row) => <TicketStatusBadge status={row.status} />,
  },
  {
    key: "updated_at",
    header: "Updated",
    align: "right",
    nowrap: true,
    render: (row) => (
      <span className="text-xs text-inkSubtle">
        {formatTicketTimestamp(row.updated_at)}
      </span>
    ),
  },
];

export function MyTicketsPage() {
  const [createOpen, setCreateOpen] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const {
    params,
    setParams,
    items,
    total,
    listLoading,
    listError,
    refreshList,
    selectedTicket,
    detailLoading,
    detailError,
    loadTicketDetail,
    mutating,
    mutationError,
    createTicket,
    updateStatus,
    addComment,
  } = useTickets({
    initialParams: { limit: PAGE_SIZE, offset: 0 },
  });

  const currentOffset = params.offset ?? 0;
  const currentLimit = params.limit ?? PAGE_SIZE;
  const currentPage = Math.floor(currentOffset / currentLimit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / currentLimit));

  function handleSearchApply(nextQuery: string) {
    setSearchInput(nextQuery);
    setParams((prev) => ({
      ...prev,
      offset: 0,
      q: nextQuery.trim() || undefined,
    }));
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-ink">
              My Support Tickets
            </h1>
            <StatusBadge label="Live Data" tone="success" />
          </div>
          <p className="mt-1 text-sm text-inkMuted">
            Create IT support requests, post public updates, and track live
            resolution status.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="rounded-md bg-primary px-4 py-2 text-xs font-semibold text-white transition-opacity hover:opacity-90"
        >
          New Support Ticket
        </button>
      </div>

      <div className="grid grid-cols-1 gap-3 rounded-lg border border-borderSubtle bg-surface p-4 shadow-card sm:grid-cols-2 lg:grid-cols-4">
        <div className="sm:col-span-2">
          <label htmlFor="my-tickets-search" className="sr-only">
            Search tickets
          </label>
          <input
            id="my-tickets-search"
            type="search"
            value={searchInput}
            onChange={(e) => handleSearchApply(e.target.value)}
            placeholder="Search by ticket number, title, or description..."
            className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs text-ink placeholder:text-inkSubtle focus:border-primary focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="my-tickets-status" className="sr-only">
            Filter by status
          </label>
          <select
            id="my-tickets-status"
            value={params.status ?? ""}
            onChange={(e) =>
              setParams((prev) => ({
                ...prev,
                offset: 0,
                status: (e.target.value || undefined) as
                  | TicketStatus
                  | undefined,
              }))
            }
            className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs text-ink focus:border-primary focus:outline-none"
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt.label} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="my-tickets-priority" className="sr-only">
            Filter by priority
          </label>
          <select
            id="my-tickets-priority"
            value={params.priority ?? ""}
            onChange={(e) =>
              setParams((prev) => ({
                ...prev,
                offset: 0,
                priority: (e.target.value || undefined) as
                  | TicketPriority
                  | undefined,
              }))
            }
            className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs text-ink focus:border-primary focus:outline-none"
          >
            {PRIORITY_OPTIONS.map((opt) => (
              <option key={opt.label} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {listError ? (
        <ErrorState
          title="Unable to load your tickets"
          message={listError}
          onRetry={refreshList}
        />
      ) : null}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="space-y-3 xl:col-span-7">
          <DataTable
            title="Submitted Tickets"
            subtitle={`${total} total ticket${total === 1 ? "" : "s"}`}
            badgeLabel="Live Data"
            columns={TICKET_COLUMNS}
            rows={items}
            rowKey={(r) => r.id}
            isLoading={listLoading}
            error={null}
            emptyTitle="No support tickets found"
            emptyDescription="Create a new support ticket or adjust your active filters."
            onRowClick={(row) => void loadTicketDetail(row.id)}
          />

          <div className="flex items-center justify-between rounded-lg border border-borderSubtle bg-surface px-4 py-2.5 text-xs text-inkMuted">
            <span>
              Page {currentPage} of {totalPages}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={currentOffset <= 0 || listLoading}
                onClick={() =>
                  setParams((prev) => ({
                    ...prev,
                    offset: Math.max(0, (prev.offset ?? 0) - currentLimit),
                  }))
                }
                className="rounded-md border border-borderSubtle bg-elevated px-3 py-1 font-medium text-ink transition-colors hover:border-borderStrong disabled:opacity-50"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={currentOffset + currentLimit >= total || listLoading}
                onClick={() =>
                  setParams((prev) => ({
                    ...prev,
                    offset: (prev.offset ?? 0) + currentLimit,
                  }))
                }
                className="rounded-md border border-borderSubtle bg-elevated px-3 py-1 font-medium text-ink transition-colors hover:border-borderStrong disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>
        </div>

        <div className="xl:col-span-5">
          <TicketDetailPanel
            ticket={selectedTicket}
            loading={detailLoading}
            error={detailError}
            mutating={mutating}
            mutationError={mutationError}
            onAddComment={addComment}
            onUpdateStatus={updateStatus}
            onRetry={
              selectedTicket
                ? () => void loadTicketDetail(selectedTicket.id)
                : undefined
            }
          />
        </div>
      </div>

      <CreateTicketModal
        open={createOpen}
        submitting={mutating}
        onClose={() => setCreateOpen(false)}
        onSubmit={createTicket}
      />
    </div>
  );
}
