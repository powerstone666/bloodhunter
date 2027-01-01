import { useState } from "react";
import { ChevronDown, ChevronUp, Info } from "lucide-react";
import { formatNumber } from "@/lib/display-number";

/**
 * "Run details" card for the Overview tab: the launch configuration the run was
 * started with (targets, instruction, scope, mode) and its LLM usage + cost.
 * Everything is read defensively from the raw run.json record, which may be
 * partial while a scan is still live.
 */

type Rec = Record<string, unknown>;

function rec(v: unknown): Rec {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Rec) : {};
}
function arr(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}
function str(v: unknown): string | null {
  return typeof v === "string" && v.trim() ? v : null;
}
function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}
function humanize(s: string): string {
  return s.replace(/_/g, " ");
}
function cap(s: string | null): string | null {
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}
function fmtDuration(seconds: number | null): string {
  if (seconds == null || seconds < 0) return "n/a";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  if (h) return `${h}h ${m}m ${s}s`;
  if (m) return `${m}m ${s}s`;
  return `${s}s`;
}

/** One fact per row: label on the left, value on the right. */
function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-2.5">
      <dt className="shrink-0 text-sm text-muted">{label}</dt>
      <dd className="min-w-0 text-right text-sm font-medium wrap-break-word text-fg">{children}</dd>
    </div>
  );
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="panel min-w-0 p-4">
      <h3 className="text-sm font-semibold text-fg">{title}</h3>
      {children}
    </section>
  );
}

export function RunDetails({
  raw,
  durationSeconds,
}: {
  raw: Rec;
  durationSeconds: number | null;
}) {
  const [open, setOpen] = useState(true);

  // Configuration (launch inputs)
  const targets = arr(raw.targets_info).map((t) => {
    const o = rec(t);
    const display = str(o.original) ?? str(rec(o.details).target_url) ?? "unknown target";
    const type = str(o.type);
    return { display, type: type ? humanize(type) : null };
  });
  const instruction = str(raw.instruction);
  const scanMode = cap(str(raw.scan_mode));
  const scopeMode = str(raw.scope_mode);
  const diff = rec(raw.diff_scope);
  const diffActive = diff.active === true;
  const diffMode = str(diff.mode);
  const diffBase = str(raw.diff_base);
  const nonInteractive = raw.non_interactive === true;
  const localSources = arr(raw.local_sources)
    .map((x) => {
      if (typeof x === "string") return x;
      const o = rec(x);
      return str(o.source_path) ?? str(o.target_path) ?? "";
    })
    .filter(Boolean);
  const status = cap(str(raw.status));

  let scope = scopeMode ?? "auto";
  if (diffActive) {
    scope += ` (diff${diffMode ? `: ${diffMode}` : ""}${diffBase ? ` vs ${diffBase}` : ""})`;
  }

  // Usage & cost
  const usage = rec(raw.llm_usage);
  const hasUsage = Object.keys(usage).length > 0;
  const agents = arr(usage.agents).map(rec);
  const models = Array.from(
    new Set(agents.map((a) => str(a.model)).filter((m): m is string => !!m))
  );
  const requests = num(usage.requests);
  const inputTokens = num(usage.input_tokens);
  const cached = num(rec(arr(usage.input_tokens_details)[0]).cached_tokens);
  const outputTokens = num(usage.output_tokens);
  const reasoning = num(rec(arr(usage.output_tokens_details)[0]).reasoning_tokens);
  const totalTokens = num(usage.total_tokens);
  const cost = num(usage.cost);
  const subscription = str(raw.auth_mode) === "subscription";

  const sub = (n: number, word: string) => (
    <span className="block text-xs font-normal text-subtle">{formatNumber(n)} {word}</span>
  );
  const Chevron = open ? ChevronUp : ChevronDown;

  return (
    <div className="card min-w-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex min-h-14 w-full items-center gap-2 py-3 text-left transition-colors hover:bg-surface-2"
      >
        <Info className="h-4 w-4 text-primary" aria-hidden="true" />
        <h2 className="text-base font-semibold text-fg">Run details</h2>
        {status && (
          <span className="rounded-full bg-primary-soft px-2.5 py-0.5 text-xs font-medium text-primary">{status}</span>
        )}
        <Chevron className="ml-auto h-4 w-4 text-muted" aria-hidden="true" />
      </button>

      {open && (
        <div className="card-body space-y-4 pt-2">
          {targets.length > 0 && (
            <section className="panel p-4">
              <h3 className="text-sm font-semibold text-fg">{targets.length === 1 ? "Target" : `Targets (${targets.length})`}</h3>
              <ul className="mt-1 divide-y divide-line">
                {targets.map((t, i) => (
                  <li key={i} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <span className="min-w-0 font-mono text-sm break-all text-fg">{t.display}</span>
                    {t.type && (
                      <span className="rounded-full bg-surface-2 px-2.5 py-0.5 text-xs text-muted">{t.type}</span>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Group title="Configuration">
              <dl className="mt-1 divide-y divide-line">
                {scanMode && <Field label="Pentest mode">{scanMode}</Field>}
                <Field label="Scope">{scope}</Field>
                <Field label="Mode">{nonInteractive ? "Non-interactive" : "Interactive"}</Field>
                <Field label="Run time">{fmtDuration(durationSeconds)}</Field>
                {localSources.length > 0 && (
                  <Field label="Local sources">
                    <span className="font-mono break-all">
                      {localSources.map((s, i) => (
                        <span key={i} className="block">{s}</span>
                      ))}
                    </span>
                  </Field>
                )}
              </dl>
            </Group>

            <Group title="Usage and cost">
              {hasUsage ? (
                <dl className="mt-1 divide-y divide-line tabular-nums">
                  <Field label="Model">{models.length ? models.join(", ") : "n/a"}</Field>
                  {subscription && <Field label="Provider">ChatGPT subscription</Field>}
                  {requests != null && <Field label="Requests">{formatNumber(requests)}</Field>}
                  {inputTokens != null && (
                    <Field label="Input tokens">
                      {formatNumber(inputTokens)}
                      {cached != null && sub(cached, "cached")}
                    </Field>
                  )}
                  {outputTokens != null && (
                    <Field label="Output tokens">
                      {formatNumber(outputTokens)}
                      {reasoning != null && sub(reasoning, "reasoning")}
                    </Field>
                  )}
                  {totalTokens != null && <Field label="Total tokens">{formatNumber(totalTokens)}</Field>}
                  {subscription && (cost == null || cost === 0) ? (
                    <Field label="Cost">$0.00 (subscription)</Field>
                  ) : (
                    cost != null && <Field label="Cost">${cost.toFixed(2)}</Field>
                  )}
                  {agents.length > 0 && <Field label="Agents">{formatNumber(agents.length)}</Field>}
                </dl>
              ) : (
                <p className="mt-2 text-sm text-subtle">Not available yet.</p>
              )}
            </Group>
          </div>

          <Group title="Instruction">
            <p className={`mt-2 max-w-prose text-sm wrap-break-word whitespace-pre-wrap ${instruction ? "text-fg" : "text-subtle"}`}>
              {instruction ?? "None"}
            </p>
          </Group>
        </div>
      )}
    </div>
  );
}

export default RunDetails;
