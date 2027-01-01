import { useState } from "react";
import { ArrowLeft, Maximize2, X } from "lucide-react";
import KnowledgeGraph from "@/components/live/KnowledgeGraph";
import { AgentTracePanel } from "@/components/live/AgentTracePanel";
import { ThemeToggle } from "@/components/shell/ThemeToggle";
import { steerBlockedReason, type LoadedRun } from "@/data/serverSource";

/** The graph on its own page, addressed by the URL hash so Back works. */
export function GraphPage({
  run,
  runName,
  title,
  canSteer,
}: {
  run: LoadedRun | null;
  runName: string | null;
  title: string;
  canSteer: boolean;
}) {
  const [agentId, setAgentId] = useState<string | null>(null);
  const agent = run?.transcript.agents.find((a) => a.id === agentId) ?? null;

  return (
    <div className="min-h-dvh bg-surface">
      <header className="flex h-16 items-center gap-3 border-b border-line px-4">
        <a href="#" className="btn btn-secondary">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Dashboard
        </a>
        <h1 className="text-base font-semibold">Knowledge graph</h1>
        <span className="min-w-0 flex-1 truncate font-mono text-sm text-muted">{title}</span>
        <ThemeToggle />
      </header>
      <main>
        <KnowledgeGraph
          key={runName ?? "current"}
          runName={runName}
          live={!(run?.finished ?? false)}
          full
          onOpenAgent={setAgentId}
        />
      </main>

      {/* The trace opens in place, under the graph, rather than as a popup. */}
      {agent && (
        <section
          aria-label={`Trace for ${agent.name}`}
          className="mx-4 mb-6 h-[70dvh] overflow-hidden rounded-card border border-line bg-surface shadow-float"
        >
          <div className="flex items-center justify-end gap-2 border-b border-line px-2 py-1.5">
            <a
              href={`#agent=${encodeURIComponent(agentId ?? "")}:${encodeURIComponent(runName ?? "")}`}
              target="_blank"
              rel="noopener"
              className="btn btn-ghost"
            >
              <Maximize2 className="h-4 w-4" aria-hidden="true" />
              Full page
            </a>
            <button type="button" onClick={() => setAgentId(null)} aria-label="Close trace" className="btn btn-ghost btn-icon h-12 min-w-12">
              <X className="h-5 w-5" aria-hidden="true" />
            </button>
          </div>
          <div className="h-[calc(100%-3rem)]">
            <AgentTracePanel
              agent={agent}
              events={run?.transcript.events ?? []}
              approvalHistory={run?.transcript.approval_history}
              unavailable={steerBlockedReason(canSteer, run?.finished ?? true)}
            />
          </div>
        </section>
      )}
    </div>
  );
}

export default GraphPage;
