import { apiRequest, type ApiRequestOptions } from "@/lib/apiClient";
import type {
  AccessRequestCreateInput,
  AccessRequestDetailResponse,
  AccessRequestResponse,
  AccessResourceListResponse,
  ApprovalDecisionCreateRequest,
  ApprovalDecisionResultResponse,
  ApprovalRequestDetailResponse,
  PaginatedAccessRequestsResponse,
  PaginatedApprovalsResponse,
} from "@/types/approvals";

type ClientOptions = Pick<ApiRequestOptions, "baseUrl" | "fetchImpl" | "signal">;

export async function listRequestableResources(
  options?: ClientOptions,
): Promise<AccessResourceListResponse> {
  return apiRequest<AccessResourceListResponse>("/access-requests/resources", {
    method: "GET",
    auth: true,
    ...options,
  });
}

export async function createAccessRequest(
  payload: AccessRequestCreateInput,
  options?: ClientOptions,
): Promise<AccessRequestResponse> {
  return apiRequest<AccessRequestResponse>("/access-requests", {
    method: "POST",
    body: payload,
    auth: true,
    ...options,
  });
}

export async function listAccessRequests(
  params?: { status?: string; limit?: number; offset?: number },
  options?: ClientOptions,
): Promise<PaginatedAccessRequestsResponse> {
  const query = new URLSearchParams();
  if (params?.status) {
    query.set("status", params.status);
  }
  if (params?.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params?.offset !== undefined) {
    query.set("offset", String(params.offset));
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<PaginatedAccessRequestsResponse>(
    `/access-requests${suffix}`,
    {
      method: "GET",
      auth: true,
      ...options,
    },
  );
}

export async function getAccessRequest(
  requestId: string,
  options?: ClientOptions,
): Promise<AccessRequestDetailResponse> {
  return apiRequest<AccessRequestDetailResponse>(
    `/access-requests/${encodeURIComponent(requestId)}`,
    {
      method: "GET",
      auth: true,
      ...options,
    },
  );
}

export async function listApprovals(
  params?: { status?: string; limit?: number; offset?: number },
  options?: ClientOptions,
): Promise<PaginatedApprovalsResponse> {
  const query = new URLSearchParams();
  if (params?.status) {
    query.set("status", params.status);
  }
  if (params?.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params?.offset !== undefined) {
    query.set("offset", String(params.offset));
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<PaginatedApprovalsResponse>(`/approvals${suffix}`, {
    method: "GET",
    auth: true,
    ...options,
  });
}

export async function getApproval(
  approvalId: string,
  options?: ClientOptions,
): Promise<ApprovalRequestDetailResponse> {
  return apiRequest<ApprovalRequestDetailResponse>(
    `/approvals/${encodeURIComponent(approvalId)}`,
    {
      method: "GET",
      auth: true,
      ...options,
    },
  );
}

export async function decideApproval(
  approvalId: string,
  payload: ApprovalDecisionCreateRequest,
  options?: ClientOptions,
): Promise<ApprovalDecisionResultResponse> {
  return apiRequest<ApprovalDecisionResultResponse>(
    `/approvals/${encodeURIComponent(approvalId)}/decision`,
    {
      method: "POST",
      body: payload,
      auth: true,
      ...options,
    },
  );
}
