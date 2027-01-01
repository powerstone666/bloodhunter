"use client";

import { Bot } from "lucide-react";
import Markdown from "./Markdown";

/** Markdown defaults to small muted text; chat turns need to read comfortably. */
const READABLE = "!text-base !leading-7 !text-fg";

/** A turn in the agent's session: the user on the right in a bubble, the agent as open text. */
export default function ChatBubble({ role, content }: { role: string; content: string }) {
  if (role === "user" || role === "human") {
    return (
      <div className="flex justify-end">
        <span className="sr-only">You said</span>
        <div className="min-w-0 max-w-[85%] rounded-3xl bg-surface-2 px-5 py-3">
          <Markdown text={content} className={READABLE} />
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-3">
      <div aria-hidden="true" className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line text-primary">
        <Bot className="h-4 w-4" />
      </div>
      <span className="sr-only">Agent said</span>
      <Markdown text={content} className={`${READABLE} flex-1`} />
    </div>
  );
}
