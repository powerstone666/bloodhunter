import { Pagination, usePage, useRows } from "@/components/Pagination";
import { Maximize2 } from "lucide-react";
import KnowledgeGraph from "@/components/live/KnowledgeGraph";
import type { LoadedRun } from "@/data/serverSource";

const STATUS_TEXT: Record<string, string> = {
  running: "text-primary",
  completed: "text-success",
  failed: "text-critical",
};

/** Opens an agent's trace as its own page, in a new tab, rather than a popup. */
const traceHref = (agentId: string, runName: string | null) =>
  `#agent=${encodeURIComponent(agentId)}:${encodeURIComponent(runName ?? "")}`;

export function AgentsView({ run, runName, canSteer }: { run: LoadedRun; runName: string | null; canSteer: boolean }) {
  void canSteer; // steering happens on the trace page itself, once it's open
  // The server lists agents in spawn order (root first); show newest first.
  // created_at/updated_at are stamped at hydration time, not at real spawn
  // time, so they are all near-identical and not a usable sort key here.
  const agents = [...run.transcript.agents].reverse();

  const { items, pager } = usePage(agents, useRows(57, 250));

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_18rem]">
      <section className="panel min-w-0 overflow-hidden" aria-labelledby="graph-title">
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line px-4 py-3">
          <h2 id="graph-title" className="text-base font-semibold">
            Knowledge graph
          </h2>
          <a href={`#graph=${encodeURIComponent(runName ?? "")}`} target="_blank" rel="noopener" className="btn btn-secondary">
            <Maximize2 className="h-4 w-4" aria-hidden="true" />
            Full page
          </a>
        </div>
        <KnowledgeGraph
          key={runName ?? "current"}
          runName={runName}
          live={!run.finished}
          onOpenAgent={(id) => window.open(traceHref(id, runName), "_blank", "noopener")}
        />
      </section>

      {agents.length > 0 && (
        <section className="panel flex min-w-0 flex-col overflow-hidden" aria-labelledby="agent-list-title">
          <h2 id="agent-list-title" className="border-b border-line px-4 py-3 text-base font-semibold">
            Agents ({agents.length})
          </h2>
          <ul className="divide-y divide-line">
            {items.map((a) => (
              <li key={a.id} data-reveal>
                <a
                  href={traceHref(a.id, runName)}
                  target="_blank"
                  rel="noopener"
                  className="flex min-h-14 w-full items-center justify-between gap-3 px-4 py-2 text-left transition-colors hover:bg-primary-soft"
                >
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium">{a.name}</span>
                    <span className="block truncate font-mono text-xs text-subtle">{a.id}</span>
                  </span>
                  <span className={`shrink-0 text-sm capitalize ${STATUS_TEXT[a.status] ?? "text-muted"}`}>{a.status}</span>
                </a>
              </li>
            ))}
          </ul>
          <div className="mt-auto px-4 pb-3">
            <Pagination label="Agents" {...pager} />
          </div>
        </section>
      )}
    </div>
  );
}
