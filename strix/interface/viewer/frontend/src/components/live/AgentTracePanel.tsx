import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { AgentTranscript } from "./AgentTranscript";
import { ScanPromptComposer } from "./ScanPromptComposer";
import type { ApprovalHistoryEntry, TranscriptAgent, TranscriptEvent } from "@/data/serverSource";

const STATUS_DOT: Record<string, string> = {
  completed: "bg-success",
  running: "bg-primary",
  waiting: "bg-medium",
  stopped: "bg-line-strong",
  crashed: "bg-critical",
  failed: "bg-critical",
};

/** Consider the user "at the bottom" within this many px. */
const NEAR_BOTTOM_PX = 80;

/**
 * One agent's full session: header, transcript, approvals and (when live) the
 * steering composer. Shared by the dedicated full-page trace and the inline
 * panel the knowledge graph opens, so neither re-implements auto-scroll or the
 * approvals list. Not a dialog — the caller supplies the surrounding chrome
 * (a page, or an inline panel with its own close button).
 */
export function AgentTracePanel({
  agent,
  events,
  approvalHistory = [],
  unavailable,
  onClose,
}: {
  agent: TranscriptAgent;
  events: TranscriptEvent[];
  approvalHistory?: ApprovalHistoryEntry[];
  /** Why messages cannot be sent right now; null when they can. */
  unavailable: string | null;
  onClose?: () => void;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !nearBottom.current) return;
    requestAnimationFrame(() => el.scrollTo({ top: el.scrollHeight, behavior: "smooth" }));
  }, [events]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX;
  };

  const own = approvalHistory.filter((entry) => entry.agent_id === agent.id);

  return (
    <div className="flex h-full min-h-0 min-w-0 flex-col overflow-hidden">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-line py-2 pl-4 pr-2 sm:pl-6">
        <div className="min-w-0">
          <div className="flex min-w-0 items-center gap-2">
            <span
              aria-hidden="true"
              className={`h-2 w-2 flex-shrink-0 rounded-full ${STATUS_DOT[agent.status] ?? "bg-line-strong"}`}
            />
            <span className="truncate text-base font-semibold text-fg">{agent.name}</span>
          </div>
          <p className="truncate text-xs text-muted">
            <span className="capitalize">{agent.status}</span>
            <span className="ml-2 font-mono text-subtle">{agent.id}</span>
          </p>
        </div>
        {onClose && (
          <button type="button" onClick={onClose} aria-label="Close" className="btn btn-ghost btn-icon h-12 min-w-12 flex-shrink-0">
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        )}
      </div>

      <div ref={scrollRef} onScroll={handleScroll} className="scrollbar-thin min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto p-4 sm:p-6">
        <div className="mx-auto w-full max-w-3xl min-w-0 break-words [overflow-wrap:anywhere]">
        <AgentTranscript agent={agent} events={events} showHeader={false} />
        {own.length > 0 && (
          <section aria-label="Action approval history" className="mt-4 space-y-2 border-t border-line pt-4 text-sm">
            <h3 className="font-semibold text-fg">Action approvals</h3>
            <ol className="space-y-3">
              {own.map((entry, index) => (
                <li key={`${entry.timestamp}-${index}`} className="space-y-1 text-muted">
                  <p>{entry.content}</p>
                  {entry.summary && (
                    <pre className="whitespace-pre-wrap break-words font-mono text-xs [overflow-wrap:anywhere]">
                      <code translate="no">{entry.summary}</code>
                    </pre>
                  )}
                </li>
              ))}
            </ol>
          </section>
        )}
        </div>
      </div>

      <div className="shrink-0 px-4 pt-2 pb-3 sm:px-6">
        <ScanPromptComposer key={agent.id} agentId={agent.id} agentName={agent.name} unavailable={unavailable} />
      </div>
    </div>
  );
}

export default AgentTracePanel;
