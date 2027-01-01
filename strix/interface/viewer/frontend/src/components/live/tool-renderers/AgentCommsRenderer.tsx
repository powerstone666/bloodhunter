"use client";

import type { ToolRendererProps } from "@/types/events";
import { TruncatedText } from "./ToolCard";

export default function AgentCommsRenderer({ toolName, args }: ToolRendererProps) {
  if (toolName === "create_agent") {
    const name = (args.name as string) ?? (args.agent_name as string) ?? "";
    const task = (args.task as string) ?? "";
    return (
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-fg font-semibold text-sm">Spawning</span>
          {name && <span className="text-primary font-semibold text-sm break-all">{name}</span>}
        </div>
        {task && <div className="mt-1.5"><TruncatedText text={task} maxLines={15} /></div>}
      </div>
    );
  }

  if (toolName === "agent_finish") {
    const summary = (args.result_summary as string) ?? "";
    const success = args.success as boolean | undefined;
    const rawFindings = args.findings;
    const findings = Array.isArray(rawFindings) ? rawFindings as string[] : undefined;
    return (
      <div>
        <span className={`font-semibold text-sm ${success === false ? "text-critical" : "text-success"}`}>
          {success === false ? "Agent failed" : "Agent completed"}
        </span>
        {summary && <div className="mt-1.5"><TruncatedText text={summary} maxLines={20} /></div>}
        {findings && findings.length > 0 && (
          <div className="mt-1.5 space-y-0.5">
            {findings.map((f, i) => (
              <div key={i} className="text-sm text-muted"><span className="text-subtle mr-1">•</span>{typeof f === "string" ? f : JSON.stringify(f)}</div>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (toolName === "send_message_to_agent") {
    const message = (args.message as string) ?? "";
    const agentId = (args.target_agent_id as string) ?? (args.agent_id as string) ?? "";
    return (
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-fg font-semibold text-sm">Message</span>
          {agentId && <span className="text-muted text-sm">to {agentId.slice(0, 16)}</span>}
        </div>
        {message && <div className="mt-1.5"><TruncatedText text={message} maxLines={20} /></div>}
      </div>
    );
  }

  if (toolName === "wait_for_agents") {
    const reason = (args.reason as string) ?? "";
    return (
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-fg font-semibold text-sm">Waiting</span>
        {reason && <span className="text-muted text-sm min-w-0 break-words">{reason}</span>}
      </div>
    );
  }

  if (toolName === "stop_agent") {
    const targetAgentId = (args.target_agent_id as string) ?? "";
    const cascade = args.cascade !== false;
    const reason = (args.reason as string) ?? "";
    return (
      <div>
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-critical font-semibold text-sm">Stopping</span>
          {targetAgentId && <span className="text-muted text-sm">{targetAgentId.slice(0, 16)}</span>}
          {cascade && <span className="text-subtle text-sm">and descendants</span>}
        </div>
        {reason && <div className="mt-1.5 text-muted text-sm">{reason}</div>}
      </div>
    );
  }

  if (toolName === "view_agent_graph") {
    return (
      <span className="text-fg font-semibold text-sm">Viewing agents graph</span>
    );
  }

  return (
    <span className="text-fg font-semibold text-sm">{toolName.replace(/_/g, " ")}</span>
  );
}
