import { apiRequest } from "@/lib/apiClient";
import type {
  ItAdminUserSummary,
  PaginatedResponse,
  TicketAssignRequest,
  TicketCommentCreateRequest,
  TicketCommentResponse,
  TicketCreateRequest,
  TicketDetailResponse,
  TicketEventResponse,
  TicketListParams,
  TicketPriorityUpdateRequest,
  TicketStatusUpdateRequest,
  TicketSummaryResponse,
} from "@/types/tickets";

export interface TicketApiOptions {
  signal?: AbortSignal;
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

function buildTicketQueryString(params?: TicketListParams): string {
  if (!params) {
    return "";
  }
  const search = new URLSearchParams();
  if (params.limit !== undefined) {
    search.set("limit", String(params.limit));
  }
  if (params.offset !== undefined) {
    search.set("offset", String(params.offset));
  }
  if (params.status !== undefined) {
    search.set("status", params.status);
  }
  if (params.priority !== undefined) {
    search.set("priority", params.priority);
  }
  if (params.category !== undefined) {
    search.set("category", params.category);
  }
  if (params.assignee_id !== undefined) {
    search.set("assignee_id", params.assignee_id);
  }
  const trimmedQ = params.q?.trim();
  if (trimmedQ) {
    search.set("q", trimmedQ);
  }
  const query = search.toString();
  return query ? `?${query}` : "";
}

export async function createTicket(
  payload: TicketCreateRequest,
  options?: TicketApiOptions,
): Promise<TicketDetailResponse> {
  const body: TicketCreateRequest = {
    title: payload.title,
    description: payload.description,
    category: payload.category,
    ...(payload.priority !== undefined ? { priority: payload.priority } : {}),
    ...(payload.source !== undefined ? { source: payload.source } : {}),
    ...(payload.idempotency_key
      ? { idempotency_key: payload.idempotency_key }
      : {}),
  };

  return apiRequest<TicketDetailResponse>("/tickets", {
    method: "POST",
    body,
    signal: options?.signal,
    baseUrl: options?.baseUrl,
    fetchImpl: options?.fetchImpl,
  });
}

export async function listTickets(
  params?: TicketListParams,
  options?: TicketApiOptions,
): Promise<PaginatedResponse<TicketSummaryResponse>> {
  const qs = buildTicketQueryString(params);
  return apiRequest<PaginatedResponse<TicketSummaryResponse>>(
    `/tickets${qs}`,
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function getTicket(
  ticketId: string,
  options?: TicketApiOptions,
): Promise<TicketDetailResponse> {
  return apiRequest<TicketDetailResponse>(
    `/tickets/${encodeURIComponent(ticketId)}`,
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function assignTicket(
  ticketId: string,
  payload: TicketAssignRequest,
  options?: TicketApiOptions,
): Promise<TicketDetailResponse> {
  return apiRequest<TicketDetailResponse>(
    `/tickets/${encodeURIComponent(ticketId)}/assign`,
    {
      method: "PATCH",
      body: { assignee_id: payload.assignee_id },
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function updateTicketPriority(
  ticketId: string,
  payload: TicketPriorityUpdateRequest,
  options?: TicketApiOptions,
): Promise<TicketDetailResponse> {
  return apiRequest<TicketDetailResponse>(
    `/tickets/${encodeURIComponent(ticketId)}/priority`,
    {
      method: "PATCH",
      body: { priority: payload.priority },
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function updateTicketStatus(
  ticketId: string,
  payload: TicketStatusUpdateRequest,
  options?: TicketApiOptions,
): Promise<TicketDetailResponse> {
  return apiRequest<TicketDetailResponse>(
    `/tickets/${encodeURIComponent(ticketId)}/status`,
    {
      method: "PATCH",
      body: { status: payload.status },
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function addTicketComment(
  ticketId: string,
  payload: TicketCommentCreateRequest,
  options?: TicketApiOptions,
): Promise<TicketCommentResponse> {
  return apiRequest<TicketCommentResponse>(
    `/tickets/${encodeURIComponent(ticketId)}/comments`,
    {
      method: "POST",
      body: {
        body: payload.body,
        ...(payload.is_internal !== undefined
          ? { is_internal: payload.is_internal }
          : {}),
      },
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

export async function getTicketEvents(
  ticketId: string,
  options?: TicketApiOptions,
): Promise<TicketEventResponse[]> {
  return apiRequest<TicketEventResponse[]>(
    `/tickets/${encodeURIComponent(ticketId)}/events`,
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
}

interface ActiveDepartmentSummary {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
}

export async function listActiveItAdmins(
  options?: TicketApiOptions,
): Promise<ItAdminUserSummary[]> {
  const departments = await apiRequest<ActiveDepartmentSummary[]>(
    "/departments?is_active=true",
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
  const itDepartment = departments.find(
    (dept) => dept.is_active && dept.code.toUpperCase() === "IT",
  );
  if (!itDepartment) {
    return [];
  }
  const usersPage = await apiRequest<PaginatedResponse<ItAdminUserSummary>>(
    `/users?is_active=true&role=admin&department_id=${encodeURIComponent(itDepartment.id)}&limit=100`,
    {
      method: "GET",
      signal: options?.signal,
      baseUrl: options?.baseUrl,
      fetchImpl: options?.fetchImpl,
    },
  );
  return usersPage.items.filter((u) => u.is_active);
}
