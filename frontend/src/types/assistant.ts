import type { RAGCitationResponse } from "@/types/knowledge";

export type AssistantAgentName =
  | "knowledge_agent"
  | "it_support_agent"
  | "access_request_agent";

export type WorkflowExecutionStatus =
  | "pending"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "failed"
  | "cancelled";

export interface AssistantMessageRequest {
  conversation_id?: string | null;
  message: string;
  idempotency_key: string;
}

export interface AssistantMessageResponse {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  citations: RAGCitationResponse[] | null;
  created_at: string;
}

export interface AssistantTurnResponse {
  conversation_id: string;
  workflow_execution_id: string;
  status: WorkflowExecutionStatus;
  selected_agent: AssistantAgentName | null;
  replayed: boolean;
  assistant_message: AssistantMessageResponse;
  citations: RAGCitationResponse[];
  error_code: string | null;
}

export interface ConversationSummaryResponse {
  id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedConversationsResponse {
  items: ConversationSummaryResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface ConversationMessagesResponse {
  conversation_id: string;
  items: AssistantMessageResponse[];
}

export interface ToolExecutionSummaryResponse {
  id: string;
  agent_name: string;
  tool_name: string;
  outcome: string;
  latency_ms: number | null;
  created_at: string;
  completed_at: string | null;
}

export interface WorkflowStatusResponse {
  id: string;
  conversation_id: string;
  status: WorkflowExecutionStatus;
  selected_agent: AssistantAgentName | null;
  error_code: string | null;
  started_at: string;
  completed_at: string | null;
  tool_executions: ToolExecutionSummaryResponse[];
}
