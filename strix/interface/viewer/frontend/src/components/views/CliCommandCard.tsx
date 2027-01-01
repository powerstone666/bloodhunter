import { useState } from "react";
import { Check, Copy } from "lucide-react";

export function CliCommandCard({ target }: { target: string }) {
  const [copied, setCopied] = useState(false);
  const cmd = `uv run bloodhunter --target "${target}" --scan-mode deep`;
  return (
    <section className="card" data-reveal>
      <div className="card-head">
        <h2 className="text-base font-semibold">Run this scan again</h2>
      </div>
      <div className="card-body">
      <div className="flex items-center gap-2 rounded-control bg-surface-2 py-1 pr-1 pl-3">
        <code className="min-w-0 flex-1 overflow-x-auto py-2 font-mono text-sm whitespace-nowrap">{cmd}</code>
        <button
          type="button"
          onClick={() => {
            void navigator.clipboard?.writeText(cmd);
            setCopied(true);
            setTimeout(() => setCopied(false), 1600);
          }}
          className="btn btn-ghost"
        >
          {copied ? <Check className="h-4 w-4" aria-hidden="true" /> : <Copy className="h-4 w-4" aria-hidden="true" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      </div>
    </section>
  );
}
