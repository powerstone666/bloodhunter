"use client";

import { useState } from "react";
import Markdown from "./Markdown";
import hljs from "@/lib/hljs";

const OUTPUT_PREVIEW_LINES = 6;
const CODE_PREVIEW_LINES = 20;

/** Quiet text button for the show more toggles; .btn gives it a 48px hit area. */
const TOGGLE_CLASS = "btn btn-ghost -ml-3 mt-1 px-3 text-primary";

/** Truncatable markdown text with "Show more" */
export function TruncatedText({ text, maxLines = 20 }: { text: string; maxLines?: number }) {
  const [expanded, setExpanded] = useState(false);
  const lines = text.trimEnd().split("\n");
  const needsTruncation = lines.length > maxLines;

  return (
    <div>
      <div
        className={expanded && needsTruncation ? "max-h-[1200px] overflow-auto" : ""}
        style={!expanded && needsTruncation ? { display: "-webkit-box", WebkitLineClamp: maxLines, WebkitBoxOrient: "vertical", overflow: "hidden" } : undefined}
      >
        <Markdown text={text} />
      </div>
      {needsTruncation && (
        <button onClick={() => setExpanded(!expanded)} className={TOGGLE_CLASS}>
          {expanded ? "Show less" : "Show more"}
        </button>
      )}
    </div>
  );
}

/** Code/output block — truncates to a preview with "Show more", expanded view scrolls */
export function CodeBlock({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  const [expanded, setExpanded] = useState(false);

  const isString = typeof children === "string";
  const lines = isString ? (children as string).trimEnd().split("\n") : null;
  const needsTruncation = lines !== null && lines.length > OUTPUT_PREVIEW_LINES;
  const displayContent = needsTruncation && !expanded
    ? lines!.slice(0, OUTPUT_PREVIEW_LINES).join("\n")
    : children;

  return (
    <div>
      <pre className={`mt-1.5 rounded-control bg-surface-2 px-3 py-2 font-mono text-sm leading-relaxed whitespace-pre-wrap break-words text-fg ${
        expanded ? "overflow-auto max-h-[1200px]" : "overflow-hidden"
      } ${className}`}>
        {displayContent}
      </pre>
      {needsTruncation && (
        <button
          onClick={() => setExpanded(!expanded)}
          className={TOGGLE_CLASS}
        >
          {expanded ? "Show less" : "Show more"}
        </button>
      )}
    </div>
  );
}

/** Syntax-highlighted code block — no border, no line numbers, a soft surface.
 *  Pass `collapsible` to get a "Show more" toggle instead of a scroll cap. */
export function SyntaxBlock({ code, language, className = "", collapsible = false }: { code: string; language?: string; className?: string; collapsible?: boolean }) {
  const [expanded, setExpanded] = useState(false);

  const lines = code.trimEnd().split("\n");
  const needsTruncation = collapsible && lines.length > CODE_PREVIEW_LINES;
  const displayCode = needsTruncation && !expanded
    ? lines.slice(0, CODE_PREVIEW_LINES).join("\n")
    : code;

  let highlighted: string;
  try {
    highlighted = language
      ? hljs.highlight(displayCode, { language, ignoreIllegals: true }).value
      : hljs.highlightAuto(displayCode).value;
  } catch {
    highlighted = hljs.highlightAuto(displayCode).value;
  }

  return (
    <div>
      <pre className={`mt-1.5 rounded-control bg-surface-2 px-3 py-2 font-mono text-xs leading-relaxed whitespace-pre-wrap break-all text-fg scrollbar-thin ${
        collapsible
          ? expanded ? "overflow-auto max-h-[1200px]" : "overflow-hidden"
          : "overflow-auto max-h-[400px]"
      } ${className}`}>
        <code dangerouslySetInnerHTML={{ __html: highlighted }} />
      </pre>
      {needsTruncation && (
        <button onClick={() => setExpanded(!expanded)} className={TOGGLE_CLASS}>
          {expanded ? "Show less" : "Show more"}
        </button>
      )}
    </div>
  );
}
