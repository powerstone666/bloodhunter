import { useState } from "react";
import { ArrowLeft, AlertCircle, CheckCircle2 } from "lucide-react";
import { Spinner } from "@/components/ui";
import { submitFeedback } from "@/data/serverSource";
import type { View } from "@/App";

const MAX_MESSAGE = 5000;

const ERROR_COPY: Record<string, string> = {
  invalid_email: "That email doesn't look right.",
  invalid_message: "Please write a little more.",
  unavailable: "Couldn't send that just now. Try again.",
};

/**
 * Feedback & support form. Collects a message plus a work email (no
 * verification — the email is taken as-is) and relays it to Strix via the local
 * server. Mirrors EmailReportView's centered-card styling and palette.
 */
export default function FeedbackView({
  defaultEmail,
  onExit,
}: {
  defaultEmail: string | null;
  onExit: (dest: View) => void;
}) {
  const [message, setMessage] = useState("");
  const [email, setEmail] = useState(defaultEmail ?? "");
  const [step, setStep] = useState<"form" | "sending" | "sent">("form");
  const [error, setError] = useState<string | null>(null);

  const canSend = message.trim().length > 0 && email.trim().length > 0 && step !== "sending";

  const send = async () => {
    if (!canSend) return;
    setStep("sending");
    setError(null);
    const result = await submitFeedback(message.trim(), email.trim());
    if (result.ok) {
      setStep("sent");
      return;
    }
    setStep("form");
    setError(ERROR_COPY[result.error] ?? ERROR_COPY.unavailable);
  };

  return (
    <div className="mx-auto max-w-xl space-y-4">
      <button
        onClick={() => onExit("overview")}
        type="button"
        className="btn btn-ghost -ml-4"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to results
      </button>

      <h1 className="text-2xl font-semibold text-fg">Feedback &amp; support</h1>

      <div data-reveal className="card w-full py-6">
        {step === "sent" ? (
          <div className="flex items-start gap-3">
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-success" aria-hidden="true" />
            <div className="min-w-0" role="status">
              <p className="text-base font-semibold text-fg">Thanks, we got it.</p>
              <p className="mt-1 text-sm text-muted">
                We read every message. If it needs a reply, we&apos;ll reach out to the email you gave.
              </p>
              <button
                type="button"
                onClick={() => {
                  setMessage("");
                  setStep("form");
                }}
                className="btn btn-secondary mt-4"
              >
                Send more feedback
              </button>
            </div>
          </div>
        ) : (
          <>
            <p className="mb-4 text-sm text-muted">
              Bugs, feature requests, or anything else. Tell us what&apos;s on your mind.
            </p>

            {error && (
              <div role="alert" className="mb-4 flex items-start gap-2 rounded-control border border-critical px-3 py-2">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-critical" aria-hidden="true" />
                <p className="text-sm text-critical">{error}</p>
              </div>
            )}

            <label className="block">
              <span className="mb-2 block text-sm font-medium text-muted">Your feedback</span>
              <textarea
                autoFocus
                value={message}
                maxLength={MAX_MESSAGE}
                onChange={(e) => setMessage(e.target.value)}
                rows={5}
                placeholder="What's working, what's not, what you'd love to see…"
                className="field resize-y py-3"
              />
            </label>

            <label className="mt-4 block">
              <span className="mb-2 block text-sm font-medium text-muted">Your work email</span>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="field"
              />
            </label>

            <button
              type="button"
              onClick={() => void send()}
              aria-busy={step === "sending"}
              disabled={!canSend}
              className="btn btn-primary mt-4 w-full"
            >
              {step === "sending" && <Spinner />}
              {step === "sending" ? "Sending…" : "Send feedback"}
            </button>
          </>
        )}
      </div>
    </div>
  );
}
