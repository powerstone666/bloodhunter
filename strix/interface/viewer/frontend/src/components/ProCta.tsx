import React, { useState } from "react";
import { SIGNUP_URL, ctaUrl, trackCta } from "@/lib/cta";

/**
 * Lightweight hover tooltip. Wraps a trigger and reveals `text` above it on
 * hover/focus. Plain Tailwind + local state (no radix vendored).
 */
export function Tooltip({
  text,
  children,
  className = "",
}: {
  text: string;
  children: React.ReactNode;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <span
      className={`relative inline-flex ${className}`}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
    >
      {children}
      {open && (
        <span
          role="tooltip"
          className="pointer-events-none absolute bottom-full left-1/2 z-50 mb-2 w-max max-w-60 -translate-x-1/2 rounded-control border border-line bg-surface px-2.5 py-1.5 text-xs text-fg shadow-float"
        >
          {text}
        </span>
      )}
    </span>
  );
}

/**
 * Compact inline CTA button that links out to sign-up in a new tab, with a
 * hover tooltip one-liner. Used in per-surface rows where a full card is too
 * heavy.
 */
export function ProInlineCta({
  label,
  desc,
  slug,
  icon: Icon,
  surface,
  href = SIGNUP_URL,
  primary = false,
}: {
  label: string;
  desc: string;
  slug: string;
  icon: React.ElementType;
  surface?: string;
  /** Destination before attribution params. Defaults to cloud sign-up. */
  href?: string;
  /** Filled primary button instead of the outlined default. */
  primary?: boolean;
}) {
  return (
    <Tooltip text={desc}>
      <a
        href={ctaUrl(href, slug)}
        target="_blank"
        rel="noopener noreferrer"
        onClick={() => trackCta(slug, surface)}
        className={`btn group ${primary ? "btn-primary" : "btn-secondary"}`}
      >
        <Icon
          className={primary ? "h-4 w-4" : "h-4 w-4 text-muted transition-colors group-hover:text-primary"}
          aria-hidden="true"
        />
        <span>{label}</span>
      </a>
    </Tooltip>
  );
}
