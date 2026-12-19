import { useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ErrorState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import { ManagerTicketDetailPanel } from "@/components/tickets/ManagerTicketDetailPanel";
import {
  TicketCategoryLabel,
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import { useTickets } from "@/hooks/useTickets";
import { formatTicketTimestamp } from "@/lib/ticketFormatters";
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

const MANAGER_TICKET_COLUMNS: TableColumn<TicketSummaryResponse>[] = [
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
    key: "requester",
    header: "Requester",
    render: (row) => (
      <div>
        <p className="font-medium text-ink">{row.requester.full_name}</p>
        <p className="font-mono text-[11px] text-inkSubtle">
          {row.requester.employee_code}
        </p>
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
    key: "created_at",
    header: "Created",
    nowrap: true,
    render: (row) => (
      <span className="text-xs text-inkSubtle">
        {formatTicketTimestamp(row.created_at)}
      </span>
    ),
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

export function ManagerTicketsPage() {
  const [searchInput, setSearchInput] = useState("");
  const [mobileDetailActive, setMobileDetailActive] = useState(false);

  const {
    params,
    setParams,
    items,
    total,
    listLoading,
    listError,
    refreshList,
    selectedTicket,
    setSelectedTicket,
    detailLoading,
    detailError,
    loadTicketDetail,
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

  function handleSelectTicket(row: TicketSummaryResponse) {
    setMobileDetailActive(true);
    void loadTicketDetail(row.id);
  }

  function handleBackToList() {
    setMobileDetailActive(false);
    setSelectedTicket(null);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-ink">
              Team Support Tickets
            </h1>
            <StatusBadge label="Live Data" tone="success" />
          </div>
          <p className="mt-1 text-sm text-inkMuted">
            View support tickets within your direct-report scope.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 rounded-lg border border-borderSubtle bg-surface p-4 shadow-card sm:grid-cols-2 lg:grid-cols-4">
        <div className="sm:col-span-2">
          <label htmlFor="manager-tickets-search" className="sr-only">
            Search team tickets
          </label>
          <input
            id="manager-tickets-search"
            type="search"
            value={searchInput}
            onChange={(e) => handleSearchApply(e.target.value)}
            placeholder="Search by ticket number, title, or description..."
            className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs text-ink placeholder:text-inkSubtle focus:border-primary focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="manager-tickets-status" className="sr-only">
            Filter by status
          </label>
          <select
            id="manager-tickets-status"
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
          <label htmlFor="manager-tickets-priority" className="sr-only">
            Filter by priority
          </label>
          <select
            id="manager-tickets-priority"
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
          title="Unable to load team tickets"
          message={listError}
          onRetry={refreshList}
        />
      ) : null}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div
          className={`space-y-3 xl:col-span-7 ${
            mobileDetailActive ? "hidden xl:block" : "block"
          }`}
        >
          <DataTable
            title="Direct-Report &amp; Personal Tickets"
            subtitle={`${total} total ticket${total === 1 ? "" : "s"} in scope`}
            badgeLabel="Live Data"
            columns={MANAGER_TICKET_COLUMNS}
            rows={items}
            rowKey={(r) => r.id}
            isLoading={listLoading}
            error={null}
            emptyTitle="No team tickets found"
            emptyDescription="No support tickets in your direct-report scope match the current filters."
            onRowClick={handleSelectTicket}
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

        <div
          className={`xl:col-span-5 ${
            mobileDetailActive ? "block" : "hidden xl:block"
          }`}
        >
          <ManagerTicketDetailPanel
            ticket={selectedTicket}
            loading={detailLoading}
            error={detailError}
            onRetry={
              selectedTicket
                ? () => void loadTicketDetail(selectedTicket.id)
                : undefined
            }
            onBackToList={handleBackToList}
          />
        </div>
      </div>
    </div>
  );
}
