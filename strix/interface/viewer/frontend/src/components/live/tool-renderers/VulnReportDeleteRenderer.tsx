"use client";

import type { ToolRendererProps } from "@/types/events";
import { SEVERITY_TEXT } from "@/lib/severity";
import { TruncatedText } from "./ToolCard";

/** A withdrawn finding: which report went, and what disproved it. */
export default function VulnReportDeleteRenderer({ args, result, status }: ToolRendererProps) {
  const reportId = (args.report_id as string) ?? "";
  const reason = (args.delete_reason as string) ?? "";

  const res = result && typeof result === "object" ? (result as Record<string, unknown>) : null;
  const ok = res?.success === true;
  const error = typeof res?.error === "string" ? res.error : "";
  const title = typeof res?.title === "string" ? res.title : "";
  const severity = typeof res?.severity === "string" ? res.severity.toLowerCase() : "";
  const failed = res != null ? !ok : status === "failed" || status === "error";
  const pending = res == null && !failed;
  const label = pending ? "Withdrawing report\u2026" : failed ? "Report not withdrawn" : "Report withdrawn";
  const labelColor = pending ? "text-muted" : failed ? "text-critical" : "text-medium";

  return (
    <div className="space-y-2 break-words">
      <div className="flex items-center gap-2 flex-wrap">
        <span className={`font-semibold text-sm ${labelColor}`} aria-live="polite">
          {label}
        </span>
        {reportId && <span className="text-subtle font-mono text-sm">{reportId}</span>}
        {severity && (
          <span className={`text-sm capitalize line-through ${SEVERITY_TEXT[severity] ?? "text-muted"}`}>
            {severity}
          </span>
        )}
      </div>
      {title && <div className="text-base text-muted line-through">{title}</div>}
      {reason && (
        <div>
          <span className="text-fg text-sm font-semibold">Why</span>
          <div className="mt-1"><TruncatedText text={reason} maxLines={10} /></div>
        </div>
      )}
      {error && <div className="text-critical text-sm">{error}</div>}
    </div>
  );
}
