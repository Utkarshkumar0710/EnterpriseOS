import { apiRequest, type ApiRequestOptions } from "@/lib/apiClient";
import type {
  AssistantMessageRequest,
  AssistantTurnResponse,
  ConversationMessagesResponse,
  PaginatedConversationsResponse,
  WorkflowStatusResponse,
} from "@/types/assistant";

type ClientOptions = Pick<ApiRequestOptions, "baseUrl" | "fetchImpl" | "signal">;

export async function sendAssistantMessage(
  payload: AssistantMessageRequest,
  options?: ClientOptions,
): Promise<AssistantTurnResponse> {
  return apiRequest<AssistantTurnResponse>("/assistant/messages", {
    method: "POST",
    body: payload,
    auth: true,
    ...options,
  });
}

export async function listConversations(
  params?: { limit?: number; offset?: number },
  options?: ClientOptions,
): Promise<PaginatedConversationsResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params?.offset !== undefined) {
    query.set("offset", String(params.offset));
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<PaginatedConversationsResponse>(
    `/assistant/conversations${suffix}`,
    {
      method: "GET",
      auth: true,
      ...options,
    },
  );
}

export async function listConversationMessages(
  conversationId: string,
  params?: { limit?: number; offset?: number },
  options?: ClientOptions,
): Promise<ConversationMessagesResponse> {
  const query = new URLSearchParams();
  if (params?.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params?.offset !== undefined) {
    query.set("offset", String(params.offset));
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<ConversationMessagesResponse>(
    `/assistant/conversations/${encodeURIComponent(conversationId)}/messages${suffix}`,
    {
      method: "GET",
      auth: true,
      ...options,
    },
  );
}

export async function getWorkflowStatus(
  workflowExecutionId: string,
  options?: ClientOptions,
): Promise<WorkflowStatusResponse> {
  return apiRequest<WorkflowStatusResponse>(
    `/assistant/workflows/${encodeURIComponent(workflowExecutionId)}`,
    {
      method: "GET",
      auth: true,
      ...options,
    },
  );
}
