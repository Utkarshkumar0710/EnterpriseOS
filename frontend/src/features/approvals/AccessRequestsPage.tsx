import { useState } from "react";
import { DataTable, type TableColumn } from "@/components/DataTable";
import { ErrorState, LoadingState } from "@/components/StateViews";
import {
  AccessLevelBadge,
  AccessRequestStatusBadge,
  MockGrantBadge,
} from "@/components/approvals/ApprovalStatusBadges";
import { CreateAccessRequestModal } from "@/components/approvals/CreateAccessRequestModal";
import { useAccessRequests } from "@/hooks/useApprovals";
import type {
  AccessRequestResponse,
  AccessRequestStatus,
} from "@/types/approvals";

const STATUS_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "", label: "All statuses" },
  { value: "pending", label: "Pending Review" },
  { value: "executed", label: "Executed" },
  { value: "rejected", label: "Rejected" },
  { value: "expired", label: "Expired" },
  { value: "execution_failed", label: "Execution Failed" },
];

function formatDate(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const dt = new Date(iso);
  return Number.isNaN(dt.getTime()) ? iso : dt.toLocaleString();
}

export function AccessRequestsPage({
  title = "Access Requests",
  subtitle = "Submit enterprise access requests and track approval and execution status.",
}: {
  title?: string;
  subtitle?: string;
}) {
  const [statusFilter, setStatusFilter] = useState("");
  const [modalOpen, setModalOpen] = useState(false);

  const {
    resources,
    requests,
    total,
    selectedDetail,
    isLoading,
    isLoadingDetail,
    isSubmitting,
    errorMessage,
    detailError,
    refresh,
    openDetail,
    clearDetail,
    submitRequest,
  } = useAccessRequests({ statusFilter: statusFilter || undefined });

  const columns: TableColumn<AccessRequestResponse>[] = [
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
      header: "Access Level",
      nowrap: true,
      render: (r) => <AccessLevelBadge level={r.requested_access_level} />,
    },
    {
      key: "status",
      header: "Status",
      nowrap: true,
      render: (r) => (
        <AccessRequestStatusBadge status={r.status as AccessRequestStatus} />
      ),
    },
    {
      key: "created",
      header: "Submitted",
      nowrap: true,
      render: (r) => (
        <span className="text-xs text-inkMuted">{formatDate(r.created_at)}</span>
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
      header: "Details",
      align: "right",
      nowrap: true,
      render: (r) => (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            void openDetail(r.id);
          }}
          className="rounded-md border border-borderStrong bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:bg-elevated"
        >
          View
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
            aria-label="Filter access requests by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-borderStrong bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none"
          >
            {STATUS_OPTIONS.map((opt) => (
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
          <button
            type="button"
            onClick={() => setModalOpen(true)}
            className="rounded-lg bg-accent px-3.5 py-1.5 text-xs font-semibold text-white hover:opacity-90"
          >
            + Request Access
          </button>
        </div>
      </div>

      {errorMessage ? (
        <ErrorState
          title="Unable to load access requests"
          message={errorMessage}
          onRetry={() => void refresh()}
        />
      ) : null}

      <DataTable
        title={`Access Requests (${total})`}
        subtitle="Click a row to inspect approval decision and execution status."
        columns={columns}
        rows={requests}
        rowKey={(r) => r.id}
        isLoading={isLoading}
        emptyTitle="No access requests found"
        emptyDescription="Submit an access request to view its approval and execution lifecycle."
        badgeLabel="Live Data"
        onRowClick={(r) => void openDetail(r.id)}
      />

      {isLoadingDetail ? (
        <LoadingState label="Loading request details..." />
      ) : detailError ? (
        <ErrorState title="Unable to load request detail" message={detailError} />
      ) : selectedDetail ? (
        <section className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-card">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-borderSubtle pb-3">
            <div>
              <h2 className="text-base font-semibold text-ink">
                Request Details
              </h2>
              <p className="font-mono text-xs text-inkMuted">
                {selectedDetail.id}
              </p>
            </div>
            <button
              type="button"
              onClick={clearDetail}
              className="rounded-md border border-borderSubtle px-2.5 py-1 text-xs text-inkMuted hover:bg-elevated hover:text-ink"
            >
              Close
            </button>
          </div>

          <div className="mt-4 space-y-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <AccessRequestStatusBadge status={selectedDetail.status} />
              <AccessLevelBadge level={selectedDetail.requested_access_level} />
              {selectedDetail.grant ? (
                <MockGrantBadge isMock={selectedDetail.grant.is_mock} />
              ) : null}
            </div>
            <p className="text-ink">
              <span className="font-semibold">Resource:</span>{" "}
              <span className="font-mono">
                {selectedDetail.resource_identifier}
              </span>
            </p>
            <p className="text-inkMuted">
              <span className="font-semibold text-ink">Justification:</span>{" "}
              {selectedDetail.business_justification}
            </p>
            {selectedDetail.decision ? (
              <div className="rounded-lg border border-borderSubtle bg-elevated/40 p-3">
                <p className="font-semibold text-ink">
                  Decision: {selectedDetail.decision.decision}
                </p>
                <p className="mt-1 text-inkMuted">
                  Reason: {selectedDetail.decision.reason}
                </p>
              </div>
            ) : null}
            {selectedDetail.grant ? (
              <div className="rounded-lg border border-borderSubtle bg-elevated/40 p-3">
                <p className="font-semibold text-ink">
                  Grant Status: {selectedDetail.grant.status} (
                  {selectedDetail.grant.external_grant_id ??
                    selectedDetail.grant.id}
                  )
                </p>
                {selectedDetail.grant.is_mock ? (
                  <p className="mt-1 text-inkSubtle">
                    Simulated offline mock grant — no real external permissions
                    were provisioned.
                  </p>
                ) : null}
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      <CreateAccessRequestModal
        isOpen={modalOpen}
        resources={resources}
        isSubmitting={isSubmitting}
        onClose={() => setModalOpen(false)}
        onSubmit={submitRequest}
      />
    </div>
  );
}
