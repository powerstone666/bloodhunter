"use client";

import type { ToolRendererProps } from "@/types/events";
import { SEVERITY_TEXT } from "@/lib/severity";
import { TruncatedText } from "./ToolCard";
import Markdown from "./Markdown";

interface ReportEntry {
  id?: string;
  title?: string;
  severity?: string;
  cvss?: number;
  cve?: string;
  cwe?: string;
  target?: string;
  endpoint?: string;
  method?: string;
  description_preview?: string;
  description?: string;
  agent_name?: string;
  by_you?: boolean;
}

function authorTag(r: ReportEntry) {
  if (!r.agent_name && !r.by_you) return null;
  const label = r.by_you ? "you" : r.agent_name;
  return <span className="text-subtle text-xs ml-1.5">({label})</span>;
}

function sevBadge(severity: string | undefined) {
  const sev = String(severity ?? "").toLowerCase();
  const color = SEVERITY_TEXT[sev] ?? "text-muted";
  return <span className={`font-semibold text-sm capitalize ${color}`}>{sev || "unknown"}</span>;
}

export default function ReportListRenderer({ toolName, result }: ToolRendererProps) {
  const res = result as Record<string, unknown> | null;
  const ok = res != null && typeof res === "object" && res.success === true;

  if (toolName === "get_report") {
    const report = ok ? (res.report as ReportEntry | undefined) : undefined;
    return (
      <div>
        <span className="text-fg font-semibold text-sm">Report</span>
        {report ? (
          <div className="mt-1.5 space-y-2 break-words">
            <div className="flex items-center gap-2 flex-wrap">
              {sevBadge(report.severity)}
              {report.cvss != null && <span className="text-muted text-sm">CVSS {report.cvss}</span>}
              {report.id && <span className="text-subtle font-mono text-sm">{report.id}</span>}
              {report.cve && <span className="text-muted font-mono text-sm">{report.cve}</span>}
              {report.cwe && <span className="text-muted font-mono text-sm">{report.cwe}</span>}
              {(report.agent_name || report.by_you) && (
                <span className="text-subtle text-sm">{report.by_you ? "you" : report.agent_name}</span>
              )}
            </div>
            {report.title && <div className="text-base text-fg font-semibold">{report.title}</div>}
            {(report.target || report.endpoint) && (
              <div className="text-sm text-muted font-mono">
                {report.target}{report.endpoint ? ` ${report.method ?? ""} ${report.endpoint}` : ""}
              </div>
            )}
            {report.description && <TruncatedText text={report.description} maxLines={20} />}
          </div>
        ) : (
          <div className="mt-1 text-subtle text-xs">
            {(res && typeof res === "object" && (res.error as string)) || "Report not found"}
          </div>
        )}
      </div>
    );
  }

  // list_reports
  const rawReports = ok ? res.reports : null;
  const reports: ReportEntry[] = Array.isArray(rawReports) ? (rawReports as ReportEntry[]) : [];
  const total = ok && typeof res.total_count === "number" ? (res.total_count as number) : reports.length;
  const counts = ok && res.severity_counts && typeof res.severity_counts === "object"
    ? (res.severity_counts as Record<string, number>)
    : {};
  const countEntries = Object.entries(counts);

  return (
    <div>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-fg font-semibold text-sm">Reports</span>
        <span className="text-subtle text-sm">({total})</span>
        {countEntries.map(([sev, n]) => (
          <span key={sev} className="text-sm">
            {sevBadge(sev)}<span className="text-muted ml-0.5">{n}</span>
          </span>
        ))}
      </div>
      {reports.length > 0 ? (
        <div className="card mt-1.5 space-y-2 py-3 break-words">
          {reports.map((r, i) => (
            <div key={r.id ?? i} className="text-sm">
              <span className="text-subtle mr-1">-</span>
              {sevBadge(r.severity)}
              {r.id && <span className="text-subtle font-mono ml-1.5">{r.id}</span>}
              <span className="text-muted ml-1.5">{r.title ?? "(untitled)"}</span>
              {authorTag(r)}
              {(r.target || r.endpoint) && (
                <div className="ml-3 text-subtle font-mono text-xs">
                  {r.target}{r.endpoint ? ` ${r.method ?? ""} ${r.endpoint}` : ""}
                </div>
              )}
              {r.description_preview && (
                <div className="ml-3"><Markdown text={r.description_preview} /></div>
              )}
            </div>
          ))}
        </div>
      ) : <div className="mt-1 text-subtle text-xs">No reports filed yet</div>}
    </div>
  );
}
