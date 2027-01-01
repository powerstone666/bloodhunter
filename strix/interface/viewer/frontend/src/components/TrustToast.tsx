import { useState } from "react";
import { ShieldCheck, X } from "lucide-react";

const DISMISS_KEY = "strix_viewer_trust_dismissed";

/**
 * One-time privacy notice, shown as a toast pinned over the sidebar. Dismissing
 * it persists to localStorage so it never returns on reload or view changes.
 */
export function TrustToast({ message }: { message: string }) {
  const [dismissed, setDismissed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(DISMISS_KEY) === "1";
    } catch {
      return false;
    }
  });

  if (dismissed) return null;

  const dismiss = () => {
    try {
      localStorage.setItem(DISMISS_KEY, "1");
    } catch {
      /* non-fatal: worst case the toast shows again next session */
    }
    setDismissed(true);
  };

  return (
    <div
      className="fixed bottom-3 left-3 z-[60] mr-3 max-w-xs rounded-card border border-line bg-surface py-1 pr-1 pl-4 shadow-float"
      role="status"
    >
      <div className="flex items-start gap-2">
        <ShieldCheck className="mt-3.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
        <p className="min-w-0 py-3 text-xs leading-relaxed text-muted">{message}</p>
        <button
          type="button"
          onClick={dismiss}
          aria-label="Dismiss"
          className="btn btn-ghost h-12 w-12 shrink-0 px-0"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

export default TrustToast;
