"use client";

import type { ToolRendererProps } from "@/types/events";
import { Crosshair, AlertTriangle, Plus, Save } from "lucide-react";
import { TruncatedText } from "./ToolCard";

interface Amendment {
  agent_name?: string;
  content?: string;
  recorded_at?: string;
}

const ACTION_LABELS: Record<string, { label: string; Icon: typeof Crosshair }> = {
  get_threat_model: { label: "Threat model", Icon: Crosshair },
  save_threat_model: { label: "Threat model saved", Icon: Save },
  amend_threat_model: { label: "Threat model amended", Icon: Plus },
};

export default function ThreatModelRenderer({ toolName, args, result }: ToolRendererProps) {
  const action = ACTION_LABELS[toolName] ?? { label: "Threat model", Icon: Crosshair };
  const ActionIcon = action.Icon;
  const target = (args.target as string) ?? "";
  const res = result as Record<string, unknown> | string | null;

  const header = (
    <div className="flex items-center gap-2 flex-wrap">
      <ActionIcon className="w-4 h-4 text-primary" />
      <span className="text-fg font-semibold text-sm">{action.label}</span>
      {target && <span className="text-subtle font-mono text-xs break-all">{target}</span>}
    </div>
  );

  if (typeof res === "string" && res.trim()) {
    return <div>{header}<div className="mt-1.5 text-muted text-sm">{res.trim()}</div></div>;
  }

  const structured = res && typeof res === "object" ? res : null;

  if (structured && !structured.success) {
    return (
      <div>
        {header}
        <div className="mt-1.5 text-critical text-sm">
          {(structured.error as string) ?? "Threat model call failed"}
        </div>
      </div>
    );
  }

  if (toolName === "get_threat_model") {
    if (structured && !structured.found) {
      return (
        <div>
          {header}
          <div className="mt-1.5 text-subtle text-xs">No model derived for this target yet</div>
        </div>
      );
    }
    const rawAmendments = structured?.amendments;
    const amendments: Amendment[] = Array.isArray(rawAmendments) ? (rawAmendments as Amendment[]) : [];
    return (
      <div>
        {header}
        {amendments.length > 0 && (
          <div className="mt-2">
            <span className="text-medium text-xs font-semibold">
              {amendments.length} amendment{amendments.length === 1 ? "" : "s"}
            </span>
            <span className="text-subtle text-xs">. Later statements win</span>
            <div className="mt-1 space-y-1 break-words">
              {/* On a public share link the amendment body is stripped, so the
                  author line has to stand on its own. */}
              {amendments.map((amendment, i) => (
                <div key={i} className="text-xs leading-snug">
                  <span className="text-subtle">{amendment.agent_name ?? "unknown agent"}</span>
                  {amendment.content && (
                    <span className="text-muted">: {amendment.content}</span>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
        {typeof structured?.content === "string" && structured.content.trim() && (
          <div className="mt-2">
            <TruncatedText text={structured.content} maxLines={14} />
          </div>
        )}
      </div>
    );
  }

  if (toolName === "amend_threat_model") {
    const addendum = (args.addendum as string) ?? "";
    const count = structured?.amendment_count as number | undefined;
    return (
      <div>
        {header}
        {count != null && (
          <div className="mt-1.5 text-subtle text-xs">{count} amendment{count === 1 ? "" : "s"} on this model</div>
        )}
        {addendum && <div className="mt-1.5"><TruncatedText text={addendum} maxLines={10} /></div>}
      </div>
    );
  }

  const cleared = (structured?.amendments_cleared as number | undefined) ?? 0;
  const content = (args.content as string) ?? "";
  return (
    <div>
      {header}
      {/* Saving folds amendments away — the one destructive thing this tool does. */}
      {cleared > 0 && (
        <div className="mt-1.5 flex items-center gap-1.5 text-medium text-xs">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span>Cleared {cleared} amendment{cleared === 1 ? "" : "s"}</span>
        </div>
      )}
      {content && <div className="mt-2"><TruncatedText text={content} maxLines={14} /></div>}
    </div>
  );
}
