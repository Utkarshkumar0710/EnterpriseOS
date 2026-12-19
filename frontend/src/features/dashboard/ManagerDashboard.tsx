import { useState } from "react";
import { Link } from "react-router-dom";
import { ActivityFeed } from "@/components/ActivityFeed";
import { ApprovalQueue } from "@/components/ApprovalQueue";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { KpiCard } from "@/components/KpiCard";
import { ErrorState } from "@/components/StateViews";
import { StatusBadge } from "@/components/StatusBadge";
import {
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import {
  MANAGER_ACTIVITY,
  MANAGER_APPROVAL_HISTORY,
  MANAGER_APPROVALS,
  MANAGER_KPIS,
  MANAGER_TEAM_REQUESTS,
} from "@/features/dashboard/mockData";
import { useTickets } from "@/hooks/useTickets";
import { filterWorkflowRequests } from "@/lib/filters";
import type { WorkflowRequestRow } from "@/types/operations";
import type { TicketSummaryResponse } from "@/types/tickets";

const TEAM_COLUMNS: TableColumn<WorkflowRequestRow>[] = [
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
  {
    key: "requester",
    header: "Team Member",
    nowrap: true,
    render: (r) => r.requester,
  },
  {
    key: "summary",
    header: "Request",
    render: (r) => <span className="text-inkMuted">{r.summary}</span>,
  },
  {
    key: "status",
    header: "Workflow Status",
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

const STATUS_FILTERS = [
  "All",
  "Pending Approval",
  "Waiting for Employee",
  "Completed",
];

const TEAM_TICKET_COLUMNS: TableColumn<TicketSummaryResponse>[] = [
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
    key: "requester",
    header: "Requester",
    nowrap: true,
    render: (r) => r.requester.full_name,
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
];

export function ManagerDashboard({ searchQuery }: { searchQuery: string }) {
  const [statusFilter, setStatusFilter] = useState("All");
  const {
    items: teamTickets,
    listLoading: ticketsLoading,
    listError: ticketsError,
    refreshList: refreshTickets,
  } = useTickets({
    initialParams: { limit: 5, offset: 0 },
  });
  const filteredRows = filterWorkflowRequests(
    MANAGER_TEAM_REQUESTS,
    searchQuery,
    statusFilter,
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">
          Manager Operations Overview
        </h1>
        <p className="text-sm text-inkMuted">
          Team workload, human-in-the-loop approval queue, and departmental
          workflow visibility.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {MANAGER_KPIS.map((metric) => (
          <KpiCard key={metric.id} metric={metric} />
        ))}
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-ink">
              Team Support Tickets
            </h2>
            <StatusBadge label="Live Data" tone="success" />
          </div>
          <Link
            to="/manager/tickets"
            className="rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong"
          >
            View All
          </Link>
        </div>

        {ticketsError ? (
          <ErrorState
            title="Unable to load team support tickets"
            message={ticketsError}
            onRetry={refreshTickets}
          />
        ) : (
          <DataTable
            title="Latest Direct-Report Support Tickets"
            subtitle="Read-only live tickets within your direct-report scope"
            badgeLabel="Live Data"
            columns={TEAM_TICKET_COLUMNS}
            rows={teamTickets}
            rowKey={(r) => r.id}
            isLoading={ticketsLoading}
            emptyTitle="No team support tickets yet"
            emptyDescription="No support tickets are currently in your direct-report scope."
          />
        )}
      </div>

      <ApprovalQueue
        title="Pending Human Approvals (Engineering Direct Reports)"
        items={MANAGER_APPROVALS}
      />

      <div
        className="flex flex-wrap items-center gap-2"
        role="group"
        aria-label="Filter team requests by status"
      >
        <span className="text-xs font-medium text-inkMuted">
          Filter status:
        </span>
        {STATUS_FILTERS.map((status) => (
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
            title="Team Requests &amp; Workflow Status"
            subtitle="Direct-report requests (internal IT notes excluded)"
            columns={TEAM_COLUMNS}
            rows={filteredRows}
            rowKey={(r) => r.id}
            emptyTitle="No matching team requests"
            emptyDescription="Adjust the status filter or top-bar search query."
          />
        </div>
        <ActivityFeed title="Team Activity" events={MANAGER_ACTIVITY} />
      </div>

      <section className="rounded-lg border border-borderSubtle bg-surface shadow-card">
        <div className="flex items-center justify-between border-b border-borderSubtle px-4 py-3">
          <h2 className="text-sm font-semibold text-ink">
            Recent Approval History
          </h2>
          <span className="text-[11px] font-medium text-inkSubtle">
            Immutable Decision Preview
          </span>
        </div>
        <ul className="divide-y divide-borderSubtle">
          {MANAGER_APPROVAL_HISTORY.map((item) => (
            <li
              key={item.id}
              className="flex flex-col gap-1.5 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
            >
              <div>
                <p className="text-xs text-ink">
                  <span className="whitespace-nowrap font-mono font-semibold text-blue-600 dark:text-blue-400">
                    {item.requestNumber}
                  </span>{" "}
                  · <span className="font-medium">{item.requester}</span>{" "}
                  requested{" "}
                  <span className="font-mono text-inkMuted">
                    {item.resource}
                  </span>
                </p>
                <p className="text-xs text-inkSubtle">{item.reason}</p>
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge
                  label={item.decision}
                  tone={item.decision === "Approved" ? "success" : "danger"}
                />
                <span className="whitespace-nowrap text-xs tabular-nums text-inkSubtle">
                  {item.decidedAt}
                </span>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
