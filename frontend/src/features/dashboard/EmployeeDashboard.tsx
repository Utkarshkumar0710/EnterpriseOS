import { useState } from "react";
import { Link } from "react-router-dom";
import { ActivityFeed } from "@/components/ActivityFeed";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { GovernancePipeline } from "@/components/GovernancePipeline";
import { KpiCard } from "@/components/KpiCard";
import { ErrorState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import { CreateTicketModal } from "@/components/tickets/CreateTicketModal";
import {
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import { formatTicketTimestamp } from "@/lib/ticketFormatters";
import {
  EMPLOYEE_ACTIVITY,
  EMPLOYEE_KPIS,
  EMPLOYEE_LIFECYCLE_STAGES,
  EMPLOYEE_NOTIFICATIONS,
  EMPLOYEE_REQUESTS,
} from "@/features/dashboard/mockData";
import { useTickets } from "@/hooks/useTickets";
import { filterWorkflowRequests } from "@/lib/filters";
import type { WorkflowRequestRow } from "@/types/operations";
import type { TicketSummaryResponse } from "@/types/tickets";

const MY_REQUEST_COLUMNS: TableColumn<WorkflowRequestRow>[] = [
  {
    key: "id",
    header: "ID",
    nowrap: true,
    render: (r) => (
      <span className="font-mono text-xs font-semibold text-blue-600 dark:text-blue-400">
        {r.id}
      </span>
    ),
  },
  { key: "category", header: "Type", nowrap: true, render: (r) => r.category },
  {
    key: "summary",
    header: "Summary",
    render: (r) => <span className="text-inkMuted">{r.summary}</span>,
  },
  {
    key: "status",
    header: "Status",
    nowrap: true,
    render: (r) => <StatusBadge label={r.status} tone={r.tone} />,
  },
  {
    key: "updated",
    header: "Updated",
    align: "right",
    nowrap: true,
    render: (r) => (
      <span className="text-xs text-inkSubtle">{r.updatedAt}</span>
    ),
  },
];

const REQUEST_STATUS_FILTERS = [
  "All",
  "Pending Approval",
  "Waiting for Employee",
  "Completed",
];

const RECENT_TICKET_COLUMNS: TableColumn<TicketSummaryResponse>[] = [
  {
    key: "ticket_number",
    header: "Ticket",
    nowrap: true,
    render: (r) => (
      <span className="font-mono text-xs font-semibold text-blue-600 dark:text-blue-400">
        TKT-{r.ticket_number}
      </span>
    ),
  },
  {
    key: "title",
    header: "Title",
    render: (r) => <span className="font-medium text-ink">{r.title}</span>,
  },
  {
    key: "priority",
    header: "Priority",
    nowrap: true,
    render: (r) => <TicketPriorityBadge priority={r.priority} />,
  },
  {
    key: "status",
    header: "Status",
    nowrap: true,
    render: (r) => <TicketStatusBadge status={r.status} />,
  },
  {
    key: "updated_at",
    header: "Updated",
    align: "right",
    nowrap: true,
    render: (r) => (
      <span className="text-xs text-inkSubtle">
        {formatTicketTimestamp(r.updated_at)}
      </span>
    ),
  },
];

export function EmployeeDashboard({ searchQuery }: { searchQuery: string }) {
  const [statusFilter, setStatusFilter] = useState("All");
  const [createOpen, setCreateOpen] = useState(false);
  const {
    items: recentTickets,
    listLoading: ticketsLoading,
    listError: ticketsError,
    refreshList: refreshTickets,
    mutating: ticketMutating,
    createTicket,
  } = useTickets({
    initialParams: { limit: 5, offset: 0 },
  });
  const filteredRows = filterWorkflowRequests(
    EMPLOYEE_REQUESTS,
    searchQuery,
    statusFilter,
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">
          Employee Workspace Overview
        </h1>
        <p className="text-sm text-inkMuted">
          Track your IT tickets, software access approvals, knowledge base
          resources, and notifications.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {EMPLOYEE_KPIS.map((metric) => (
          <KpiCard key={metric.id} metric={metric} />
        ))}
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-ink">
              My Recent Support Tickets
            </h2>
            <StatusBadge label="Live Data" tone="success" />
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="rounded-md bg-primary px-3 py-1.5 text-xs font-semibold text-white transition-opacity hover:opacity-90"
            >
              New Ticket
            </button>
            <Link
              to="/tickets"
              className="rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong"
            >
              View All
            </Link>
          </div>
        </div>

        {ticketsError ? (
          <ErrorState
            title="Unable to load recent tickets"
            message={ticketsError}
            onRetry={refreshTickets}
          />
        ) : (
          <DataTable
            title="Latest Support Requests"
            subtitle="Live tickets from your PostgreSQL IT Service Desk queue"
            badgeLabel="Live Data"
            columns={RECENT_TICKET_COLUMNS}
            rows={recentTickets}
            rowKey={(r) => r.id}
            isLoading={ticketsLoading}
            emptyTitle="No support tickets yet"
            emptyDescription="Submit your first IT support ticket using the New Ticket button."
          />
        )}
      </div>

      <GovernancePipeline
        title="Active Request Lifecycle Preview (AR-0087)"
        subtitle="Demonstrates how requests pause at human approval before controlled tool execution"
        stages={EMPLOYEE_LIFECYCLE_STAGES}
      />

      <div
        className="flex flex-wrap items-center gap-2"
        role="group"
        aria-label="Filter personal requests by status"
      >
        <span className="text-xs font-medium text-inkMuted">
          Filter requests:
        </span>
        {REQUEST_STATUS_FILTERS.map((status) => (
          <button
            key={status}
            type="button"
            onClick={() => setStatusFilter(status)}
            className={`rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
              statusFilter === status
                ? "border-blue-600/35 bg-blue-500/10 text-blue-600 dark:border-blue-400/35 dark:text-blue-400"
                : "border-borderSubtle bg-surface text-inkMuted hover:border-borderStrong hover:text-ink"
            }`}
          >
            {status}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <DataTable
            title="My Tickets &amp; Access Requests"
            subtitle="Backend-confirmed status will replace synthetic items in Phases 4–7"
            columns={MY_REQUEST_COLUMNS}
            rows={filteredRows}
            rowKey={(r) => r.id}
            emptyTitle="No matching personal requests"
            emptyDescription="Adjust the status filter or top-bar search query."
          />
        </div>

        <div className="space-y-6">
          <section className="rounded-lg border border-borderSubtle bg-surface shadow-card">
            <div className="flex items-center justify-between border-b border-borderSubtle px-4 py-3">
              <h2 className="text-sm font-semibold text-ink">Notifications</h2>
              <StatusBadge label="Synthetic" tone="neutral" withDot={false} />
            </div>
            <ul className="divide-y divide-borderSubtle">
              {EMPLOYEE_NOTIFICATIONS.map((n) => (
                <li key={n.id} className="space-y-1 px-4 py-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-ink">{n.title}</p>
                    <StatusBadge label={n.time} tone={n.tone} withDot={false} />
                  </div>
                  <p className="text-xs text-inkMuted">{n.detail}</p>
                </li>
              ))}
            </ul>
          </section>

          <section className="rounded-lg border border-borderSubtle bg-surface p-4 shadow-card">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-ink">
                Knowledge Base Entry
              </h2>
              <StatusBadge label="RAG Preview" tone="info" withDot={false} />
            </div>
            <p className="mt-1.5 text-xs text-inkMuted">
              Company policies and IT runbooks will be retrieved with
              permission-filtered pgvector search in Phase 5.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Link
                to="/knowledge"
                className="rounded-md border border-blue-600/30 bg-blue-500/10 px-3 py-1.5 text-xs font-medium text-blue-600 transition-colors hover:bg-blue-500/20 dark:border-blue-400/30 dark:text-blue-400"
              >
                Open Knowledge Base Shell
              </Link>
              <Link
                to="/assistant"
                className="rounded-md border border-borderSubtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong"
              >
                Open AI Assistant Shell
              </Link>
            </div>
          </section>
        </div>
      </div>

      <ActivityFeed title="Personal Activity" events={EMPLOYEE_ACTIVITY} />

      <CreateTicketModal
        open={createOpen}
        submitting={ticketMutating}
        onClose={() => setCreateOpen(false)}
        onSubmit={createTicket}
      />
    </div>
  );
}
