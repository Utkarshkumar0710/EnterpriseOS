import { Link } from "react-router-dom";
import { PolicyDecisionChart, WorkflowVolumeChart } from "@/components/Charts";
import { ActivityFeed } from "@/components/ActivityFeed";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { GovernancePipeline } from "@/components/GovernancePipeline";
import { KpiCard } from "@/components/KpiCard";
import { ErrorState } from "@/components/StateViews";
import { BackendHealthBadge, StatusBadge } from "@/components/StatusBadge";
import {
  TicketPriorityBadge,
  TicketStatusBadge,
} from "@/components/tickets/TicketBadges";
import {
  ADMIN_ACTIVITY,
  ADMIN_COMPLIANCE,
  ADMIN_DEPARTMENTS,
  ADMIN_GOVERNANCE_PIPELINE,
  ADMIN_KPIS,
  ADMIN_OPA_SEGMENTS,
  ADMIN_REQUESTS,
  ADMIN_WORKFLOW_STATS,
  ADMIN_WORKFLOW_VOLUME_7D,
} from "@/features/dashboard/mockData";
import { useAuth } from "@/hooks/useAuth";
import { useTickets } from "@/hooks/useTickets";
import { filterWorkflowRequests } from "@/lib/filters";
import type {
  BackendHealthStatus,
  WorkflowRequestRow,
} from "@/types/operations";
import type { TicketSummaryResponse } from "@/types/tickets";

const REQUEST_COLUMNS: TableColumn<WorkflowRequestRow>[] = [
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
    header: "Requester",
    nowrap: true,
    render: (r) => r.requester,
  },
  {
    key: "department",
    header: "Dept",
    nowrap: true,
    render: (r) => r.department,
  },
  {
    key: "category",
    header: "Category",
    nowrap: true,
    render: (r) => r.category,
  },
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

const ADMIN_RECENT_TICKET_COLUMNS: TableColumn<TicketSummaryResponse>[] = [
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

export function AdminDashboard({
  healthStatus,
  lastCheckedAt,
  onRefreshHealth,
  searchQuery,
}: {
  healthStatus: BackendHealthStatus;
  lastCheckedAt: string | null;
  onRefreshHealth: () => void;
  searchQuery: string;
}) {
  const { user } = useAuth();
  const isItAdminMember = Boolean(
    user?.departments.some((d) => d.department_code === "IT"),
  );
  const {
    items: recentTickets,
    total: totalTickets,
    listLoading: ticketsLoading,
    listError: ticketsError,
    refreshList: refreshTickets,
  } = useTickets({
    initialParams: { limit: 5, offset: 0 },
    autoFetch: isItAdminMember,
  });

  const filteredRequests = filterWorkflowRequests(ADMIN_REQUESTS, searchQuery);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            Administrator Operations Command Center
          </h1>
          <p className="text-sm text-inkMuted">
            Executive governance, multi-agent workflow telemetry, policy
            posture, and live system health.
          </p>
        </div>
        <BackendHealthBadge status={healthStatus} onRefresh={onRefreshHealth} />
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {ADMIN_KPIS.map((metric) => (
          <KpiCard key={metric.id} metric={metric} />
        ))}
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-ink">
              IT Support Overview
            </h2>
            <StatusBadge label="Live Data" tone="success" />
          </div>
          <div className="flex items-center gap-3">
            {isItAdminMember ? (
              <span className="rounded-md border border-borderSubtle bg-surface px-2.5 py-1 font-mono text-xs text-ink">
                Total Tickets: {totalTickets}
              </span>
            ) : null}
            <Link
              to="/admin/tickets"
              className="rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong"
            >
              Open IT Service Desk
            </Link>
          </div>
        </div>

        {!isItAdminMember ? (
          <div className="rounded-lg border border-borderSubtle bg-surface p-4 text-xs text-inkMuted shadow-card">
            Company-wide IT Support Overview metrics are available only to
            Administrators with active IT department membership.
          </div>
        ) : ticketsError ? (
          <ErrorState
            title="Unable to load IT Support Overview"
            message={ticketsError}
            onRetry={refreshTickets}
          />
        ) : (
          <DataTable
            title="Recent IT Support Tickets"
            subtitle={`Showing up to 5 latest tickets · ${totalTickets} total in PostgreSQL`}
            badgeLabel="Live Data"
            columns={ADMIN_RECENT_TICKET_COLUMNS}
            rows={recentTickets}
            rowKey={(r) => r.id}
            isLoading={ticketsLoading}
            emptyTitle="No support tickets recorded"
            emptyDescription="Submitted IT support tickets will appear here."
          />
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <WorkflowVolumeChart
            title="Workflow Volume & Completion (7d)"
            subtitle="Daily orchestrated requests by outcome (synthetic demonstration series)"
            data={ADMIN_WORKFLOW_VOLUME_7D}
          />
        </div>
        <PolicyDecisionChart
          title="OPA Policy Decision Overview"
          segments={ADMIN_OPA_SEGMENTS}
        />
      </div>

      <GovernancePipeline
        title="AI Orchestration & Security Governance Pipeline"
        subtitle="Visualization foundation — backend enforcement implemented progressively in Phases 2–8"
        stages={ADMIN_GOVERNANCE_PIPELINE}
      />

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-ink">
              IT Support Overview
            </h2>
            <StatusBadge label="Live Data" tone="success" />
          </div>
          <div className="flex items-center gap-3">
            {isItAdminMember ? (
              <span className="rounded-md border border-borderSubtle bg-surface px-2.5 py-1 font-mono text-xs text-ink">
                Total Tickets: {totalTickets}
              </span>
            ) : null}
            <Link
              to="/admin/tickets"
              className="rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong"
            >
              Open IT Service Desk
            </Link>
          </div>
        </div>

        {!isItAdminMember ? (
          <div className="rounded-lg border border-borderSubtle bg-surface p-4 text-xs text-inkMuted shadow-card">
            Company-wide IT Support Overview metrics are available only to
            Administrators with active IT department membership.
          </div>
        ) : ticketsError ? (
          <ErrorState
            title="Unable to load IT Support Overview"
            message={ticketsError}
            onRetry={refreshTickets}
          />
        ) : (
          <DataTable
            title="Recent IT Support Tickets"
            subtitle={`Showing up to 5 latest tickets · ${totalTickets} total in PostgreSQL`}
            badgeLabel="Live Data"
            columns={ADMIN_RECENT_TICKET_COLUMNS}
            rows={recentTickets}
            rowKey={(r) => r.id}
            isLoading={ticketsLoading}
            emptyTitle="No support tickets recorded"
            emptyDescription="Submitted IT support tickets will appear here."
          />
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <section className="rounded-lg border border-borderSubtle bg-surface p-4 shadow-card">
          <div className="flex items-center justify-between border-b border-borderSubtle pb-3">
            <h2 className="text-sm font-semibold text-ink">
              System Health Summary
            </h2>
            <span className="text-[11px] tabular-nums text-inkSubtle">
              {lastCheckedAt ? `Checked ${lastCheckedAt}` : "Live probe"}
            </span>
          </div>
          <dl className="mt-3 space-y-2.5 text-xs">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-inkMuted">FastAPI (/api/v1/health/live)</dt>
              <dd>
                <BackendHealthBadge status={healthStatus} compact />
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-inkMuted">PostgreSQL 16 + pgvector</dt>
              <dd>
                <StatusBadge label="Infra Provisioned (1.2.1)" tone="info" />
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-inkMuted">OPA Policy Engine</dt>
              <dd>
                <StatusBadge label="Default Deny Placeholder" tone="warning" />
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-inkMuted">LLM Mode</dt>
              <dd>
                <StatusBadge label="Offline Mock (Default)" tone="neutral" />
              </dd>
            </div>
          </dl>
        </section>

        <section className="rounded-lg border border-borderSubtle bg-surface p-4 shadow-card">
          <div className="flex items-center justify-between border-b border-borderSubtle pb-3">
            <h2 className="text-sm font-semibold text-ink">
              Agent Activity &amp; Performance
            </h2>
            <span className="text-[11px] text-inkSubtle">Synthetic</span>
          </div>
          <ul className="mt-3 space-y-2 text-xs">
            {ADMIN_WORKFLOW_STATS.map((row) => (
              <li
                key={row.agent}
                className="flex items-center justify-between rounded-md border border-borderSubtle bg-elevated px-3 py-2"
              >
                <div>
                  <p className="font-medium text-ink">{row.agent}</p>
                  <p className="text-[11px] tabular-nums text-inkSubtle">
                    Avg latency {row.avgLatency}
                  </p>
                </div>
                <span className="font-mono font-semibold tabular-nums text-blue-600 dark:text-blue-400">
                  {row.runs} runs
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="rounded-lg border border-borderSubtle bg-surface p-4 shadow-card">
          <div className="flex items-center justify-between border-b border-borderSubtle pb-3">
            <h2 className="text-sm font-semibold text-ink">
              Compliance &amp; Workforce (200)
            </h2>
            <span className="text-[11px] text-inkSubtle">Synthetic Org</span>
          </div>
          <ul className="mt-3 space-y-2 text-xs">
            {ADMIN_COMPLIANCE.slice(0, 2).map((item) => (
              <li
                key={item.id}
                className="flex items-center justify-between gap-2"
              >
                <span className="font-medium text-ink">{item.control}</span>
                <StatusBadge label={item.status} tone={item.tone} />
              </li>
            ))}
          </ul>
          <div className="mt-3 border-t border-borderSubtle pt-3">
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-inkSubtle">
              Departments (Simulated)
            </p>
            <div className="grid grid-cols-2 gap-1.5 text-[11px]">
              {ADMIN_DEPARTMENTS.map((dept) => (
                <div
                  key={dept.name}
                  className="flex items-center justify-between rounded-md border border-borderSubtle bg-elevated px-2.5 py-1.5"
                >
                  <span className="truncate text-inkMuted">{dept.name}</span>
                  <span className="font-mono font-medium tabular-nums text-ink">
                    {dept.headcount}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-ink">
              IT Support Overview
            </h2>
            <StatusBadge label="Live Data" tone="success" />
          </div>
          <div className="flex items-center gap-3">
            {isItAdminMember ? (
              <span className="rounded-md border border-borderSubtle bg-surface px-2.5 py-1 font-mono text-xs text-ink">
                Total Tickets: {totalTickets}
              </span>
            ) : null}
            <Link
              to="/admin/tickets"
              className="rounded-md border border-borderSubtle bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-borderStrong"
            >
              Open IT Service Desk
            </Link>
          </div>
        </div>

        {!isItAdminMember ? (
          <div className="rounded-lg border border-borderSubtle bg-surface p-4 text-xs text-inkMuted shadow-card">
            Company-wide IT Support Overview metrics are available only to
            Administrators with active IT department membership.
          </div>
        ) : ticketsError ? (
          <ErrorState
            title="Unable to load IT Support Overview"
            message={ticketsError}
            onRetry={refreshTickets}
          />
        ) : (
          <DataTable
            title="Recent IT Support Tickets"
            subtitle={`Showing up to 5 latest tickets · ${totalTickets} total in PostgreSQL`}
            badgeLabel="Live Data"
            columns={ADMIN_RECENT_TICKET_COLUMNS}
            rows={recentTickets}
            rowKey={(r) => r.id}
            isLoading={ticketsLoading}
            emptyTitle="No support tickets recorded"
            emptyDescription="Submitted IT support tickets will appear here."
          />
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <DataTable
            title="Workflow Execution &amp; Request Table"
            subtitle={
              searchQuery
                ? `Filtered by "${searchQuery}" (${filteredRequests.length} matching)`
                : "Access requests and IT support tickets across departments"
            }
            columns={REQUEST_COLUMNS}
            rows={filteredRequests}
            rowKey={(r) => r.id}
            emptyTitle="No matching workflow requests"
            emptyDescription="Try clearing the search filter in the top bar."
          />
        </div>
        <ActivityFeed
          title="Recent Governance &amp; Audit Activity"
          events={ADMIN_ACTIVITY}
        />
      </div>
    </div>
  );
}
