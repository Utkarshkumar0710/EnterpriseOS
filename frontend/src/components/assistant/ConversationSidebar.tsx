import { EmptyState, LoadingState } from "@/components/StateViews";
import type { ConversationSummaryResponse } from "@/types/assistant";

interface ConversationSidebarProps {
  conversations: ConversationSummaryResponse[];
  activeConversationId: string | null;
  isLoading: boolean;
  disabled?: boolean;
  onSelectConversation: (conversationId: string) => void;
  onNewConversation: () => void;
}

function formatShortDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

export function ConversationSidebar({
  conversations,
  activeConversationId,
  isLoading,
  disabled = false,
  onSelectConversation,
  onNewConversation,
}: ConversationSidebarProps) {
  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-borderSubtle p-3">
        <button
          type="button"
          onClick={onNewConversation}
          disabled={disabled}
          className="w-full rounded-lg bg-accent px-3 py-2 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
        >
          + New Conversation
        </button>
      </div>

      <div className="flex-1 space-y-1.5 overflow-y-auto p-3">
        {isLoading && conversations.length === 0 ? (
          <LoadingState label="Loading conversations..." />
        ) : conversations.length === 0 ? (
          <EmptyState
            title="No conversations yet"
            description="Start a conversation to ask policy questions, manage tickets, or request access."
          />
        ) : (
          conversations.map((conv) => {
            const isActive = conv.id === activeConversationId;
            return (
              <button
                key={conv.id}
                type="button"
                disabled={disabled}
                onClick={() => onSelectConversation(conv.id)}
                className={`w-full rounded-lg border px-3 py-2.5 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                  isActive
                    ? "border-accent/50 bg-accent/10 text-ink"
                    : "border-borderSubtle bg-elevated/40 text-inkMuted hover:border-borderStrong hover:bg-elevated hover:text-ink"
                }`}
              >
                <p className="truncate text-xs font-medium text-ink">
                  {conv.title?.trim() || "Untitled conversation"}
                </p>
                <p className="mt-0.5 text-[11px] text-inkSubtle">
                  {formatShortDate(conv.updated_at)}
                </p>
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
