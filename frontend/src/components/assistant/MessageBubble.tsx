import { CitationCard } from "@/components/knowledge/CitationCard";
import type {
  AssistantAgentName,
  AssistantMessageResponse,
} from "@/types/assistant";

interface MessageBubbleProps {
  message: AssistantMessageResponse;
  selectedAgent?: AssistantAgentName | null;
}

const AGENT_BADGE_MAP: Record<
  AssistantAgentName,
  { label: string; className: string }
> = {
  knowledge_agent: {
    label: "Knowledge Agent",
    className:
      "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  },
  it_support_agent: {
    label: "IT Support Agent",
    className:
      "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  },
  access_request_agent: {
    label: "Access Request Agent",
    className:
      "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  },
};

function formatMessageTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return date.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function MessageBubble({ message, selectedAgent }: MessageBubbleProps) {
  const isUser = message.role === "user";
  const agentMeta = selectedAgent ? AGENT_BADGE_MAP[selectedAgent] : null;
  const citations = message.citations ?? [];

  const isTicketConfirmation =
    !isUser && message.content.startsWith("Created IT support ticket ");
  const isPendingAccessConfirmation =
    !isUser && message.content.startsWith("Submitted pending access request ");

  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[85%] rounded-xl border p-3.5 sm:max-w-[78%] ${
          isUser
            ? "border-accent/40 bg-accent text-white"
            : "border-borderSubtle bg-surface text-ink"
        }`}
      >
        <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[11px]">
          <span
            className={`font-semibold ${
              isUser ? "text-white/90" : "text-inkMuted"
            }`}
          >
            {isUser ? "You" : "EnterpriseOS Assistant"}
          </span>
          {!isUser && agentMeta ? (
            <span
              className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${agentMeta.className}`}
            >
              {agentMeta.label}
            </span>
          ) : null}
          <span className={isUser ? "text-white/75" : "text-inkSubtle"}>
            {formatMessageTime(message.created_at)}
          </span>
        </div>

        <p className="whitespace-pre-wrap text-sm leading-relaxed">
          {message.content}
        </p>

        {isTicketConfirmation ? (
          <div className="mt-2.5 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200">
            Ticket recorded in IT Service Desk.
          </div>
        ) : null}

        {isPendingAccessConfirmation ? (
          <div className="mt-2.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-800 dark:text-emerald-200">
            Pending approval required before access is granted.
          </div>
        ) : null}

        {!isUser && citations.length > 0 ? (
          <div className="mt-3 space-y-2 border-t border-borderSubtle pt-3">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-inkMuted">
              Sources ({citations.length})
            </p>
            <div className="space-y-2">
              {citations.map((citation, index) => (
                <CitationCard
                  key={`${citation.chunk_id}-${index}`}
                  citation={citation}
                  index={index + 1}
                />
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
