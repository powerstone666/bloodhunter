import { useEffect, useState } from "react";
import { X, ExternalLink } from "lucide-react";
import { SIGNUP_URL, PRICING_URL, DEMO_URL, ctaUrl, trackCta } from "@/lib/cta";

/**
 * Dialog shown when a platform feature is clicked in the sidebar: a short
 * description of the feature plus what Strix Cloud includes. The local viewer
 * has no billing, so both CTAs link out to the public sign-up / pricing pages.
 */

const CLOUD_HIGHLIGHTS = [
  "PR security reviews",
  "Attack surface monitoring",
  "Real-time threat intelligence",
  "Scheduled pentesting",
  "One-click autofix",
  "Jira, Linear and Slack integrations",
];

export function UpgradeModal({
  open,
  onClose,
  description,
  source = "sidebar",
}: {
  open: boolean;
  onClose: () => void;
  /** A short sentence describing what the clicked feature does. */
  description: string;
  source?: string;
}) {
  // Keep the dialog mounted through its exit animation: `render` controls
  // presence in the DOM and `state` ("open"/"closed") drives the keyframe. On
  // close we flip to "closed", let the 200ms animation play, then unmount --
  // the same lifecycle Radix gives shadcn's Dialog.
  const [render, setRender] = useState(open);
  const [state, setState] = useState<"open" | "closed">(open ? "open" : "closed");

  useEffect(() => {
    if (open) {
      setRender(true);
      setState("open");
      return;
    }
    setState("closed");
    const t = setTimeout(() => setRender(false), 200);
    return () => clearTimeout(t);
  }, [open]);

  useEffect(() => {
    if (!render) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [render, onClose]);

  if (!render) return null;

  return (
    <div
      data-state={state}
      className="fixed inset-0 z-50 flex items-center justify-center bg-scrim p-4 transition-opacity duration-200 data-[state=closed]:opacity-0 starting:opacity-0"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Upgrade your plan"
    >
      <div
        data-state={state}
        className="panel relative max-h-full w-full max-w-md overflow-y-auto p-4 shadow-float transition-transform duration-200 data-[state=closed]:scale-95 sm:p-6 starting:scale-95"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="btn btn-ghost absolute top-2 right-2 h-12 w-12 px-0"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>

        <div className="pr-12">
          <h2 className="text-lg font-semibold text-fg">Available in BloodHunter Cloud</h2>
          {description && <p className="mt-2 text-base leading-relaxed text-muted">{description}</p>}
        </div>

        <div className="space-y-6 pt-6">
          <div className="rounded-control bg-surface-2 p-4">
            <p className="mb-3 text-sm font-medium text-fg">BloodHunter Cloud also includes</p>
            <ul className="list-disc space-y-2 pl-5 text-sm text-muted marker:text-primary">
              {CLOUD_HIGHLIGHTS.map((label) => (
                <li key={label}>{label}</li>
              ))}
            </ul>
          </div>

          <div className="flex flex-col gap-2">
            <a
              href={ctaUrl(SIGNUP_URL, "upgrade_try_free")}
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => trackCta("upgrade_try_free", source)}
              className="btn btn-primary w-full"
            >
              Open BloodHunter Cloud
              <ExternalLink className="h-4 w-4" aria-hidden="true" />
            </a>
            <a
              href={ctaUrl(PRICING_URL, "upgrade_view_plans")}
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => trackCta("upgrade_view_plans", source)}
              className="btn btn-secondary w-full"
            >
              Learn more
              <ExternalLink className="h-4 w-4" aria-hidden="true" />
            </a>
          </div>

          <p className="text-center text-xs text-subtle">
            SSO, compliance reports, or a private deployment?{" "}
            <a
              href={ctaUrl(DEMO_URL, "upgrade_book_demo")}
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => trackCta("upgrade_book_demo", source)}
              className="inline-block py-4 font-medium whitespace-nowrap text-primary underline underline-offset-2 hover:text-primary-hover"
            >
              Try BloodHunter Enterprise
            </a>
          </p>
        </div>
      </div>
    </div>
  );
}

export default UpgradeModal;
