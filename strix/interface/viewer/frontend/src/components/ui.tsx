import { useRef, type ReactNode } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";

/** Original spot art: a radar sweep over a document. Colours come from tokens. */
function EmptyArt() {
  return (
    <svg viewBox="0 0 160 112" className="h-24 w-36" aria-hidden="true">
      <ellipse cx="80" cy="100" rx="62" ry="7" className="fill-surface-2" />
      <rect x="34" y="14" width="66" height="82" rx="8" className="fill-surface stroke-line-strong" strokeWidth="1.5" />
      <path d="M46 32h42M46 44h30M46 56h36" className="stroke-line" strokeWidth="5" strokeLinecap="round" />
      <circle cx="104" cy="66" r="26" className="fill-primary-soft stroke-primary" strokeWidth="2.5" />
      <circle cx="104" cy="66" r="13" className="fill-none stroke-primary/50" strokeWidth="1.5" />
      <path d="M104 66l16-16" className="stroke-primary" strokeWidth="2.5" strokeLinecap="round" />
      <circle cx="112" cy="74" r="3.5" className="fill-high" />
      <path d="M123 85l14 14" className="stroke-primary" strokeWidth="6" strokeLinecap="round" />
    </svg>
  );
}

export function EmptyState({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-4 py-12 text-center">
      <EmptyArt />
      <h3 className="mt-4 text-base font-semibold text-fg">{title}</h3>
      {body && <p className="mt-1 max-w-sm text-sm text-muted">{body}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Spinner({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <span
      className={`inline-block animate-spin rounded-full border-2 border-current border-t-transparent ${className}`}
      aria-hidden="true"
    />
  );
}

/** Counts up to `value`; stays static under reduced motion. */
export function CountUp({ value }: { value: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const shown = useRef(0);
  useGSAP(
    () => {
      const el = ref.current;
      if (!el || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      const state = { n: shown.current };
      el.textContent = String(state.n);
      gsap.to(state, {
        n: value,
        duration: 0.6,
        ease: "power2.out",
        onUpdate: () => {
          shown.current = Math.round(state.n);
          el.textContent = String(shown.current);
        },
        onComplete: () => {
          el.textContent = String(value);
        },
      });
    },
    { dependencies: [value] }
  );
  return <span ref={ref}>{value}</span>;
}
