import { useLayoutEffect, useRef, useState } from "react";
import { ArrowUp } from "lucide-react";
import { Spinner } from "@/components/ui";
import { steerAgent } from "@/data/serverSource";
import { track } from "@/lib/cta";

/**
 * The chat box under an agent's session. Always visible, so when messages cannot
 * be sent it stays on screen, disabled, and says why.
 */
export function ScanPromptComposer({
  agentId,
  agentName,
  unavailable,
}: {
  agentId: string;
  agentName: string;
  /** Why messages cannot be sent right now; null when they can. */
  unavailable: string | null;
}) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [value, setValue] = useState("");
  const [sending, setSending] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; failed: boolean } | null>(null);

  // Grow the textarea with its content, capped by max-h.
  useLayoutEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);

  const canSend = !unavailable && !sending && value.trim().length > 0;

  const send = async () => {
    if (!canSend) return;
    setSending(true);
    setFeedback(null);
    const res = await steerAgent(agentId, value.trim());
    setSending(false);
    if (res.ok) {
      setValue("");
      setFeedback({ text: `Sent to ${agentName}`, failed: false });
      track("agent_steered");
    } else {
      setFeedback({
        text:
          res.error === "not_delivered"
            ? "Could not reach that agent (it may have finished)."
            : "Could not send that message. Try again.",
        failed: true,
      });
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl">
      <form
        className="flex items-end gap-2 rounded-3xl border border-line bg-surface py-2 pr-2 pl-5 shadow-float focus-within:border-primary"
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <textarea
          ref={textareaRef}
          rows={1}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void send();
            }
          }}
          placeholder={unavailable ? "Messages are turned off" : `Message ${agentName}`}
          aria-label={`Message ${agentName}`}
          maxLength={4000}
          disabled={Boolean(unavailable) || sending}
          className="block max-h-40 min-w-0 flex-1 resize-none self-center overflow-y-auto border-0 bg-transparent p-0 text-base leading-6 text-fg placeholder:text-subtle focus:outline-none disabled:opacity-60"
        />
        <button type="submit" disabled={!canSend} className="btn btn-primary btn-icon shrink-0 rounded-full" aria-label="Send message" title="Send message">
          {sending ? <Spinner /> : <ArrowUp className="h-5 w-5" aria-hidden="true" />}
        </button>
      </form>
      <p className={`mt-2 text-center text-xs ${feedback?.failed ? "text-critical" : "text-muted"}`} role="status">
        {unavailable ?? feedback?.text ?? "Enter to send, Shift + Enter for a new line."}
      </p>
    </div>
  );
}

export default ScanPromptComposer;
