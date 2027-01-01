"use client";

import type { ToolRendererProps } from "@/types/events";
import { SEVERITY_TEXT } from "@/lib/severity";
import { TruncatedText } from "./ToolCard";
import { MdCodeBlock } from "@/components/vulnerability/MdCodeBlock";
import { parseFencedBlocks } from "@/lib/fenced-code";
import Markdown from "./Markdown";

/** Anything below high is a claim the reader still has to check. */
const CONFIDENCE_COLORS: Record<string, string> = {
  high: "text-success", medium: "text-medium", low: "text-high",
};

export default function VulnReportRenderer({ args, result }: ToolRendererProps) {
  const title = (args.title as string) ?? "";
  const description = (args.description as string) ?? "";
  const impact = (args.impact as string) ?? "";
  const target = (args.target as string) ?? "";
  const endpoint = (args.endpoint as string) ?? "";
  const method = (args.method as string) ?? "";
  const technicalAnalysis = (args.technical_analysis as string) ?? "";
  const pocDescription = (args.poc_description as string) ?? "";
  const pocBlocks = parseFencedBlocks(args.poc_script_code as string);
  const remediation = (args.remediation_steps as string) ?? "";
  const cve = (args.cve as string) ?? "";
  const cwe = (args.cwe as string) ?? "";
  const counterevidence = (args.counterevidence as string) ?? "";
  const confidence = ((args.confidence as string) ?? "").toLowerCase();
  const confidenceRationale = (args.confidence_rationale as string) ?? "";
  const severityChangeConditions = (args.severity_change_conditions as string) ?? "";
  const fixVerification = (args.fix_verification as string) ?? "";

  const res = result as Record<string, unknown> | null;
  const rawSev = (res && typeof res === "object" ? res.severity : null) ?? args.severity ?? "medium";
  const severity = String(rawSev).toLowerCase();
  const cvss = (res && typeof res === "object" ? (res.cvss_score as number) : null) ?? (args.cvss as number) ?? null;
  const sevColor = SEVERITY_TEXT[severity] ?? "text-muted";

  return (
    <div className="space-y-3 break-words">
      <div className="flex items-center gap-2 flex-wrap">
        <span className={`font-semibold text-sm capitalize ${sevColor}`}>{severity}</span>
        {cvss != null && <span className="text-muted text-sm">CVSS {cvss}</span>}
        {cve && <span className="text-muted font-mono text-sm">{cve}</span>}
        {cwe && <span className="text-muted font-mono text-sm">{cwe}</span>}
        {confidence && (
          <span className={`text-sm ${CONFIDENCE_COLORS[confidence] ?? "text-muted"}`}>
            {confidence} confidence
          </span>
        )}
      </div>
      {title && <div className="text-base text-fg font-semibold">{title}</div>}
      {(target || endpoint) && (
        <div className="text-sm text-muted font-mono">{target}{endpoint ? ` ${method} ${endpoint}` : ""}</div>
      )}
      {description && <TruncatedText text={description} maxLines={20} />}
      {impact && (
        <div>
          <span className="text-fg text-sm font-semibold">Impact</span>
          <div className="mt-1"><TruncatedText text={impact} maxLines={15} /></div>
        </div>
      )}
      {technicalAnalysis && (
        <div>
          <span className="text-fg text-sm font-semibold">Technical analysis</span>
          <div className="mt-1"><TruncatedText text={technicalAnalysis} maxLines={20} /></div>
        </div>
      )}
      {confidenceRationale && (
        <div className="text-muted text-xs leading-snug">{confidenceRationale}</div>
      )}
      {/* The case against the finding sits beside the case for it: whoever
          triages this needs both to decide whether to act. */}
      {counterevidence && (
        <div>
          <span className="text-fg text-sm font-semibold">Counterevidence</span>
          <div className="mt-1"><TruncatedText text={counterevidence} maxLines={12} /></div>
        </div>
      )}
      {severityChangeConditions && (
        <div>
          <span className="text-fg text-sm font-semibold">Severity would change if</span>
          <div className="mt-1"><TruncatedText text={severityChangeConditions} maxLines={10} /></div>
        </div>
      )}
      {(pocDescription || pocBlocks.length > 0) && (
        <div>
          <span className="text-fg text-sm font-semibold">Proof of concept</span>
          {pocDescription && <div className="mt-1"><Markdown text={pocDescription} /></div>}
          {pocBlocks.map((block, i) => (
            <MdCodeBlock key={i} className={block.language ? `language-${block.language}` : undefined}>
              {block.code}
            </MdCodeBlock>
          ))}
        </div>
      )}
      {remediation && (
        <div>
          <span className="text-fg text-sm font-semibold">Remediation</span>
          <div className="mt-1"><TruncatedText text={remediation} maxLines={15} /></div>
        </div>
      )}
      {/* An applyable fix is one click from the user's codebase, so how it was
          verified belongs next to it. */}
      {fixVerification && (
        <div>
          <span className="text-fg text-sm font-semibold">Fix verification</span>
          <div className="mt-1"><TruncatedText text={fixVerification} maxLines={12} /></div>
        </div>
      )}
    </div>
  );
}
