import { Pagination, usePage, useRows } from "@/components/Pagination";
import { useMemo, useState } from "react";
import { ChevronRight, Search } from "lucide-react";
import type { Vulnerability, VulnerabilitySeverity } from "@/types/issues";
import { SEVERITY_BG, SEVERITY_TEXT } from "@/lib/severity";
import { EmptyState } from "@/components/ui";

const SEVERITY_EDGE: Record<VulnerabilitySeverity, string> = {
  critical: "border-l-critical",
  high: "border-l-high",
  medium: "border-l-medium",
  low: "border-l-low",
};

const SEVERITY_ORDER: VulnerabilitySeverity[] = ["critical", "high", "medium", "low"];

export function FindingsView({
  vulnerabilities,
  finished,
  onSelect,
}: {
  vulnerabilities: Vulnerability[];
  finished: boolean;
  onSelect: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [sevFilter, setSevFilter] = useState<VulnerabilitySeverity | "all">("all");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return [...vulnerabilities]
      // Most recently discovered first; the severity buttons narrow it further.
      .sort((a, b) => Date.parse(b.created_at || "") - Date.parse(a.created_at || ""))
      .filter((v) => sevFilter === "all" || v.severity === sevFilter)
      .filter(
        (v) =>
          !q ||
          v.title.toLowerCase().includes(q) ||
          (v.target ?? "").toLowerCase().includes(q) ||
          (v.endpoint ?? "").toLowerCase().includes(q) ||
          (v.cve ?? "").toLowerCase().includes(q)
      );
  }, [vulnerabilities, query, sevFilter]);

  const { items, pager } = usePage(filtered, useRows(73, 330), `${query}|${sevFilter}`);
  const noFindings = vulnerabilities.length === 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-subtle" aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search title, target, endpoint or CVE"
            aria-label="Search findings"
            className="field pl-9"
          />
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by severity">
          {(["all", ...SEVERITY_ORDER] as const).map((sev) => (
            <button
              key={sev}
              type="button"
              onClick={() => setSevFilter(sev)}
              aria-pressed={sevFilter === sev}
              className={`btn capitalize ${sevFilter === sev ? "btn-primary" : "btn-secondary"}`}
            >
              {sev}
            </button>
          ))}
        </div>
      </div>

      <div className="card overflow-hidden">
        {filtered.length === 0 ? (
          <EmptyState
            title={noFindings ? "No findings" : "Nothing matches"}
            body={
              noFindings
                ? finished
                  ? "This run finished without recording any findings."
                  : "The scan is still running. Findings appear here as they are confirmed."
                : "Try another search term or severity."
            }
          />
        ) : (
          <ul className="divide-y divide-line">
            {items.map((v) => (
              <li key={v.id} data-reveal>
                <button
                  type="button"
                  onClick={() => onSelect(v.id)}
                  className={`grid min-h-16 w-full grid-cols-[1fr_auto] items-center gap-x-4 border-l-4 px-4 py-4 text-left transition-colors hover:bg-primary-soft sm:grid-cols-[7.5rem_1fr_auto] ${SEVERITY_EDGE[v.severity]}`}
                >
                  <span
                    className={`col-span-2 flex items-center gap-2 text-sm font-medium capitalize sm:col-span-1 ${SEVERITY_TEXT[v.severity]}`}
                  >
                    <span className={`h-2 w-2 rounded-full ${SEVERITY_BG[v.severity]}`} aria-hidden="true" />
                    {v.severity}
                    {v.cvss ? <span className="text-subtle tabular-nums">{v.cvss}</span> : null}
                  </span>
                  <span className="min-w-0">
                    <span className="line-clamp-2 text-sm font-medium text-fg">{v.title}</span>
                    <span className="block truncate font-mono text-xs text-subtle">
                      {[v.target, v.endpoint, v.cve].filter(Boolean).join(" · ") || "No endpoint recorded"}
                    </span>
                  </span>
                  <ChevronRight className="h-4 w-4 text-subtle" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Pagination label="Findings" {...pager} />
    </div>
  );
}
