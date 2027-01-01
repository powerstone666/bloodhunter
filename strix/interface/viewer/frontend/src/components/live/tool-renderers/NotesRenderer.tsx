"use client";

import type { ToolRendererProps } from "@/types/events";
import Markdown from "./Markdown";

export default function NotesRenderer({ toolName, args, result }: ToolRendererProps) {
  if (toolName === "create_note") {
    const title = (args.title as string) ?? "";
    const content = (args.content as string) ?? "";
    const category = (args.category as string) ?? "general";
    return (
      <div>
        <div className="flex items-center gap-2">
          <span className="text-fg font-semibold text-sm">Note</span>
          <span className="text-subtle text-sm">({category})</span>
        </div>
        {title && <div className="mt-1.5 text-muted text-sm">{title}</div>}
        {content && <div className="mt-1"><Markdown text={content} /></div>}
      </div>
    );
  }

  if (toolName === "delete_note") {
    return <span className="text-fg font-semibold text-sm">Note removed</span>;
  }

  if (toolName === "update_note") {
    const title = (args.title as string) ?? "";
    const content = (args.content as string) ?? "";
    return (
      <div>
        <span className="text-fg font-semibold text-sm">Note updated</span>
        {title && <div className="mt-1.5 text-muted text-sm">{title}</div>}
        {content && <div className="mt-1"><Markdown text={content} /></div>}
      </div>
    );
  }

  if (toolName === "get_note") {
    const res = result as Record<string, unknown> | null;
    const note = res && typeof res === "object" && res.success
      ? (res.note as Record<string, string> | undefined)
      : undefined;
    return (
      <div>
        <span className="text-fg font-semibold text-sm">Note read</span>
        {note && (
          <>
            <div className="mt-1.5 text-muted text-sm">
              {note.title ?? "(untitled)"}
              <span className="text-subtle ml-1">({note.category ?? "general"})</span>
              {(note.by_you || note.agent_name) && (
                <span className="text-subtle ml-1 text-xs">by {note.by_you ? "you" : note.agent_name}</span>
              )}
            </div>
            {note.content && <div className="mt-1"><Markdown text={note.content} /></div>}
          </>
        )}
      </div>
    );
  }

  if (toolName === "list_notes") {
    const res = result as Record<string, unknown> | null;
    let notes: Array<Record<string, string>> = [];
    if (res && typeof res === "object" && res.success) {
      const rawNotes = res.notes;
      notes = Array.isArray(rawNotes) ? rawNotes as Array<Record<string, string>> : [];
    }
    return (
      <div>
        <span className="text-fg font-semibold text-sm">Notes</span>
        {notes.length > 0 ? (
          <div className="mt-1.5 space-y-0.5">
            {notes.map((n, i) => (
              <div key={i} className="text-sm break-words">
                <span className="text-subtle mr-1">-</span>
                <span className="text-muted">{n.title ?? "(untitled)"}</span>
                <span className="text-subtle ml-1">({n.category ?? "general"})</span>
                {(n.by_you || n.agent_name) && (
                  <span className="text-subtle ml-1 text-xs">by {n.by_you ? "you" : n.agent_name}</span>
                )}
                {n.content && <div className="ml-3"><Markdown text={n.content} /></div>}
              </div>
            ))}
          </div>
        ) : <div className="mt-1 text-subtle text-xs">No notes</div>}
      </div>
    );
  }

  return <span className="text-fg font-semibold text-sm">Note</span>;
}
