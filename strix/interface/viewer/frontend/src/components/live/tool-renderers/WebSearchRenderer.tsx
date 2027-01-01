"use client";

import type { ToolRendererProps } from "@/types/events";
import { TruncatedText } from "./ToolCard";

export default function WebSearchRenderer({ args, result }: ToolRendererProps) {
  const query = (args.query as string) ?? (args.search_query as string) ?? "";
  const res = result as Record<string, unknown> | null;
  const content = res ? (res.content as string) ?? null : null;
  const error = res && !res.success ? (res.message as string) ?? null : null;

  return (
    <div>
      <span className="text-fg font-semibold text-sm">Searching the web</span>
      {query && <div className="text-muted text-sm mt-0.5 break-words">{query}</div>}
      {error && <div className="text-critical text-sm mt-1.5">{error}</div>}
      {content && (
        <div className="mt-2">
          <TruncatedText text={content} maxLines={15} />
        </div>
      )}
    </div>
  );
}
