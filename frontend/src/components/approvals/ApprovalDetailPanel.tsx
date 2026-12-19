import { useEffect, useRef, useState } from "react";
import { ErrorState, LoadingState } from "@/components/StateViews";
import {
  AccessLevelBadge,
  AccessRequestStatusBadge,
  ApprovalStatusBadge,
  MockGrantBadge,
} from "@/components/approvals/ApprovalStatusBadges";
import type {
  ApprovalDecisionChoice,
  ApprovalDecisionResultResponse,
  ApprovalRequestDetailResponse,
} from "@/types/approvals";

interface ApprovalDetailPanelProps {
  detail: ApprovalRequestDetailResponse | null;
  currentUserId: string | null;
  isLoading: boolean;
  isDeciding: boolean;
  errorMessage: string | null;
  lastDecisionResult: ApprovalDecisionResultResponse | null;
  onClose: () => void;
  onRefreshDetail?: (approvalId: string) => Promise<void> | void;
  pollIntervalMs?: number;
  maxPollAttempts?: number;
  onDecide: (
    approvalId: string,
    decision: ApprovalDecisionChoice,
    reason: string,
  ) => Promise<ApprovalDecisionResultResponse | null>;
}

function formatTimestamp(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const dt = new Date(iso);
  return Number.isNaN(dt.getTime()) ? iso : dt.toLocaleString();
}

export function ApprovalDetailPanel({
  detail,
  currentUserId,
  isLoading,
  isDeciding,
  errorMessage,
  lastDecisionResult,
  onClose,
  onRefreshDetail,
  pollIntervalMs = 3000,
  maxPollAttempts = 10,
  onDecide,
}: ApprovalDetailPanelProps) {
  const [reason, setReason] = useState("");
  const [pendingConfirm, setPendingConfirm] =
    useState<ApprovalDecisionChoice | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [pollingTimedOutForId, setPollingTimedOutForId] = useState<string | null>(
    null,
  );
  const refreshInFlightRef = useRef(false);

  const detailId = detail?.id ?? null;
  const detailStatus = detail?.status ?? null;
  const accessStatus = detail?.access_request_status ?? null;
  const hasGrant = detail?.grant !== null && detail?.grant !== undefined;
  const shouldPollProvisioning =
    Boolean(onRefreshDetail) &&
    detailId !== null &&
    detailStatus === "approved" &&
    !hasGrant &&
    (accessStatus === "approved" || accessStatus === "execution_pending");
  const pollingTimedOut =
    shouldPollProvisioning && pollingTimedOutForId === detailId;

  useEffect(() => {
    if (!shouldPollProvisioning || !detailId || !onRefreshDetail) {
      return;
    }
    let cancelled = false;
    let attempts = 0;
    const timer = window.setInterval(() => {
      if (cancelled || refreshInFlightRef.current) {
        return;
      }
      if (attempts >= maxPollAttempts) {
        window.clearInterval(timer);
        setPollingTimedOutForId(detailId);
        return;
      }
      attempts += 1;
      refreshInFlightRef.current = true;
      Promise.resolve(onRefreshDetail(detailId))
        .catch(() => {
          // Hook surfaces safe error messages; bounded loop continues or stops on terminal state.
        })
        .finally(() => {
          refreshInFlightRef.current = false;
        });
    }, pollIntervalMs);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [shouldPollProvisioning, detailId, onRefreshDetail, pollIntervalMs, maxPollAttempts]);

  async function handleManualRefresh() {
    if (!detail || !onRefreshDetail || refreshInFlightRef.current) {
      return;
    }
    refreshInFlightRef.current = true;
    setIsRefreshing(true);
    setPollingTimedOutForId(null);
    try {
      await onRefreshDetail(detail.id);
    } finally {
      refreshInFlightRef.current = false;
      setIsRefreshing(false);
    }
  }

  if (!detail && !isLoading) {
    return null;
  }

  const isSelfRequest =
    detail !== null &&
    currentUserId !== null &&
    detail.requester_user_id === currentUserId;
  const canDecide =
    detail !== null &&
    detail.status === "pending" &&
    detail.access_request_status === "pending" &&
    !isSelfRequest;

  async function handleConfirmDecision() {
    if (!detail || !pendingConfirm || isDeciding) {
      return;
    }
    const trimmed = reason.trim();
    if (trimmed.length < 3) {
      setValidationError("Decision reason must be at least 3 characters.");
      return;
    }
    setValidationError(null);
    const res = await onDecide(detail.id, pendingConfirm, trimmed);
    if (res) {
      setPendingConfirm(null);
      setReason("");
    }
  }

  return (
    <section
      className="rounded-xl border border-borderSubtle bg-surface p-5 shadow-card"
      aria-label="Approval detail"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-borderSubtle pb-3">
        <div>
          <h2 className="text-base font-semibold text-ink">
            Approval Request Details
          </h2>
          {detail ? (
            <p className="mt-0.5 font-mono text-xs text-inkMuted">
              Approval ID: {detail.id}
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {detail && onRefreshDetail ? (
            <button
              type="button"
              onClick={() => void handleManualRefresh()}
              disabled={isLoading || isDeciding || isRefreshing}
              aria-label="Refresh approval execution status"
              className="rounded-md border border-borderStrong bg-elevated px-2.5 py-1 text-xs font-medium text-ink hover:bg-surface disabled:opacity-50"
            >
              {isRefreshing ? "Refreshing..." : "Refresh Status"}
            </button>
          ) : null}
          <button
            type="button"
            onClick={onClose}
            disabled={isDeciding}
            className="rounded-md border border-borderSubtle px-2.5 py-1 text-xs text-inkMuted hover:bg-elevated hover:text-ink disabled:opacity-50"
          >
            Close
          </button>
        </div>
      </div>

      {isLoading ? (
        <div className="mt-4">
          <LoadingState label="Loading approval details..." />
        </div>
      ) : detail ? (
        <div className="mt-4 space-y-4">
          {errorMessage ? (
            <ErrorState title="Decision error" message={errorMessage} />
          ) : null}
          {validationError ? (
            <ErrorState title="Validation error" message={validationError} />
          ) : null}

          {lastDecisionResult ? (
            <div className="rounded-lg border border-teal-600/25 bg-teal-500/10 px-3 py-2 text-xs text-teal-800 dark:text-teal-200">
              {lastDecisionResult.replayed
                ? "Idempotent replay: existing decision and execution state returned."
                : `Decision recorded (${lastDecisionResult.approval_request.status}).`}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <ApprovalStatusBadge status={detail.status} />
            <AccessRequestStatusBadge status={detail.access_request_status} />
            <AccessLevelBadge level={detail.requested_access_level} />
          </div>

          <dl className="grid grid-cols-1 gap-3 rounded-lg border border-borderSubtle bg-elevated/40 p-4 text-xs sm:grid-cols-2">
            <div>
              <dt className="text-inkSubtle">Requester</dt>
              <dd className="mt-0.5 font-medium text-ink">
                {detail.requester_name} ({detail.requester_email})
              </dd>
            </div>
            <div>
              <dt className="text-inkSubtle">Resource</dt>
              <dd className="mt-0.5 font-mono font-medium text-ink">
                {detail.resource_identifier}
              </dd>
            </div>
            <div>
              <dt className="text-inkSubtle">Submitted</dt>
              <dd className="mt-0.5 text-ink">
                {formatTimestamp(detail.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-inkSubtle">Expires</dt>
              <dd className="mt-0.5 text-ink">
                {formatTimestamp(detail.expires_at)}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-inkSubtle">Business Justification</dt>
              <dd className="mt-0.5 whitespace-pre-wrap text-ink">
                {detail.business_justification}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-inkSubtle">Canonical Parameter Hash</dt>
              <dd className="mt-0.5 break-all font-mono text-[11px] text-inkMuted">
                {detail.parameter_hash}
              </dd>
            </div>
          </dl>

          {detail.decision ? (
            <div className="rounded-lg border border-borderSubtle bg-elevated/40 p-4 text-xs">
              <p className="font-semibold text-ink">
                Immutable Approval Decision ({detail.decision.decision})
              </p>
              <p className="mt-1 text-inkMuted">
                Reason: {detail.decision.reason}
              </p>
              <p className="mt-1 text-inkSubtle">
                Recorded: {formatTimestamp(detail.decision.created_at)}
              </p>
            </div>
          ) : null}

          {detail.status === "approved" &&
          !detail.grant &&
          detail.access_request_status === "approved" ? (
            <div
              role="status"
              aria-live="polite"
              className="rounded-lg border border-blue-600/25 bg-blue-500/10 px-3 py-2 text-xs text-blue-800 dark:text-blue-200"
            >
              <p className="font-semibold">Approved — provisioning queued</p>
              <p className="mt-0.5">
                Approval is recorded and queued for asynchronous provisioning.
                Access is not active until a grant is confirmed.
              </p>
              {pollingTimedOut ? (
                <p className="mt-1 text-inkMuted">
                  Automatic status polling paused — use Refresh Status to check
                  again.
                </p>
              ) : null}
            </div>
          ) : null}

          {detail.status === "approved" &&
          !detail.grant &&
          detail.access_request_status === "execution_pending" ? (
            <div
              role="status"
              aria-live="polite"
              className="rounded-lg border border-amber-600/25 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200"
            >
              <p className="font-semibold">Provisioning in progress</p>
              <p className="mt-0.5">
                Execution is currently in progress. Access is not active until a
                grant is confirmed.
              </p>
              {pollingTimedOut ? (
                <p className="mt-1 text-inkMuted">
                  Automatic status polling paused — use Refresh Status to check
                  again.
                </p>
              ) : null}
            </div>
          ) : null}

          {detail.access_request_status === "execution_failed" ? (
            <div
              role="alert"
              className="rounded-lg border border-rose-600/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-800 dark:text-rose-200"
            >
              <p className="font-semibold">Provisioning failed</p>
              <p className="mt-0.5">
                No active access grant was created. Contact an IT Administrator
                to review or requeue this request.
              </p>
            </div>
          ) : null}

          {detail.grant ? (
            <div
              role="status"
              aria-live="polite"
              className="rounded-lg border border-borderSubtle bg-elevated/40 p-4 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold text-ink">
                  {detail.grant.status === "active"
                    ? "Access granted — Execution Record"
                    : "Access Execution Record"}
                </p>
                <MockGrantBadge isMock={detail.grant.is_mock} />
              </div>
              <p className="mt-1 text-inkMuted">
                Status: {detail.grant.status} · Grant ID:{" "}
                <span className="font-mono">
                  {detail.grant.external_grant_id ?? detail.grant.id}
                </span>
              </p>
              {detail.grant.is_mock ? (
                <p className="mt-1 text-inkSubtle">
                  Simulated by OfflineMockAccessProvisioner — no real external
                  permissions were provisioned.
                </p>
              ) : null}
            </div>
          ) : null}

          {isSelfRequest && detail.status === "pending" ? (
            <div className="rounded-lg border border-amber-600/25 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200">
              Self-approval is prohibited. Another authorized reviewer must
              decide your request.
            </div>
          ) : null}

          {canDecide ? (
            <div className="space-y-3 border-t border-borderSubtle pt-4">
              <div>
                <label
                  htmlFor="approval-decision-reason"
                  className="block text-xs font-medium text-ink"
                >
                  Decision Reason (required)
                </label>
                <textarea
                  id="approval-decision-reason"
                  rows={2}
                  maxLength={2000}
                  value={reason}
                  onChange={(e) => {
                    setReason(e.target.value);
                    setValidationError(null);
                  }}
                  disabled={isDeciding}
                  placeholder="Provide justification for approving or rejecting (min 3 chars)..."
                  className="mt-1 w-full rounded-lg border border-borderStrong bg-canvas px-3 py-2 text-sm text-ink placeholder:text-inkSubtle focus:border-accent focus:outline-none"
                />
              </div>

              {pendingConfirm ? (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-borderStrong bg-elevated p-3">
                  <p className="text-xs font-medium text-ink">
                    Confirm{" "}
                    <span className="font-semibold uppercase">
                      {pendingConfirm}
                    </span>{" "}
                    decision? This action is immutable.
                  </p>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setPendingConfirm(null)}
                      disabled={isDeciding}
                      className="rounded-md border border-borderStrong bg-surface px-3 py-1 text-xs font-medium text-ink hover:bg-elevated disabled:opacity-50"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleConfirmDecision()}
                      disabled={isDeciding}
                      className={`rounded-md px-3 py-1 text-xs font-semibold text-white disabled:opacity-50 ${
                        pendingConfirm === "approved"
                          ? "bg-teal-600 hover:bg-teal-700"
                          : "bg-rose-600 hover:bg-rose-700"
                      }`}
                    >
                      {isDeciding
                        ? "Processing..."
                        : `Confirm ${pendingConfirm === "approved" ? "Approve" : "Reject"}`}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={isDeciding}
                    onClick={() => {
                      if (reason.trim().length < 3) {
                        setValidationError(
                          "Decision reason must be at least 3 characters.",
                        );
                        return;
                      }
                      setValidationError(null);
                      setPendingConfirm("approved");
                    }}
                    className="rounded-lg bg-teal-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-teal-700 disabled:opacity-50"
                  >
                    Approve Request
                  </button>
                  <button
                    type="button"
                    disabled={isDeciding}
                    onClick={() => {
                      if (reason.trim().length < 3) {
                        setValidationError(
                          "Decision reason must be at least 3 characters.",
                        );
                        return;
                      }
                      setValidationError(null);
                      setPendingConfirm("rejected");
                    }}
                    className="rounded-lg border border-rose-600/40 bg-rose-500/10 px-4 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-500/20 disabled:opacity-50 dark:text-rose-300"
                  >
                    Reject Request
                  </button>
                </div>
              )}
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
