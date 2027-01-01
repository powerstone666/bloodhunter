import { Pagination, usePage, useRows } from "@/components/Pagination";
import { useEffect, useState } from "react";
import { fetchSubdomainCoverage, type SubdomainCoverage } from "@/data/serverSource";
import { HOST_STATES } from "@/lib/host-states";
import type { LoadedRun } from "@/data/serverSource";
import { EmptyState, Spinner } from "@/components/ui";

const stateOf = (id: string) => HOST_STATES.find((s) => s.id === id) ?? HOST_STATES[4];
const isChecked = (h: SubdomainCoverage) => stateOf(h.state).checked;
const percent = (part: number, whole: number) => (whole ? Math.round((part / whole) * 100) : 0);

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** One state's hosts. The heading names the state, so rows don't repeat it. */
function HostGroup({
  state,
  hosts,
  resetKey,
}: {
  state: (typeof HOST_STATES)[number];
  hosts: SubdomainCoverage[];
  resetKey: string;
}) {
  const { items, pager } = usePage(hosts, useRows(64, 320, 8) * 3, resetKey);
  const headingId = `hosts-${state.id}`;

  return (
    <section data-reveal className="card pb-8" aria-labelledby={headingId}>
      <div className="card-head justify-start">
        <h3 id={headingId} className="flex items-center gap-3 text-lg font-semibold">
          <span className={`h-3 w-3 rounded-full ${state.bg}`} aria-hidden="true" />
          {state.label}
          <span className="font-normal text-muted tabular-nums">{hosts.length}</span>
        </h3>
      </div>
      <ul className="grid gap-x-10 gap-y-5 sm:grid-cols-2 xl:grid-cols-3">
        {items.map((h) => (
          <li key={h.name} className="min-w-0">
            <p className="font-mono text-base break-all">{h.name}</p>
            {(h.findings > 0 || h.surfaces > 0) && (
              <p className="text-sm text-muted tabular-nums">
                {h.findings > 0 && <strong className="font-semibold text-critical">{plural(h.findings, "finding")}</strong>}
                {h.findings > 0 && h.surfaces > 0 && " · "}
                {h.surfaces > 0 && `${plural(h.surfaces, "surface")} tested`}
              </p>
            )}
            {h.note && !stateOf(h.state).checked && (
              <p className="line-clamp-2 text-sm text-muted" title={h.note}>
                {h.note}
              </p>
            )}
          </li>
        ))}
      </ul>
      <Pagination label={state.label} {...pager} />
    </section>
  );
}

function Bar({ hosts }: { hosts: SubdomainCoverage[] }) {
  return (
    <div className="flex h-2 overflow-hidden rounded-full bg-surface-2" aria-hidden="true">
      {HOST_STATES.filter((s) => s.id !== "unchecked").map((s) => {
        const count = hosts.filter((h) => h.state === s.id).length;
        return count ? <div key={s.id} className={s.bg} style={{ width: `${(count / hosts.length) * 100}%` }} /> : null;
      })}
    </div>
  );
}

export function CoverageView({ run, runName }: { run: LoadedRun; runName: string | null }) {
  const [hosts, setHosts] = useState<SubdomainCoverage[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [state, setState] = useState<string | null>(null);
  const [target, setTarget] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let cancelled = false;
    void fetchSubdomainCoverage(runName)
      .then((next) => {
        if (!cancelled) {
          setHosts(next);
          setFailed(false);
        }
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
    // Refresh as new tool calls arrive during a live scan.
  }, [runName, run.transcript.events.length]);

  if (!hosts) {
    return failed ? (
      <EmptyState title="Could not load coverage" body="Restart BloodHunter or run `bloodhunter view` for this run, then reload." />
    ) : (
      <div role="status" className="flex items-center justify-center gap-3 py-24 text-muted">
        <Spinner className="h-5 w-5" />
        Working out coverage
      </div>
    );
  }
  if (hosts.length === 0) {
    return <EmptyState title="No hosts recorded yet" body="Subdomains appear here once the scan discovers them." />;
  }

  const checked = hosts.filter(isChecked).length;
  const targets = Array.from(new Set(hosts.map((h) => h.target)));
  const q = query.trim().toLowerCase();
  const rows = hosts.filter(
    (h) => (!state || h.state === state) && (!target || h.target === target) && (!q || h.name.includes(q))
  );

  return (
    <div>
      <section data-reveal className="card pb-8" aria-labelledby="coverage-total">
        <div className="card-head">
          <h2 id="coverage-total" className="text-base font-semibold">
            <span className="mr-3 text-4xl tabular-nums">{percent(checked, hosts.length)}%</span>
            of hosts checked
          </h2>
          <p className="text-sm text-muted tabular-nums">
            {checked} of {hosts.length}
          </p>
        </div>
        <Bar hosts={hosts} />
        <div className="mt-3 flex flex-wrap gap-x-2" role="group" aria-label="Filter hosts by state">
          {HOST_STATES.map((s) => (
            <button
              key={s.id}
              type="button"
              aria-pressed={state === s.id}
              onClick={() => setState(state === s.id ? null : s.id)}
              className={`btn btn-ghost px-2 ${state === s.id ? "bg-primary-soft" : ""}`}
            >
              <span className={`h-2.5 w-2.5 rounded-full ${s.bg}`} aria-hidden="true" />
              {s.label}
              <span className="text-subtle tabular-nums">{hosts.filter((h) => h.state === s.id).length}</span>
            </button>
          ))}
        </div>
      </section>

      {targets.length > 1 && (
        <section data-reveal className="card pb-8" aria-labelledby="coverage-targets">
          <div className="card-head">
            <h2 id="coverage-targets" className="text-base font-semibold">
              By target
            </h2>
          </div>
          <ul className="space-y-1">
            {targets.map((name) => {
              const own = hosts.filter((h) => h.target === name);
              const done = own.filter(isChecked).length;
              return (
                <li key={name}>
                  <button
                    type="button"
                    aria-pressed={target === name}
                    onClick={() => setTarget(target === name ? null : name)}
                    className={`grid min-h-12 w-full grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 rounded-control px-2 py-2 text-left hover:bg-surface-2 sm:grid-cols-[14rem_1fr_10rem] ${
                      target === name ? "bg-primary-soft" : ""
                    }`}
                  >
                    <span className="truncate font-mono text-sm">{name}</span>
                    <span className="order-3 col-span-2 sm:order-none sm:col-span-1">
                      <Bar hosts={own} />
                    </span>
                    <span className="text-right text-sm text-muted tabular-nums">
                      {done} of {own.length} · {percent(done, own.length)}%
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      <div className="card">
        <div className="card-head">
          <h2 className="text-base font-semibold">Hosts</h2>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search hosts"
            aria-label="Search hosts"
            className="field sm:max-w-xs"
          />
        </div>
        {rows.length === 0 && <p className="py-4 text-sm text-muted">No host matches these filters.</p>}
      </div>
      {HOST_STATES.map((s) => {
        const own = rows.filter((h) => h.state === s.id);
        return own.length ? <HostGroup key={s.id} state={s} hosts={own} resetKey={`${q}|${state}|${target}`} /> : null;
      })}
    </div>
  );
}
