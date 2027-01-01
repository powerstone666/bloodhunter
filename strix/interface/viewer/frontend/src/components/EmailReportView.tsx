import { useEffect, useRef, useState } from "react";
import { Copy, Check, AlertCircle, ArrowLeft } from "lucide-react";
import {
  otpStart,
  otpVerify,
  sendReport,
  type AuthStatus,
} from "@/data/serverSource";
import { Spinner } from "@/components/ui";
import { track } from "@/lib/cta";

/**
 * The email-report / email-verification flow rendered as its own page (not a
 * modal, so it never floats over another surface). Report mode ends in the
 * one-time password panel; verify mode just confirms the email and returns to
 * the caller. The page unmounts when you navigate away, so state resets each
 * time it is opened.
 */

type Step = "disclosure" | "email" | "code" | "sending" | "password";

interface EmailReportViewProps {
  activeRun: string | null;
  auth: AuthStatus | null;
  purpose: "report" | "verify";
  /**
   * Skip the report disclosure and start the flow directly (used by the
   * Overview CTA, which already states the tradeoff). Unverified users land on
   * the email step; already-verified users send immediately.
   */
  skipDisclosure?: boolean;
  /** Refresh auth + runs after a successful verify (lifts state to App). */
  onAuthChanged: () => void;
  /** Leave this page (report "Done" -> overview; verify success -> history). */
  onExit: (dest: "overview" | "history") => void;
}

const OTP_START_ERRORS: Record<string, string> = {
  work_email_required: "Please use your work email, not a personal one.",
  rate_limited: "Too many requests. Wait a minute and try again.",
  invalid_email: "That email does not look right. Check it and try again.",
  unavailable: "The email service is unavailable right now. Try again shortly.",
};

const SEND_ERRORS: Record<string, string> = {
  forbidden: "This email was unsubscribed from BloodHunter, so we cannot send to it.",
  too_large: "This report is too large to email. Try a smaller run.",
  unavailable: "The email service is unavailable right now. Try again shortly.",
};

// A small set of common personal providers for instant client-side feedback.
// The relay is authoritative (it checks the full free-email-domains list).
const COMMON_FREE_DOMAINS = new Set([
  "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "outlook.com",
  "hotmail.com", "live.com", "icloud.com", "me.com", "aol.com", "proton.me",
  "protonmail.com", "gmx.com", "mail.com",
]);

export default function EmailReportView({
  activeRun,
  auth,
  purpose,
  skipDisclosure = false,
  onAuthChanged,
  onExit,
}: EmailReportViewProps) {
  const verified = auth?.verified === true;
  const verifyOnly = purpose === "verify";
  // Verify mode (and the Overview CTA, which skips the disclosure) start on the
  // email step; a verified user who skips the disclosure sends immediately.
  const [step, setStep] = useState<Step>(() => {
    if (verifyOnly) return "email";
    if (skipDisclosure) return verified ? "sending" : "email";
    return "disclosure";
  });
  const [email, setEmail] = useState(auth?.email ?? "");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [filename, setFilename] = useState("");
  const [copied, setCopied] = useState(false);
  const [sentTo, setSentTo] = useState("");
  const autoSentRef = useRef(false);

  const doSend = async () => {
    setStep("sending");
    setError(null);
    const result = await sendReport(activeRun);
    if (result.ok) {
      track("report_sent");
      setPassword(result.password);
      setFilename(result.filename);
      setStep("password");
      return;
    }
    if (result.error === "reverify" || result.error === "unverified") {
      setNotice("Your verification expired. Enter your email to verify again.");
      setStep("email");
      return;
    }
    setError(SEND_ERRORS[result.error] ?? "Could not send the report. Try again.");
    setStep("disclosure");
  };

  const startFlow = () => {
    setError(null);
    setNotice(null);
    if (verified) void doSend();
    else setStep("email");
  };

  // A verified user who skipped the disclosure (Overview CTA) sends on arrival.
  useEffect(() => {
    if (!verifyOnly && skipDisclosure && verified && !autoSentRef.current) {
      autoSentRef.current = true;
      void doSend();
    }
    // Run once on mount; the page remounts fresh each time it is opened.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submitEmail = async () => {
    const value = email.trim();
    if (!value) {
      setError("Enter your email to continue.");
      return;
    }
    const domain = value.slice(value.lastIndexOf("@") + 1).toLowerCase();
    if (COMMON_FREE_DOMAINS.has(domain)) {
      track("work_email_required");
      setError(OTP_START_ERRORS.work_email_required);
      return;
    }
    setBusy(true);
    setError(null);
    const result = await otpStart(value);
    setBusy(false);
    if (result.ok) {
      track("email_submitted", { purpose });
      setNotice(`We sent a 6-digit code to ${value}.`);
      setStep("code");
    } else {
      if (result.error === "work_email_required") track("work_email_required");
      setError(OTP_START_ERRORS[result.error] ?? "Could not send a code. Try again.");
    }
  };

  const submitCode = async () => {
    const value = code.trim();
    if (value.length < 4) {
      setError("Enter the 6-digit code from your email.");
      return;
    }
    setBusy(true);
    setError(null);
    const result = await otpVerify(email.trim(), value);
    setBusy(false);
    if (!result.verified) {
      setError("That code did not match. Check it and try again.");
      return;
    }
    track("email_verified", { purpose });
    setSentTo(result.email);
    onAuthChanged();
    if (verifyOnly) onExit("history");
    else void doSend();
  };

  const copyPassword = async () => {
    try {
      await navigator.clipboard.writeText(password);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard may be unavailable; the password is visible to copy manually */
    }
  };

  const confirmationEmail = sentTo || auth?.email || email.trim();

  return (
    <div className="mx-auto max-w-xl space-y-4">
      <button
        onClick={() => onExit(verifyOnly ? "history" : "overview")}
        type="button"
        className="btn btn-ghost -ml-4"
      >
        <ArrowLeft className="h-4 w-4" />
        {verifyOnly ? "Back to past runs" : "Back to results"}
      </button>

      <h1 className="text-2xl font-semibold text-fg">
        {verifyOnly ? "Verify your email" : "Export report to PDF"}
      </h1>

      <div data-reveal className="card w-full py-6">
        <p className="mb-4 text-sm text-muted">
          {verifyOnly
            ? "We send a one-time code to confirm it is you."
            : "Verified by a one-time code sent to your email"}
        </p>

        {error && (
          <div role="alert" className="mb-4 flex items-start gap-2 rounded-control border border-critical px-3 py-2">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-critical" aria-hidden="true" />
            <p className="text-sm text-critical">{error}</p>
          </div>
        )}
        {notice && !error && step !== "password" && (
          <p role="status" className="mb-4 text-sm text-muted">{notice}</p>
        )}

        {step === "disclosure" && (
          <div className="space-y-4">
            <div className="space-y-2 rounded-control bg-surface-2 p-4 text-sm leading-relaxed text-muted">
              <p>
                We email an <span className="font-medium text-fg">encrypted PDF</span>. Nothing else leaves your machine.
              </p>
              <p>Only you hold the password; BloodHunter can&apos;t read it.</p>
            </div>
            <button
              onClick={startFlow}
              type="button"
              className="btn btn-primary w-full"
            >
              Export report
            </button>
            {verified && auth?.email && (
              <p className="text-center text-xs wrap-break-word text-subtle">Sending to {auth.email}</p>
            )}
          </div>
        )}

        {step === "email" && (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              void submitEmail();
            }}
          >
            <label className="block">
              <span className="mb-2 block text-sm font-medium text-muted">Your work email</span>
              <input
                type="email"
                autoFocus
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="field"
              />
            </label>
            <button
              type="submit"
              disabled={busy}
              aria-busy={busy}
              className="btn btn-primary w-full"
            >
              {busy && <Spinner />}
              Send me a code
            </button>
          </form>
        )}

        {step === "code" && (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              void submitCode();
            }}
          >
            <label className="block">
              <span className="mb-2 block text-sm font-medium text-muted">6-digit code</span>
              <input
                inputMode="numeric"
                autoFocus
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                placeholder="123456"
                className="field text-center font-mono text-lg tracking-[0.4em]"
              />
            </label>
            <button
              type="submit"
              disabled={busy}
              aria-busy={busy}
              className="btn btn-primary w-full"
            >
              {busy && <Spinner />}
              {verifyOnly ? "Verify" : "Verify and send"}
            </button>
            <button
              type="button"
              onClick={() => {
                setStep("email");
                setError(null);
                setNotice(null);
              }}
              className="btn btn-ghost w-full"
            >
              Use a different email
            </button>
          </form>
        )}

        {step === "sending" && (
          <div className="flex flex-col items-center gap-3 py-8" role="status" aria-busy="true">
            <Spinner className="h-6 w-6 text-primary" />
            <p className="text-sm text-muted">Generating and encrypting locally...</p>
          </div>
        )}

        {step === "password" && (
          <div className="space-y-4">
            <div className="flex items-start gap-2.5 rounded-control border border-success px-3 py-2.5">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
              <p className="min-w-0 text-sm wrap-break-word text-fg">
                Sent to {confirmationEmail}. Open the attached PDF with this password.
              </p>
            </div>
            <div>
              <span className="mb-2 block text-sm font-medium text-muted">Your one-time password</span>
              <div className="flex flex-wrap items-center gap-3 rounded-control border border-line-strong bg-surface-2 p-3">
                <code className="min-w-0 flex-1 font-mono text-base break-all text-fg">{password}</code>
                <button
                  type="button"
                  onClick={copyPassword}
                  className="btn btn-secondary"
                >
                  {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                  {copied ? "Copied" : "Copy"}
                </button>
              </div>
              <p className="mt-2 text-xs wrap-break-word text-subtle">
                Save this now. BloodHunter never stores it, so we cannot show it again. File:{" "}
                <span className="font-mono text-muted">{filename}</span>
              </p>
            </div>
            <button
              type="button"
              onClick={() => onExit("overview")}
              className="btn btn-secondary w-full"
            >
              Done
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
