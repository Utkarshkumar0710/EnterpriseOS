import { useState, type FormEvent, type KeyboardEvent } from "react";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { ConversationSidebar } from "@/components/assistant/ConversationSidebar";
import { MessageBubble } from "@/components/assistant/MessageBubble";
import { useAssistant } from "@/hooks/useAssistant";
import type { WorkflowExecutionStatus } from "@/types/assistant";

const MAX_MESSAGE_LENGTH = 4000;

const WORKFLOW_STATUS_LABELS: Record<
  WorkflowExecutionStatus,
  { label: string; className: string }
> = {
  pending: {
    label: "Pending",
    className: "border-borderStrong bg-elevated text-inkMuted",
  },
  running: {
    label: "Running",
    className: "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  },
  awaiting_approval: {
    label: "Awaiting Approval",
    className:
      "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  },
  completed: {
    label: "Completed",
    className:
      "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  },
  failed: {
    label: "Failed",
    className:
      "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300",
  },
  cancelled: {
    label: "Cancelled",
    className: "border-borderStrong bg-elevated text-inkMuted",
  },
};

const QUICK_PROMPTS = [
  "What is our VPN MFA policy?",
  "List my IT support tickets",
  "List available access resources",
];

export function AssistantPage() {
  const {
    conversations,
    activeConversationId,
    messages,
    lastTurn,
    isLoadingConversations,
    isLoadingMessages,
    isSending,
    errorMessage,
    canRetrySend,
    pendingMessage,
    selectConversation,
    startNewConversation,
    sendMessage,
    retryLastMessage,
  } = useAssistant();

  const [draft, setDraft] = useState("");
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  const activeConversation = conversations.find(
    (c) => c.id === activeConversationId,
  );
  const statusBadge = lastTurn
    ? WORKFLOW_STATUS_LABELS[lastTurn.status]
    : null;

  async function handleSubmit(event?: FormEvent) {
    event?.preventDefault();
    if (isSending) {
      return;
    }
    const trimmed = draft.trim();
    if (!trimmed || trimmed.length > MAX_MESSAGE_LENGTH) {
      return;
    }
    setDraft("");
    await sendMessage(trimmed);
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void handleSubmit();
    }
  }

  async function handleSelectConversation(conversationId: string) {
    setMobileDrawerOpen(false);
    await selectConversation(conversationId);
  }

  function handleNewConversation() {
    setMobileDrawerOpen(false);
    startNewConversation();
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-ink">AI Assistant</h1>
          <p className="mt-0.5 text-xs text-inkMuted">
            Governed multi-agent workspace for Knowledge Base Q&amp;A, IT
            Support tickets, and pending access requests.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full border border-borderSubtle bg-surface px-2.5 py-1 text-[11px] font-medium text-inkMuted">
            Knowledge · IT Support · Access Requests
          </span>
          {statusBadge ? (
            <span
              className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${statusBadge.className}`}
            >
              Workflow: {statusBadge.label}
            </span>
          ) : null}
          <button
            type="button"
            onClick={() => setMobileDrawerOpen((prev) => !prev)}
            className="rounded-lg border border-borderStrong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-elevated lg:hidden"
            aria-expanded={mobileDrawerOpen}
            aria-label="Toggle conversations drawer"
          >
            {mobileDrawerOpen ? "Close Conversations" : "Conversations"}
          </button>
        </div>
      </div>

      {mobileDrawerOpen ? (
        <div className="rounded-xl border border-borderSubtle bg-surface lg:hidden">
          <div className="max-h-72 overflow-y-auto">
            <ConversationSidebar
              conversations={conversations}
              activeConversationId={activeConversationId}
              isLoading={isLoadingConversations}
              disabled={isSending}
              onSelectConversation={(id) => void handleSelectConversation(id)}
              onNewConversation={handleNewConversation}
            />
          </div>
        </div>
      ) : null}

      <div className="grid min-h-[560px] grid-cols-1 overflow-hidden rounded-xl border border-borderSubtle bg-surface lg:grid-cols-[280px_1fr]">
        <aside className="hidden border-r border-borderSubtle bg-elevated/30 lg:block">
          <ConversationSidebar
            conversations={conversations}
            activeConversationId={activeConversationId}
            isLoading={isLoadingConversations}
            disabled={isSending}
            onSelectConversation={(id) => void handleSelectConversation(id)}
            onNewConversation={handleNewConversation}
          />
        </aside>

        <section className="flex flex-col bg-canvas/40">
          <div className="flex items-center justify-between border-b border-borderSubtle bg-surface px-4 py-3">
            <p className="truncate text-xs font-semibold text-ink">
              {activeConversation?.title?.trim() || "New Conversation"}
            </p>
            {lastTurn?.replayed ? (
              <span className="rounded border border-borderSubtle bg-elevated px-2 py-0.5 text-[10px] text-inkMuted">
                Idempotent Replay
              </span>
            ) : null}
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto p-4">
            {isLoadingMessages ? (
              <LoadingState label="Loading conversation messages..." />
            ) : messages.length === 0 ? (
              <div className="space-y-4">
                <EmptyState
                  title="Start a governed assistant turn"
                  description="Ask a policy question, create or check IT support tickets, or request enterprise access."
                />
                <div className="flex flex-wrap justify-center gap-2">
                  {QUICK_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      disabled={isSending}
                      onClick={() => void sendMessage(prompt)}
                      className="rounded-lg border border-borderSubtle bg-surface px-3 py-1.5 text-xs text-inkMuted transition-colors hover:border-borderStrong hover:bg-elevated hover:text-ink disabled:opacity-50"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg, idx) => {
                const isLatestAssistant =
                  msg.role === "assistant" && idx === messages.length - 1;
                return (
                  <MessageBubble
                    key={msg.id}
                    message={msg}
                    selectedAgent={
                      isLatestAssistant ? lastTurn?.selectedAgent : undefined
                    }
                  />
                );
              })
            )}

            {isSending ? (
              <div className="space-y-2">
                {pendingMessage ? (
                  <div className="flex justify-end">
                    <div className="max-w-[80%] rounded-xl border border-accent/40 bg-accent/80 p-3 text-sm text-white">
                      {pendingMessage}
                    </div>
                  </div>
                ) : null}
                <LoadingState label="Running governed LangGraph workflow..." />
              </div>
            ) : null}

            {errorMessage ? (
              <ErrorState
                title="Assistant request could not complete"
                message={errorMessage}
                onRetry={canRetrySend ? () => void retryLastMessage() : undefined}
              />
            ) : null}
          </div>

          <form
            onSubmit={(e) => void handleSubmit(e)}
            className="border-t border-borderSubtle bg-surface p-3"
          >
            <div className="space-y-2">
              <textarea
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={handleComposerKeyDown}
                maxLength={MAX_MESSAGE_LENGTH}
                rows={3}
                disabled={isSending}
                placeholder="Ask about policies, IT support tickets, or requestable access..."
                aria-label="Assistant message"
                className="w-full resize-none rounded-lg border border-borderStrong bg-canvas px-3 py-2 text-sm text-ink placeholder:text-inkSubtle focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
              />
              <div className="flex items-center justify-between gap-3">
                <span className="text-[11px] text-inkSubtle">
                  {draft.length} / {MAX_MESSAGE_LENGTH}
                </span>
                <button
                  type="submit"
                  disabled={isSending || draft.trim().length === 0}
                  className="rounded-lg bg-accent px-4 py-1.5 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {isSending ? "Sending..." : "Send"}
                </button>
              </div>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
