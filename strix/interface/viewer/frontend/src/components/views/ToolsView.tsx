import { Pagination, usePage, useRows } from "@/components/Pagination";
import { useMemo } from "react";
import type { LoadedRun } from "@/data/serverSource";

export function ToolsView({ run }: { run: LoadedRun }) {
  const toolMap = useMemo(() => {
    const counts = new Map<string, number>();
    for (const ev of run.transcript.events) {
      if (ev.type !== "tool") continue;
      const name = String(ev.data?.tool_name ?? ev.data?.name ?? "tool");
      counts.set(name, (counts.get(name) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
  }, [run.transcript.events]);

  const maxCalls = Math.max(1, ...toolMap.map(([, c]) => c));
  // Skills each agent holds: preloaded when it was spawned, or loaded later.
  const skills = useMemo(() => {
    const holders = new Map<string, Set<string>>();
    const add = (raw: unknown, agent: string) => {
      if (!raw) return;
      for (const item of Array.isArray(raw) ? raw : String(raw).split(",")) {
        const name = String(item).trim();
        if (!name) continue;
        const set = holders.get(name) ?? new Set<string>();
        holders.set(name, set.add(agent));
      }
    };
    for (const agent of run.transcript.agents) add(agent.skills, agent.id);
    for (const ev of run.transcript.events) {
      if (ev.type !== "tool" || String(ev.data?.tool_name ?? ev.data?.name ?? "") !== "load_skill") continue;
      const args = (ev.data?.args ?? {}) as Record<string, unknown>;
      add(args.skills ?? args.skill, ev.agent_id);
    }
    return Array.from(holders, ([name, set]) => [name, set.size] as const).sort(
      (x, y) => y[1] - x[1] || x[0].localeCompare(y[0])
    );
  }, [run.transcript.agents, run.transcript.events]);

  const toolPage = usePage(toolMap, useRows(42, 330));
  const skillPage = usePage(skills, useRows(37, 330));

  return (
    <div className="grid grid-cols-1 gap-x-12 lg:grid-cols-5">
      <section className="card flex min-w-0 flex-col lg:col-span-3" data-reveal>
        <div className="card-head">
          <h2 className="text-base font-semibold">Tool calls</h2>
          <p className="text-sm text-subtle tabular-nums">{toolMap.reduce((sum, [, c]) => sum + c, 0)} in total</p>
        </div>
        <div className="card-body flex flex-1 flex-col">
        {toolMap.length === 0 ? (
          <p className="text-sm text-muted">No tool activity recorded yet.</p>
        ) : (
          <ul className="space-y-3">
            {toolPage.items.map(([tool, count]) => (
              <li key={tool} className="space-y-1">
                <div className="flex justify-between gap-3 text-sm">
                  <span className="truncate font-mono">{tool}</span>
                  <span className="text-muted tabular-nums">{count}</span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
                  <div className="h-full rounded-full bg-primary" style={{ width: `${Math.max(4, (count / maxCalls) * 100)}%` }} />
                </div>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-auto">
          <Pagination label="Tool calls" {...toolPage.pager} />
        </div>
        </div>
      </section>

      <div className="flex min-w-0 flex-col lg:col-span-2">
        <section className="card flex flex-1 flex-col" data-reveal>
          <div className="card-head">
            <h2 className="text-base font-semibold">Skills loaded ({skills.length})</h2>
            <p className="text-sm text-subtle">Agents using each</p>
          </div>
          <div className="card-body flex flex-1 flex-col">
          {skills.length === 0 ? (
            <p className="text-sm text-muted">No agent in this run has loaded a skill.</p>
          ) : (
            <ul className="divide-y divide-line">
              {skillPage.items.map(([skill, agents]) => (
                <li key={skill} className="flex justify-between gap-3 py-2 text-sm">
                  <span className="font-mono break-all">{skill}</span>
                  <span className="text-muted tabular-nums">{agents}</span>
                </li>
              ))}
            </ul>
          )}
        <div className="mt-auto">
          <Pagination label="Skills" {...skillPage.pager} />
        </div>
          </div>
        </section>
      </div>
    </div>
  );
}
