import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/hooks/useAuth";
import { ApiError } from "@/lib/apiClient";
import {
  listConversationMessages,
  listConversations,
  sendAssistantMessage,
} from "@/lib/assistantApi";
import type {
  AssistantAgentName,
  AssistantMessageResponse,
  AssistantTurnResponse,
  ConversationSummaryResponse,
  WorkflowExecutionStatus,
} from "@/types/assistant";

interface PendingAttempt {
  conversationId: string | null;
  message: string;
  idempotencyKey: string;
}

export interface AssistantTurnMetadata {
  workflowExecutionId: string;
  status: WorkflowExecutionStatus;
  selectedAgent: AssistantAgentName | null;
  replayed: boolean;
  errorCode: string | null;
}

function formatAssistantError(err: unknown): {
  message: string;
  retryable: boolean;
  isConflict: boolean;
} {
  if (err instanceof ApiError) {
    if (err.status === 401) {
      return {
        message: "Your session has expired. Please sign in again.",
        retryable: false,
        isConflict: false,
      };
    }
    if (err.status === 403) {
      return {
        message: err.message || "You are not authorized to perform this action.",
        retryable: false,
        isConflict: false,
      };
    }
    if (err.status === 404) {
      return {
        message: "The selected conversation could not be found.",
        retryable: false,
        isConflict: false,
      };
    }
    if (err.status === 409) {
      return {
        message:
          "A previous request with this submission key is still in progress or failed. Conversation state has been refreshed.",
        retryable: false,
        isConflict: true,
      };
    }
    if (err.status === 422) {
      return {
        message: err.message || "Please check your message and try again.",
        retryable: false,
        isConflict: false,
      };
    }
    if (err.status === 503) {
      return {
        message:
          err.message ||
          "Assistant workflow service is temporarily unavailable. You can safely retry.",
        retryable: true,
        isConflict: false,
      };
    }
    return {
      message: err.message || "Unable to reach the Assistant service.",
      retryable: err.status >= 500,
      isConflict: false,
    };
  }
  return {
    message:
      "Network error while contacting the Assistant. You can safely retry.",
    retryable: true,
    isConflict: false,
  };
}

export function useAssistant() {
  const { user } = useAuth();
  const activeUserId = user?.id ?? null;

  const [trackedUserId, setTrackedUserId] = useState<string | null>(
    activeUserId,
  );
  const [conversations, setConversations] = useState<
    ConversationSummaryResponse[]
  >([]);
  const [activeConversationId, setActiveConversationId] = useState<
    string | null
  >(null);
  const [messages, setMessages] = useState<AssistantMessageResponse[]>([]);
  const [lastTurn, setLastTurn] = useState<AssistantTurnMetadata | null>(null);

  const [isLoadingConversations, setIsLoadingConversations] = useState(false);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);
  const [isSending, setIsSending] = useState(false);

  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [canRetrySend, setCanRetrySend] = useState(false);
  const [pendingAttempt, setPendingAttempt] = useState<PendingAttempt | null>(
    null,
  );

  const sendingRef = useRef(false);
  const userIdRef = useRef<string | null>(activeUserId);

  // Reset all assistant state immediately when authenticated user changes or logs out
  if (trackedUserId !== activeUserId) {
    setTrackedUserId(activeUserId);
    setConversations([]);
    setActiveConversationId(null);
    setMessages([]);
    setLastTurn(null);
    setErrorMessage(null);
    setCanRetrySend(false);
    setPendingAttempt(null);
    setIsSending(false);
    setIsLoadingMessages(false);
    setIsLoadingConversations(false);
  }

  const loadConversations = useCallback(async () => {
    if (!userIdRef.current) {
      return;
    }
    setIsLoadingConversations(true);
    try {
      const page = await listConversations({ limit: 30, offset: 0 });
      if (userIdRef.current === activeUserId) {
        setConversations(page.items);
      }
    } catch (err) {
      if (userIdRef.current === activeUserId) {
        const formatted = formatAssistantError(err);
        setErrorMessage(formatted.message);
      }
    } finally {
      if (userIdRef.current === activeUserId) {
        setIsLoadingConversations(false);
      }
    }
  }, [activeUserId]);

  const loadMessages = useCallback(
    async (conversationId: string) => {
      if (!userIdRef.current) {
        return;
      }
      setIsLoadingMessages(true);
      setErrorMessage(null);
      try {
        const res = await listConversationMessages(conversationId, {
          limit: 100,
          offset: 0,
        });
        if (userIdRef.current === activeUserId) {
          setMessages(res.items);
        }
      } catch (err) {
        if (userIdRef.current === activeUserId) {
          const formatted = formatAssistantError(err);
          setErrorMessage(formatted.message);
        }
      } finally {
        if (userIdRef.current === activeUserId) {
          setIsLoadingMessages(false);
        }
      }
    },
    [activeUserId],
  );

  useEffect(() => {
    userIdRef.current = activeUserId;
    sendingRef.current = false;
    if (activeUserId === null) {
      return;
    }
    let cancelled = false;
    listConversations({ limit: 30, offset: 0 })
      .then((page) => {
        if (!cancelled && userIdRef.current === activeUserId) {
          setConversations(page.items);
        }
      })
      .catch((err) => {
        if (!cancelled && userIdRef.current === activeUserId) {
          const formatted = formatAssistantError(err);
          setErrorMessage(formatted.message);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeUserId]);

  const selectConversation = useCallback(
    async (conversationId: string) => {
      if (sendingRef.current) {
        return;
      }
      setActiveConversationId(conversationId);
      setLastTurn(null);
      setErrorMessage(null);
      setCanRetrySend(false);
      setPendingAttempt(null);
      await loadMessages(conversationId);
    },
    [loadMessages],
  );

  const startNewConversation = useCallback(() => {
    if (sendingRef.current) {
      return;
    }
    setActiveConversationId(null);
    setMessages([]);
    setLastTurn(null);
    setErrorMessage(null);
    setCanRetrySend(false);
    setPendingAttempt(null);
  }, []);

  const executeAttempt = useCallback(
    async (attempt: PendingAttempt): Promise<AssistantTurnResponse | null> => {
      if (!userIdRef.current || sendingRef.current) {
        return null;
      }
      sendingRef.current = true;
      setIsSending(true);
      setErrorMessage(null);
      setCanRetrySend(false);

      const requestOwnerId = userIdRef.current;

      try {
        const turn = await sendAssistantMessage({
          conversation_id: attempt.conversationId,
          message: attempt.message,
          idempotency_key: attempt.idempotencyKey,
        });
        if (userIdRef.current !== requestOwnerId) {
          return null;
        }

        setPendingAttempt(null);
        setActiveConversationId(turn.conversation_id);
        setLastTurn({
          workflowExecutionId: turn.workflow_execution_id,
          status: turn.status,
          selectedAgent: turn.selected_agent,
          replayed: turn.replayed,
          errorCode: turn.error_code,
        });

        await Promise.all([
          loadMessages(turn.conversation_id),
          loadConversations(),
        ]);
        return turn;
      } catch (err) {
        if (userIdRef.current !== requestOwnerId) {
          return null;
        }
        const formatted = formatAssistantError(err);
        setErrorMessage(formatted.message);

        if (formatted.isConflict) {
          // Never auto-generate a new idempotency key after 409; reconcile state first.
          setCanRetrySend(false);
          setPendingAttempt(null);
          if (attempt.conversationId) {
            await loadMessages(attempt.conversationId);
          }
          await loadConversations();
        } else if (formatted.retryable) {
          setPendingAttempt(attempt);
          setCanRetrySend(true);
        } else {
          setPendingAttempt(null);
          setCanRetrySend(false);
        }
        return null;
      } finally {
        sendingRef.current = false;
        setIsSending(false);
      }
    },
    [loadConversations, loadMessages],
  );

  const sendMessage = useCallback(
    async (rawMessage: string): Promise<AssistantTurnResponse | null> => {
      const trimmed = rawMessage.trim();
      if (!trimmed || sendingRef.current || !userIdRef.current) {
        return null;
      }
      const attempt: PendingAttempt = {
        conversationId: activeConversationId,
        message: trimmed,
        idempotencyKey: crypto.randomUUID(),
      };
      setPendingAttempt(attempt);
      return executeAttempt(attempt);
    },
    [activeConversationId, executeAttempt],
  );

  const retryLastMessage = useCallback(async (): Promise<AssistantTurnResponse | null> => {
    if (!pendingAttempt || !canRetrySend || sendingRef.current) {
      return null;
    }
    return executeAttempt(pendingAttempt);
  }, [canRetrySend, executeAttempt, pendingAttempt]);

  return {
    conversations,
    activeConversationId,
    messages,
    lastTurn,
    isLoadingConversations,
    isLoadingMessages,
    isSending,
    errorMessage,
    canRetrySend,
    pendingMessage: pendingAttempt?.message ?? null,
    loadConversations,
    selectConversation,
    startNewConversation,
    sendMessage,
    retryLastMessage,
  };
}
