import { useEffect, useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ErrorState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import { AdminTicketDetailPanel } from "@/components/tickets/AdminTicketDetailPanel";
import {
  TicketCategoryLabel,
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import { useAuth } from "@/hooks/useAuth";
import { useTickets } from "@/hooks/useTickets";
import { ApiError } from "@/lib/apiClient";
import { formatTicketTimestamp } from "@/lib/ticketFormatters";
import { listActiveItAdmins } from "@/lib/ticketsApi";
import type {
  ItAdminUserSummary,
  TicketCategory,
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

const CATEGORY_OPTIONS: Array<{ value: TicketCategory | ""; label: string }> = [
  { value: "", label: "All Categories" },
  { value: "hardware", label: "Hardware" },
  { value: "software", label: "Software" },
  { value: "network", label: "Network" },
  { value: "account_access", label: "Account Access" },
  { value: "email", label: "Email" },
  { value: "other", label: "Other" },
];

const ADMIN_TICKET_COLUMNS: TableColumn<TicketSummaryResponse>[] = [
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
    key: "assignee",
    header: "Assignee",
    nowrap: true,
    render: (row) => (
      <span className="text-xs text-inkMuted">
        {row.assignee ? row.assignee.full_name : "Unassigned"}
      </span>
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

export function AdminTicketsPage() {
  const { user } = useAuth();
  const isItAdminMember = Boolean(
    user?.departments.some((d) => d.department_code === "IT"),
  );

  const [searchInput, setSearchInput] = useState("");
  const [mobileDetailActive, setMobileDetailActive] = useState(false);
  const [itAdmins, setItAdmins] = useState<ItAdminUserSummary[]>([]);
  const [itAdminsLoading, setItAdminsLoading] = useState(isItAdminMember);
  const [itAdminsError, setItAdminsError] = useState<string | null>(null);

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
    mutating,
    mutationError,
    assignTicket,
    updatePriority,
    updateStatus,
    addComment,
  } = useTickets({
    initialParams: { limit: PAGE_SIZE, offset: 0 },
    autoFetch: isItAdminMember,
  });

  useEffect(() => {
    if (!isItAdminMember) {
      return;
    }
    const controller = new AbortController();
    listActiveItAdmins({ signal: controller.signal })
      .then((admins) => {
        if (!controller.signal.aborted) {
          setItAdmins(admins);
          setItAdminsError(null);
          setItAdminsLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        const message =
          err instanceof ApiError
            ? err.message
            : "Unable to load active IT Administrators.";
        setItAdminsError(message);
        setItAdminsLoading(false);
      });

    return () => {
      controller.abort();
    };
  }, [isItAdminMember]);

  if (!isItAdminMember) {
    return (
      <div className="space-y-6">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-ink">
              IT Service Desk
            </h1>
            <StatusBadge label="IT Department Required" tone="warning" />
          </div>
          <p className="mt-1 text-sm text-inkMuted">
            Global IT Service Desk management is restricted to active
            Administrators in the IT department.
          </p>
        </div>

        <ErrorState
          title="IT Department Membership Required"
          message="Your administrator account does not hold an active IT department membership. Contact an IT Administrator if you require Service Desk access."
        />
      </div>
    );
  }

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
              IT Service Desk
            </h1>
            <StatusBadge label="Live Data" tone="success" />
          </div>
          <p className="mt-1 text-sm text-inkMuted">
            Triage, assign, prioritize, and resolve enterprise IT support
            tickets.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 rounded-lg border border-borderSubtle bg-surface p-4 shadow-card sm:grid-cols-2 lg:grid-cols-6">
        <div className="sm:col-span-2">
          <label htmlFor="admin-tickets-search" className="sr-only">
            Search tickets
          </label>
          <input
            id="admin-tickets-search"
            type="search"
            value={searchInput}
            onChange={(e) => handleSearchApply(e.target.value)}
            placeholder="Search by ticket number, title, or description..."
            className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs text-ink placeholder:text-inkSubtle focus:border-primary focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="admin-tickets-status" className="sr-only">
            Filter by status
          </label>
          <select
            id="admin-tickets-status"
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
          <label htmlFor="admin-tickets-priority" className="sr-only">
            Filter by priority
          </label>
          <select
            id="admin-tickets-priority"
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

        <div>
          <label htmlFor="admin-tickets-category" className="sr-only">
            Filter by category
          </label>
          <select
            id="admin-tickets-category"
            value={params.category ?? ""}
            onChange={(e) =>
              setParams((prev) => ({
                ...prev,
                offset: 0,
                category: (e.target.value || undefined) as
                  | TicketCategory
                  | undefined,
              }))
            }
            className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs text-ink focus:border-primary focus:outline-none"
          >
            {CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.label} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="admin-tickets-assignee" className="sr-only">
            Filter by assignee
          </label>
          <select
            id="admin-tickets-assignee"
            value={params.assignee_id ?? ""}
            onChange={(e) =>
              setParams((prev) => ({
                ...prev,
                offset: 0,
                assignee_id: e.target.value || undefined,
              }))
            }
            className="w-full rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs text-ink focus:border-primary focus:outline-none"
          >
            <option value="">All Assignees</option>
            {itAdmins.map((admin) => (
              <option key={admin.id} value={admin.id}>
                {admin.full_name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {listError ? (
        <ErrorState
          title="Unable to load IT Service Desk tickets"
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
            title="All Support Tickets"
            subtitle={`${total} total ticket${total === 1 ? "" : "s"}`}
            badgeLabel="Live Data"
            columns={ADMIN_TICKET_COLUMNS}
            rows={items}
            rowKey={(r) => r.id}
            isLoading={listLoading}
            error={null}
            emptyTitle="No support tickets found"
            emptyDescription="Adjust your active filters or search query."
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
          <AdminTicketDetailPanel
            ticket={selectedTicket}
            itAdmins={itAdmins}
            itAdminsLoading={itAdminsLoading}
            itAdminsError={itAdminsError}
            loading={detailLoading}
            error={detailError}
            mutating={mutating}
            mutationError={mutationError}
            onAssign={assignTicket}
            onUpdatePriority={updatePriority}
            onUpdateStatus={updateStatus}
            onAddComment={addComment}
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
