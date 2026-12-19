import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/hooks/useAuth";
import { ApiError } from "@/lib/apiClient";
import {
  createAccessRequest,
  decideApproval,
  getAccessRequest,
  getApproval,
  listAccessRequests,
  listApprovals,
  listRequestableResources,
} from "@/lib/approvalsApi";
import type {
  AccessRequestCreateInput,
  AccessRequestDetailResponse,
  AccessRequestResponse,
  ApprovalDecisionChoice,
  ApprovalDecisionResultResponse,
  ApprovalRequestDetailResponse,
  ApprovalRequestSummaryResponse,
  RequestableResource,
} from "@/types/approvals";

export function formatApprovalApiError(err: unknown): {
  message: string;
  status: number | null;
} {
  if (err instanceof ApiError) {
    if (err.status === 401) {
      return {
        message: "Your session has expired. Please sign in again.",
        status: 401,
      };
    }
    if (err.status === 403) {
      return {
        message:
          err.message || "You are not authorized to perform this action.",
        status: 403,
      };
    }
    if (err.status === 404) {
      return {
        message: "The requested record was not found or is not accessible.",
        status: 404,
      };
    }
    if (err.status === 409) {
      return {
        message:
          err.message ||
          "This request has already been decided, expired, or conflicts with an earlier submission.",
        status: 409,
      };
    }
    if (err.status === 422) {
      return {
        message: err.message || "Please check your input and try again.",
        status: 422,
      };
    }
    if (err.status === 503) {
      return {
        message:
          err.message ||
          "Policy or provisioning service is temporarily unavailable. Please retry.",
        status: 503,
      };
    }
    return {
      message: err.message || "Request failed.",
      status: err.status,
    };
  }
  return {
    message: "Network error while contacting EnterpriseOS.",
    status: null,
  };
}

export function useAccessRequests(options?: { statusFilter?: string }) {
  const { user } = useAuth();
  const activeUserId = user?.id ?? null;
  const statusFilter = options?.statusFilter;

  const [trackedUserId, setTrackedUserId] = useState<string | null>(
    activeUserId,
  );
  const [resources, setResources] = useState<RequestableResource[]>([]);
  const [requests, setRequests] = useState<AccessRequestResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [selectedDetail, setSelectedDetail] =
    useState<AccessRequestDetailResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);

  const submittingRef = useRef(false);
  const userIdRef = useRef<string | null>(activeUserId);

  if (trackedUserId !== activeUserId) {
    setTrackedUserId(activeUserId);
    setResources([]);
    setRequests([]);
    setTotal(0);
    setSelectedDetail(null);
    setErrorMessage(null);
    setDetailError(null);
  }

  const refresh = useCallback(async () => {
    if (!userIdRef.current) {
      return;
    }
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const [resCatalog, reqPage] = await Promise.all([
        listRequestableResources(),
        listAccessRequests({ status: statusFilter, limit: 50, offset: 0 }),
      ]);
      if (userIdRef.current === activeUserId) {
        setResources(resCatalog.items);
        setRequests(reqPage.items);
        setTotal(reqPage.total);
      }
    } catch (err) {
      if (userIdRef.current === activeUserId) {
        setErrorMessage(formatApprovalApiError(err).message);
      }
    } finally {
      if (userIdRef.current === activeUserId) {
        setIsLoading(false);
      }
    }
  }, [activeUserId, statusFilter]);

  useEffect(() => {
    userIdRef.current = activeUserId;
    submittingRef.current = false;
    if (!activeUserId) {
      return;
    }
    let cancelled = false;
    Promise.all([
      listRequestableResources(),
      listAccessRequests({ status: statusFilter, limit: 50, offset: 0 }),
    ])
      .then(([resCatalog, reqPage]) => {
        if (!cancelled && userIdRef.current === activeUserId) {
          setResources(resCatalog.items);
          setRequests(reqPage.items);
          setTotal(reqPage.total);
        }
      })
      .catch((err) => {
        if (!cancelled && userIdRef.current === activeUserId) {
          setErrorMessage(formatApprovalApiError(err).message);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeUserId, statusFilter]);

  const openDetail = useCallback(
    async (requestId: string) => {
      if (!userIdRef.current) {
        return;
      }
      setIsLoadingDetail(true);
      setDetailError(null);
      try {
        const detail = await getAccessRequest(requestId);
        if (userIdRef.current === activeUserId) {
          setSelectedDetail(detail);
        }
      } catch (err) {
        if (userIdRef.current === activeUserId) {
          setDetailError(formatApprovalApiError(err).message);
        }
      } finally {
        if (userIdRef.current === activeUserId) {
          setIsLoadingDetail(false);
        }
      }
    },
    [activeUserId],
  );

  const submitRequest = useCallback(
    async (
      payload: Omit<AccessRequestCreateInput, "idempotency_key"> & {
        idempotency_key?: string;
      },
    ): Promise<AccessRequestResponse | null> => {
      if (submittingRef.current || !userIdRef.current) {
        return null;
      }
      submittingRef.current = true;
      setIsSubmitting(true);
      try {
        const created = await createAccessRequest({
          ...payload,
          idempotency_key: payload.idempotency_key ?? crypto.randomUUID(),
        });
        await refresh();
        return created;
      } finally {
        submittingRef.current = false;
        setIsSubmitting(false);
      }
    },
    [refresh],
  );

  return {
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
    clearDetail: () => setSelectedDetail(null),
    submitRequest,
  };
}

export function useApprovals(options?: { statusFilter?: string }) {
  const { user } = useAuth();
  const activeUserId = user?.id ?? null;
  const statusFilter = options?.statusFilter;

  const [trackedUserId, setTrackedUserId] = useState<string | null>(
    activeUserId,
  );
  const [approvals, setApprovals] = useState<ApprovalRequestSummaryResponse[]>(
    [],
  );
  const [total, setTotal] = useState(0);
  const [selectedDetail, setSelectedDetail] =
    useState<ApprovalRequestDetailResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [isDeciding, setIsDeciding] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [lastDecisionResult, setLastDecisionResult] =
    useState<ApprovalDecisionResultResponse | null>(null);

  const decidingRef = useRef(false);
  const pendingDecisionKeyRef = useRef<{
    approvalId: string;
    decision: ApprovalDecisionChoice;
    key: string;
  } | null>(null);
  const userIdRef = useRef<string | null>(activeUserId);
  const selectedIdRef = useRef<string | null>(null);
  const detailSeqRef = useRef(0);
  const detailRefreshInFlightRef = useRef(false);

  if (trackedUserId !== activeUserId) {
    setTrackedUserId(activeUserId);
    setApprovals([]);
    setTotal(0);
    setSelectedDetail(null);
    setErrorMessage(null);
    setErrorStatus(null);
    setDecisionError(null);
    setLastDecisionResult(null);
  }

  const refresh = useCallback(async () => {
    if (!userIdRef.current) {
      return;
    }
    setIsLoading(true);
    setErrorMessage(null);
    setErrorStatus(null);
    try {
      const page = await listApprovals({
        status: statusFilter,
        limit: 50,
        offset: 0,
      });
      if (userIdRef.current === activeUserId) {
        setApprovals(page.items);
        setTotal(page.total);
      }
    } catch (err) {
      if (userIdRef.current === activeUserId) {
        const formatted = formatApprovalApiError(err);
        setErrorMessage(formatted.message);
        setErrorStatus(formatted.status);
      }
    } finally {
      if (userIdRef.current === activeUserId) {
        setIsLoading(false);
      }
    }
  }, [activeUserId, statusFilter]);

  useEffect(() => {
    userIdRef.current = activeUserId;
    decidingRef.current = false;
    pendingDecisionKeyRef.current = null;
    if (!activeUserId) {
      return;
    }
    let cancelled = false;
    listApprovals({ status: statusFilter, limit: 50, offset: 0 })
      .then((page) => {
        if (!cancelled && userIdRef.current === activeUserId) {
          setApprovals(page.items);
          setTotal(page.total);
        }
      })
      .catch((err) => {
        if (!cancelled && userIdRef.current === activeUserId) {
          const formatted = formatApprovalApiError(err);
          setErrorMessage(formatted.message);
          setErrorStatus(formatted.status);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeUserId, statusFilter]);

  const openApproval = useCallback(
    async (approvalId: string) => {
      if (!userIdRef.current) {
        return;
      }
      selectedIdRef.current = approvalId;
      const reqSeq = ++detailSeqRef.current;
      setIsLoadingDetail(true);
      setDecisionError(null);
      setLastDecisionResult(null);
      try {
        const detail = await getApproval(approvalId);
        if (
          userIdRef.current === activeUserId &&
          selectedIdRef.current === approvalId &&
          detailSeqRef.current === reqSeq
        ) {
          setSelectedDetail(detail);
        }
      } catch (err) {
        if (
          userIdRef.current === activeUserId &&
          selectedIdRef.current === approvalId &&
          detailSeqRef.current === reqSeq
        ) {
          setDecisionError(formatApprovalApiError(err).message);
        }
      } finally {
        if (
          userIdRef.current === activeUserId &&
          detailSeqRef.current === reqSeq
        ) {
          setIsLoadingDetail(false);
        }
      }
    },
    [activeUserId],
  );

  const refreshDetail = useCallback(
    async (approvalId: string) => {
      if (!userIdRef.current || detailRefreshInFlightRef.current) {
        return;
      }
      detailRefreshInFlightRef.current = true;
      selectedIdRef.current = approvalId;
      const reqSeq = ++detailSeqRef.current;
      setDecisionError(null);
      try {
        const detail = await getApproval(approvalId);
        if (
          userIdRef.current === activeUserId &&
          selectedIdRef.current === approvalId &&
          detailSeqRef.current === reqSeq
        ) {
          setSelectedDetail(detail);
        }
      } catch (err) {
        if (
          userIdRef.current === activeUserId &&
          selectedIdRef.current === approvalId &&
          detailSeqRef.current === reqSeq
        ) {
          setDecisionError(formatApprovalApiError(err).message);
        }
      } finally {
        detailRefreshInFlightRef.current = false;
      }
    },
    [activeUserId],
  );

  const submitDecision = useCallback(
    async (
      approvalId: string,
      decision: ApprovalDecisionChoice,
      reason: string,
    ): Promise<ApprovalDecisionResultResponse | null> => {
      if (decidingRef.current || !userIdRef.current) {
        return null;
      }
      decidingRef.current = true;
      setIsDeciding(true);
      setDecisionError(null);

      // Reuse same idempotency key on transient retry for the exact same decision
      const existingPending = pendingDecisionKeyRef.current;
      const idempotencyKey =
        existingPending &&
        existingPending.approvalId === approvalId &&
        existingPending.decision === decision
          ? existingPending.key
          : crypto.randomUUID();
      pendingDecisionKeyRef.current = {
        approvalId,
        decision,
        key: idempotencyKey,
      };

      try {
        const result = await decideApproval(approvalId, {
          decision,
          reason: reason.trim(),
          idempotency_key: idempotencyKey,
        });
        pendingDecisionKeyRef.current = null;
        if (userIdRef.current === activeUserId) {
          setSelectedDetail(result.approval_request);
          setLastDecisionResult(result);
        }
        await refresh();
        return result;
      } catch (err) {
        const formatted = formatApprovalApiError(err);
        if (userIdRef.current === activeUserId) {
          setDecisionError(formatted.message);
        }
        // Clear pending key on terminal 403/404/409/422; keep on 503/network for safe replay
        if (
          formatted.status !== null &&
          formatted.status !== 503 &&
          formatted.status < 500
        ) {
          pendingDecisionKeyRef.current = null;
        }
        if (formatted.status === 409) {
          await refresh();
        }
        return null;
      } finally {
        decidingRef.current = false;
        setIsDeciding(false);
      }
    },
    [activeUserId, refresh],
  );

  return {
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
    clearDetail: () => {
      selectedIdRef.current = null;
      detailSeqRef.current += 1;
      setSelectedDetail(null);
      setDecisionError(null);
      setLastDecisionResult(null);
    },
    submitDecision,
  };
}
