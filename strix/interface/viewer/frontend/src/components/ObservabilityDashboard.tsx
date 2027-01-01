import { EmptyState, CountUp } from "@/components/ui";
import { formatNumber } from "@/lib/display-number";
import type { LoadedRun } from "@/data/serverSource";
import { SEVERITY_BG, SEVERITY_TEXT } from "@/lib/severity";
import type { VulnerabilitySeverity } from "@/types/issues";

type Rec = Record<string, unknown>;

const SEVERITIES = ["critical", "high", "medium", "low"] as const;

const STATUS_TONE: Record<string, string> = {
  running: "text-primary",
  completed: "text-success",
  failed: "text-critical",
  error: "text-critical",
};

function rec(v: unknown): Rec {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Rec) : {};
}
function arr(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}
function num(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}
function str(v: unknown): string {
  return typeof v === "string" && v.trim() ? v : "";
}
function fmtCompact(n: number): string {
  if (n >= 1_000_000_000) return `${(n / 1_000_000_000).toFixed(2)}B`;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(Math.round(n));
}

function TokenDonut({
  cached,
  uncached,
  output,
}: {
  cached: number;
  uncached: number;
  output: number;
}) {
  const total = Math.max(1, cached + uncached + output);
  const r = 42;
  const c = 2 * Math.PI * r;
  const cachedLen = (cached / total) * c;
  const uncachedLen = (uncached / total) * c;
  const outputLen = (output / total) * c;
  const hitRate = cached + uncached > 0 ? (cached / (cached + uncached)) * 100 : 0;

  const segments = [
    { label: "Cached input", value: cached, length: cachedLen, offset: 0, stroke: "var(--color-primary)", dot: "bg-primary" },
    { label: "Uncached input", value: uncached, length: uncachedLen, offset: cachedLen, stroke: "var(--color-line-strong)", dot: "bg-line-strong" },
    { label: "Output and reasoning", value: output, length: outputLen, offset: cachedLen + uncachedLen, stroke: "var(--color-success)", dot: "bg-success" },
  ];

  return (
    <div className="flex flex-wrap items-center gap-6">
      <div className="relative h-36 w-36 shrink-0">
        <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" role="img" aria-label={`Token usage chart: ${hitRate.toFixed(1)}% cached input`}>
          <circle cx="50" cy="50" r={r} fill="none" stroke="var(--color-surface-2)" strokeWidth="11" />
          {segments.map((seg) => (
            <circle
              key={seg.label}
              cx="50"
              cy="50"
              r={r}
              fill="none"
              stroke={seg.stroke}
              strokeWidth="11"
              strokeDasharray={`${seg.length} ${c}`}
              strokeDashoffset={-seg.offset}
            />
          ))}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="text-2xl leading-tight font-semibold text-fg tabular-nums">{hitRate.toFixed(0)}%</span>
          <span className="text-xs text-muted">cache hit</span>
        </div>
      </div>

      <ul className="min-w-48 flex-1 space-y-3 text-sm">
        {segments.map((seg) => (
          <li key={seg.label} className="flex flex-wrap items-center justify-between gap-x-3">
            <span className="flex items-center gap-2 text-muted">
              <span className={`h-2.5 w-2.5 rounded-full ${seg.dot}`} aria-hidden="true" />
              {seg.label}
            </span>
            <span className="font-mono text-fg tabular-nums">
              {fmtCompact(seg.value)} ({((seg.value / total) * 100).toFixed(1)}%)
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="min-w-0 py-5 sm:border-l sm:border-line sm:px-6 sm:first:border-l-0 sm:first:pl-0">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="mt-1">
        <span className="block text-2xl leading-tight font-semibold text-fg tabular-nums">{value}</span>
        <span className="mt-1 block text-xs wrap-break-word text-subtle">{sub}</span>
      </dd>
    </div>
  );
}

function Panel({ title, meta, children }: { title: string; meta?: string; children: React.ReactNode }) {
  return (
    <section data-reveal className="card flex h-full min-w-0 flex-col">
      <div className="card-head">
        <h3 className="text-base font-semibold text-fg">{title}</h3>
        {meta && <span className="text-sm text-subtle tabular-nums">{meta}</span>}
      </div>
      <div className="card-body">{children}</div>
    </section>
  );
}

function Meter({ percent }: { percent: number }) {
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-surface-2" aria-hidden="true">
      <div className="h-full rounded-full bg-primary" style={{ width: `${Math.max(4, percent)}%` }} />
    </div>
  );
}

export function ObservabilityDashboard({
  run,
  counts,
}: {
  run: LoadedRun;
  counts: Record<VulnerabilitySeverity, number>;
}) {
  const usage = rec(run.raw.llm_usage);
  const requests = num(usage.requests);
  const inputTokens = num(usage.input_tokens);
  const cachedTokens = Math.min(inputTokens, num(rec(arr(usage.input_tokens_details)[0]).cached_tokens));
  const uncachedTokens = Math.max(0, inputTokens - cachedTokens);
  const outputTokens = num(usage.output_tokens);
  const totalTokens = num(usage.total_tokens) || inputTokens + outputTokens;
  const cost = num(usage.cost);
  const cacheHitPct = inputTokens > 0 ? (cachedTokens / inputTokens) * 100 : 0;

  // Agent status breakdown
  const agents = run.transcript.agents;
  const activeAgents = agents.filter((a) => a.status === "running" || a.status === "waiting").length;
  const completedAgents = agents.filter((a) => a.status === "completed").length;
  const failedAgents = agents.filter((a) => a.status === "failed" || a.status === "stopped").length;

  // Per-agent usage bars
  const usageAgents = arr(usage.agents)
    .map(rec)
    .map((a) => ({
      name: str(a.agent_name) || str(a.agent_id) || "agent",
      model: str(a.model),
      tokens: num(a.total_tokens) || num(a.input_tokens) + num(a.output_tokens),
      cost: num(a.cost),
      requests: num(a.requests),
    }))
    .filter((a) => a.tokens > 0 || a.cost > 0)
    .sort((a, b) => (b.cost || b.tokens) - (a.cost || a.tokens))
    .slice(0, 6);
  const maxAgentMetric = Math.max(1, ...usageAgents.map((a) => a.cost || a.tokens));

  // Tool coverage breakdown from transcript events
  const toolCounts = new Map<string, number>();
  const recentActivity: Array<{ id: string; agent: string; label: string; status: string }> = [];
  const agentNameById = new Map(agents.map((a) => [a.id, a.name]));

  for (const ev of run.transcript.events) {
    if (ev.type === "tool") {
      const toolName = str(ev.data?.tool_name) || str(ev.data?.name) || "tool";
      toolCounts.set(toolName, (toolCounts.get(toolName) ?? 0) + 1);
      recentActivity.push({
        id: String(ev.id ?? recentActivity.length),
        agent: agentNameById.get(String(ev.agent_id ?? "")) ?? "agent",
        label: toolName,
        status: str(ev.data?.status) || "done",
      });
    }
  }
  const topTools = Array.from(toolCounts.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6);
  const maxToolCount = Math.max(1, ...topTools.map(([, c]) => c));
  const totalToolCalls = Array.from(toolCounts.values()).reduce((a, b) => a + b, 0);
  const latestFeed = recentActivity.slice(-6).reverse();

  const totalFindings = run.vulnerabilities.length;
  const sevBarTotal = Math.max(1, counts.critical + counts.high + counts.medium + counts.low);

  return (
    <div>
      <section data-reveal aria-labelledby="severity-title" className="pb-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2 pb-4">
          <h2 id="severity-title" className="text-base font-semibold text-fg">Findings by severity</h2>
          <p className="text-sm text-subtle tabular-nums">
            {totalFindings} verified {totalFindings === 1 ? "finding" : "findings"}
          </p>
        </div>
        <dl className="grid grid-cols-2 gap-y-6 sm:grid-cols-4">
          {SEVERITIES.map((sev) => (
            <div key={sev} className="sm:border-l sm:border-line sm:px-6 sm:first:border-l-0 sm:first:pl-0">
              <dt className="flex items-center gap-2 text-sm text-muted capitalize">
                <span className={`h-2.5 w-2.5 rounded-full ${SEVERITY_BG[sev]}`} aria-hidden="true" />
                {sev}
              </dt>
              <dd className={`mt-2 text-5xl font-semibold tabular-nums ${counts[sev] > 0 ? SEVERITY_TEXT[sev] : "text-subtle"}`}>
                <CountUp value={counts[sev]} />
              </dd>
            </div>
          ))}
        </dl>
        <div className="mt-6 flex h-1.5 gap-0.5 overflow-hidden rounded-full bg-surface-2" aria-hidden="true">
          {SEVERITIES.filter((sev) => counts[sev] > 0).map((sev) => (
            <div key={sev} className={SEVERITY_BG[sev]} style={{ width: `${(counts[sev] / sevBarTotal) * 100}%` }} />
          ))}
        </div>
      </section>

        <dl data-reveal className="card grid grid-cols-2 gap-x-6 sm:grid-cols-4 sm:gap-x-0">
          <Stat
            label="Scan cost"
            value={cost > 0 ? `$${cost.toFixed(2)}` : "$0.00"}
            sub={requests > 0 ? `${formatNumber(requests)} LLM calls, $${(cost / Math.max(1, requests)).toFixed(4)} per call` : "No metered calls yet"}
          />
          <Stat
            label="Tokens used"
            value={fmtCompact(totalTokens)}
            sub={inputTokens > 0 ? `${cacheHitPct.toFixed(1)}% cached, ${fmtCompact(outputTokens)} out` : "Waiting for usage data"}
          />
          <Stat
            label="Agents"
            value={`${agents.length}`}
            sub={`${activeAgents} active, ${completedAgents} done${failedAgents ? `, ${failedAgents} failed` : ""}`}
          />
          <Stat label="Tool calls" value={formatNumber(totalToolCalls)} sub="From the run transcript" />
        </dl>

      <div className="grid grid-cols-1 gap-x-12 lg:grid-cols-5">
        <div className="min-w-0 lg:col-span-2">
          <Panel title="Token and cache use" meta={`${cacheHitPct.toFixed(1)}% cache hit`}>
            {totalTokens > 0 ? (
              <TokenDonut cached={cachedTokens} uncached={uncachedTokens} output={outputTokens} />
            ) : (
              <EmptyState title="No token usage yet" body="Usage appears after the first model call." />
            )}
          </Panel>
        </div>

        <div className="min-w-0 lg:col-span-3">
          <Panel title="Top agents by cost or tokens">
            {usageAgents.length > 0 ? (
              <ul className="space-y-4">
                {usageAgents.map((a) => (
                  <li key={a.name} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-3 text-sm">
                      <span className="truncate font-medium text-fg">{a.name}</span>
                      <span className="shrink-0 font-mono text-muted tabular-nums">
                        {a.cost > 0 ? `$${a.cost.toFixed(2)}, ` : ""}
                        {fmtCompact(a.tokens)} tokens
                      </span>
                    </div>
                    <Meter percent={((a.cost || a.tokens) / maxAgentMetric) * 100} />
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState title="No agent usage yet" body="The per-agent breakdown appears once calls complete." />
            )}
          </Panel>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-x-12 lg:grid-cols-5">
        <div className="min-w-0 lg:col-span-3">
          <Panel title="Recent agent activity">
            {latestFeed.length > 0 ? (
              <table className="w-full table-fixed text-left text-sm">
                <thead>
                  <tr className="border-b border-line text-xs text-subtle">
                    <th scope="col" className="pb-2 font-medium">Tool</th>
                    <th scope="col" className="hidden pb-2 font-medium sm:table-cell">Agent</th>
                    <th scope="col" className="w-28 pb-2 text-right font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {latestFeed.map((item) => (
                    <tr key={item.id}>
                      <td className="truncate py-3 pr-3 font-mono text-fg">{item.label}</td>
                      <td className="hidden truncate py-3 pr-3 text-muted sm:table-cell">{item.agent}</td>
                      <td className={`py-3 text-right capitalize ${STATUS_TONE[item.status] ?? "text-muted"}`}>{item.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <EmptyState title="No activity yet" body="Live tool actions will stream here." />
            )}
          </Panel>
        </div>

        <div className="min-w-0 lg:col-span-2">
          <Panel title="Most used tools">
            {topTools.length > 0 ? (
              <ul className="space-y-4">
                {topTools.map(([name, count]) => (
                  <li key={name} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-3 text-sm">
                      <span className="truncate font-mono text-fg">{name}</span>
                      <span className="text-muted tabular-nums">{count}</span>
                    </div>
                    <Meter percent={(count / maxToolCount) * 100} />
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState title="No tool calls yet" body="Tool usage appears once agents start working." />
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}
