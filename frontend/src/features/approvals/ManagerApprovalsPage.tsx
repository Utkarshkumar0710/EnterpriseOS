import { useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ErrorState } from "@/components/StateViews";
import { ApprovalDetailPanel } from "@/components/approvals/ApprovalDetailPanel";
import {
  AccessLevelBadge,
  AccessRequestStatusBadge,
  ApprovalStatusBadge,
} from "@/components/approvals/ApprovalStatusBadges";
import { useApprovals } from "@/hooks/useApprovals";
import { useAuth } from "@/hooks/useAuth";
import type { ApprovalRequestSummaryResponse } from "@/types/approvals";

const FILTER_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "", label: "All approvals" },
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "expired", label: "Expired" },
];

function formatDate(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const dt = new Date(iso);
  return Number.isNaN(dt.getTime()) ? iso : dt.toLocaleString();
}

export function ManagerApprovalsPage({
  defaultStatus = "pending",
  title = "Pending Approvals",
  subtitle = "Review authorized direct-report access requests and record immutable approval decisions.",
}: {
  defaultStatus?: string;
  title?: string;
  subtitle?: string;
}) {
  const { user } = useAuth();
  const [statusFilter, setStatusFilter] = useState(defaultStatus);

  const {
    approvals,
    total,
    selectedDetail,
    isLoading,
    isLoadingDetail,
    isDeciding,
    errorMessage,
    errorStatus,
    decisionError,
    lastDecisionResult,
    refresh,
    openApproval,
    refreshDetail,
    clearDetail,
    submitDecision,
  } = useApprovals({ statusFilter: statusFilter || undefined });

  const columns: TableColumn<ApprovalRequestSummaryResponse>[] = [
    {
      key: "requester",
      header: "Requester",
      nowrap: true,
      render: (r) => (
        <div>
          <p className="text-xs font-medium text-ink">{r.requester_name}</p>
          <p className="text-[11px] text-inkMuted">{r.requester_email}</p>
        </div>
      ),
    },
    {
      key: "resource",
      header: "Resource",
      nowrap: true,
      render: (r) => (
        <span className="font-mono text-xs font-semibold text-ink">
          {r.resource_identifier}
        </span>
      ),
    },
    {
      key: "level",
      header: "Level",
      nowrap: true,
      render: (r) => <AccessLevelBadge level={r.requested_access_level} />,
    },
    {
      key: "approval_status",
      header: "Approval",
      nowrap: true,
      render: (r) => <ApprovalStatusBadge status={r.status} />,
    },
    {
      key: "exec_status",
      header: "Execution",
      nowrap: true,
      render: (r) => (
        <AccessRequestStatusBadge status={r.access_request_status} />
      ),
    },
    {
      key: "expires",
      header: "Expires",
      nowrap: true,
      render: (r) => (
        <span className="text-xs text-inkMuted">{formatDate(r.expires_at)}</span>
      ),
    },
    {
      key: "action",
      header: "Review",
      align: "right",
      nowrap: true,
      render: (r) => (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            void openApproval(r.id);
          }}
          className="rounded-md border border-borderStrong bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:bg-elevated"
        >
          Inspect
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-ink">{title}</h1>
          <p className="mt-0.5 text-xs text-inkMuted">{subtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter approvals by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-borderStrong bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none"
          >
            {FILTER_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void refresh()}
            className="rounded-lg border border-borderStrong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-elevated"
          >
            Refresh
          </button>
        </div>
      </div>

      {errorMessage ? (
        <ErrorState
          title={
            errorStatus === 403
              ? "Permission denied"
              : "Unable to load approvals"
          }
          message={errorMessage}
          onRetry={errorStatus === 403 ? undefined : () => void refresh()}
        />
      ) : null}

      <DataTable
        title={`Approval Queue (${total})`}
        subtitle="Only requests returned by authorized backend APIs are displayed."
        columns={columns}
        rows={approvals}
        rowKey={(r) => r.id}
        isLoading={isLoading}
        emptyTitle="No approval requests in this view"
        emptyDescription="There are no access approval tasks matching the selected filter."
        badgeLabel="Live Data"
        onRowClick={(r) => void openApproval(r.id)}
      />

      <ApprovalDetailPanel
        detail={selectedDetail}
        currentUserId={user?.id ?? null}
        isLoading={isLoadingDetail}
        isDeciding={isDeciding}
        errorMessage={decisionError}
        lastDecisionResult={lastDecisionResult}
        onClose={clearDetail}
        onRefreshDetail={refreshDetail}
        onDecide={submitDecision}
      />
    </div>
  );
}
