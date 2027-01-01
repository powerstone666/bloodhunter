import { ArrowLeft } from "lucide-react";
import { AgentTracePanel } from "@/components/live/AgentTracePanel";
import { ThemeToggle } from "@/components/shell/ThemeToggle";
import { EmptyState, Spinner } from "@/components/ui";
import { steerBlockedReason, type LoadedRun } from "@/data/serverSource";

/** One agent's full session on its own page — opened in a new tab so it never
 * replaces the dashboard or the graph the user came from. */
export function AgentTracePage({
  run,
  agentId,
  title,
  canSteer,
}: {
  run: LoadedRun | null;
  agentId: string;
  title: string;
  canSteer: boolean;
}) {
  const agent = run?.transcript.agents.find((a) => a.id === agentId) ?? null;

  return (
    <div className="fixed inset-0 flex flex-col overflow-hidden bg-surface">
      <header className="flex h-16 shrink-0 items-center gap-3 border-b border-line px-4">
        <a href="#" className="btn btn-secondary">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Dashboard
        </a>
        <h1 className="text-base font-semibold">Agent trace</h1>
        <span className="min-w-0 flex-1 truncate font-mono text-sm text-muted">{title}</span>
        <ThemeToggle />
      </header>
      <main className="min-h-0 min-w-0 flex-1 overflow-hidden">
        {!run ? (
          <div role="status" className="flex h-full items-center justify-center gap-3 text-muted">
            <Spinner className="h-5 w-5" />
            Loading run
          </div>
        ) : !agent ? (
          <EmptyState title="Agent not found" body="It may belong to a different run, or the id in the link is wrong." />
        ) : (
          <AgentTracePanel
            agent={agent}
            events={run.transcript.events}
            approvalHistory={run.transcript.approval_history}
            unavailable={steerBlockedReason(canSteer, run.finished)}
          />
        )}
      </main>
    </div>
  );
}

export default AgentTracePage;
