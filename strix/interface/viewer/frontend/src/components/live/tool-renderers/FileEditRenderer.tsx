"use client";

import type { ToolRendererProps } from "@/types/events";
import { shortPath } from "./utils";

const DIFF_PREVIEW_LINES = 30;

export default function FileEditRenderer({ toolName, args }: ToolRendererProps) {
  const filePath = (args.path as string) ?? (args.file_path as string) ?? "";
  const command = (args.command as string) ?? "";
  const oldStr = (args.old_str as string) ?? "";
  const newStr = (args.new_str as string) ?? "";
  const regex = (args.regex as string) ?? "";

  let label: string;
  if (toolName === "list_files") label = "List";
  else if (toolName === "search_files") label = "Search";
  else if (command === "view") label = "View";
  else if (command === "create") label = "Create";
  else if (command === "str_replace") label = "Edit";
  else if (command === "undo_edit") label = "Undo";
  else if (command === "insert") label = "Insert";
  else label = "File";

  const pathDisplay = filePath ? shortPath(filePath) : "";
  const regexDisplay = regex ? ` /${regex}/` : "";

  const oldLines = oldStr ? oldStr.split("\n") : [];
  const newLines = newStr ? newStr.split("\n") : [];
  const totalLines = oldLines.length + newLines.length;
  const truncated = totalLines > DIFF_PREVIEW_LINES;

  // If truncated, split the budget proportionally
  const oldBudget = truncated ? Math.round(DIFF_PREVIEW_LINES * (oldLines.length / totalLines)) : oldLines.length;
  const newBudget = truncated ? DIFF_PREVIEW_LINES - oldBudget : newLines.length;

  return (
    <div>
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="text-fg font-semibold text-sm shrink-0">{label}</span>
        {pathDisplay && <span className="text-muted font-mono text-sm break-all">{pathDisplay}</span>}
      </div>
      {regexDisplay && (
        <div className="text-muted font-mono text-sm break-all mt-0.5">{regexDisplay}</div>
      )}
      {(oldStr || newStr) && (
        <div className="mt-1.5 rounded-control bg-surface-2 px-3 py-2 font-mono text-sm leading-relaxed whitespace-pre-wrap break-all">
          {oldLines.slice(0, oldBudget).map((line, i) => (
            <div key={`o${i}`} className="text-critical">
              <span className="select-none text-critical mr-1">-</span>{line}
            </div>
          ))}
          {newLines.slice(0, newBudget).map((line, i) => (
            <div key={`n${i}`} className="text-success">
              <span className="select-none text-success mr-1">+</span>{line}
            </div>
          ))}
          {truncated && (
            <div className="text-subtle mt-0.5">... {totalLines - DIFF_PREVIEW_LINES} more lines</div>
          )}
        </div>
      )}
    </div>
  );
}
