import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import type { RunsPayload } from "@/data/serverSource";
import { runTitle } from "@/lib/target-utils";

export function RunSwitcher({
  runs,
  activeRun,
  fallback,
  onSelect,
}: {
  runs: RunsPayload;
  activeRun: string | null;
  fallback: string;
  onSelect: (name: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const current = runs.runs.find((r) => r.name === activeRun);
  const label = current ? runTitle(current.target, current.name) : fallback;

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !root.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("keydown", close);
    document.addEventListener("pointerdown", close);
    return () => {
      document.removeEventListener("keydown", close);
      document.removeEventListener("pointerdown", close);
    };
  }, [open]);

  return (
    <div ref={root} className="relative min-w-0">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} className="btn btn-secondary max-w-full">
        <span className="max-w-28 truncate sm:max-w-56">{label}</span>
        <ChevronDown className="h-4 w-4 text-subtle" aria-hidden="true" />
      </button>
      {open && (
        <ul className="panel scrollbar-thin fixed inset-x-4 top-16 z-40 max-h-80 overflow-y-auto p-1 shadow-float sm:absolute sm:inset-x-auto sm:top-12 sm:right-0 sm:w-80">
          {runs.runs.map((r) => {
            const c = r.severity_counts;
            const active = r.name === activeRun;
            return (
              <li key={r.name}>
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    onSelect(r.name);
                  }}
                  aria-current={active ? "true" : undefined}
                  className={`flex min-h-12 w-full items-center gap-2 rounded-control px-3 text-left text-sm hover:bg-surface-2 ${
                    active ? "bg-primary-soft" : ""
                  }`}
                >
                  <Check className={`h-4 w-4 shrink-0 text-primary ${active ? "" : "invisible"}`} aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate">{runTitle(r.target, r.name)}</span>
                  <span className="text-xs text-subtle tabular-nums">
                    {c.critical + c.high + c.medium + c.low} findings
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
