import { Pagination, usePage, useRows } from "@/components/Pagination";
import { ChevronRight } from "lucide-react";
import { EmptyState } from "@/components/ui";
import { SEVERITY_TEXT } from "@/lib/severity";
import type { RunListEntry, RunsPayload, RunSeverityCounts } from "@/data/serverSource";
import { runTitle } from "@/lib/target-utils";

/** Every run on this machine; picking one switches the whole viewer to it. */

const SEV = ["critical", "high", "medium", "low"] as const;

function SeverityChips({ counts }: { counts: RunSeverityCounts }) {
  const shown = SEV.filter((key) => counts[key] > 0);
  if (shown.length === 0) {
    return <span className="text-xs text-subtle">No findings</span>;
  }
  return (
    <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {shown.map((key) => (
        <span key={key} className={`text-xs font-medium tabular-nums ${SEVERITY_TEXT[key]}`}>
          {counts[key]} {key}
        </span>
      ))}
    </span>
  );
}

function formatDate(iso: string | null): string | null {
  if (!iso) return null;
  const normalized = iso.trim().replace(" UTC", "Z").replace(" ", "T");
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

/**
 * Relative time ("just now" / "5m ago" / "3h ago" / "2d ago"), falling back to
 * the absolute date for anything older than a week (mirrors the pro app).
 */
function formatTimeAgo(iso: string | null): string | null {
  if (!iso) return null;
  const normalized = iso.trim().replace(" UTC", "Z").replace(" ", "T");
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return null;
  const diffMs = Date.now() - d.getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return formatDate(iso);
}

interface PastRunsViewProps {
  runs: RunsPayload | null;
  activeRun: string | null;
  onSelectRun: (name: string) => void;
}

export default function PastRunsView({
  runs,
  activeRun,
  onSelectRun,
}: PastRunsViewProps) {
  const { items, pager } = usePage(runs?.runs ?? [], useRows(77, 260));

  if (!runs || runs.locked) {
    return (
      <div className="card">
        <EmptyState
          title="Run history is not available"
          body="Open the viewer with the link BloodHunter printed, then reload."
        />
      </div>
    );
  }

  if (runs.runs.length === 0) {
    return (
      <div className="card">
        <EmptyState title="No past runs yet" body="Runs on this machine will be listed here." />
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {items.map((run: RunListEntry) => {
        const active = run.name === activeRun;
        const date = formatTimeAgo(run.start_time) ?? formatTimeAgo(run.end_time);
        const title = runTitle(run.target, run.name);
        return (
          <button
            key={run.name}
            type="button"
            data-reveal
            onClick={() => onSelectRun(run.name)}
            aria-current={active ? "true" : undefined}
            className={`card group flex min-h-16 w-full items-center gap-4 px-2 py-3 text-left transition-colors hover:bg-primary-soft ${
              active ? "border-primary bg-primary-soft" : ""
            }`}
          >
            <span className="flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
              <span className="block min-w-0 flex-1">
                <span className="flex items-baseline gap-2">
                  <span className="truncate text-sm font-medium text-fg">{title}</span>
                  {active && <span className="shrink-0 text-xs font-semibold text-primary">Active</span>}
                </span>
                <span className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-subtle">
                  {run.scan_mode && <span className="capitalize">{run.scan_mode}</span>}
                  {date && <span>{date}</span>}
                  {run.status && <span className="capitalize">{run.status}</span>}
                </span>
              </span>
              <SeverityChips counts={run.severity_counts} />
            </span>
            <ChevronRight className="h-4 w-4 shrink-0 text-subtle transition-colors group-hover:text-primary" aria-hidden="true" />
          </button>
        );
      })}
      <Pagination label="Run history" {...pager} />
    </div>
  );
}
