"use client";

/**
 * "Why?" and "Draft notice" for one alert. Reasons are shown as possibilities
 * with what was checked; a notice is a draft to edit and copy. Nothing is sent.
 */
import { useState } from "react";
import type { AlertItem } from "@/services/api";
import { EXPLAINABLE, draftNotice, explainAlert } from "@/services/assistant";
import type { DraftReply, DraftStyle, WhyReply } from "@/services/assistant";

const BUTTON =
  "rounded-lg border border-white/20 bg-white/10 px-2.5 py-1 text-xs font-medium text-white hover:border-[#c6e75a] disabled:opacity-50";

export default function AlertAssist({ alert }: { alert: AlertItem }) {
  const [open, setOpen] = useState<"why" | "draft" | null>(null);
  const [why, setWhy] = useState<WhyReply | null>(null);
  const [draft, setDraft] = useState<DraftReply | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);

  if (!EXPLAINABLE.includes(alert.domain?.toLowerCase() ?? "")) return null;

  const run = async (task: () => Promise<void>) => {
    setBusy(true);
    setFailed(false);
    try {
      await task();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  const showWhy = () => {
    setOpen("why");
    if (!why || why.source === "unavailable") void run(async () => setWhy(await explainAlert(alert)));
  };

  const write = (style: DraftStyle) => {
    setOpen("draft");
    setCopied(false);
    void run(async () => {
      const reply = await draftNotice(alert, style);
      setDraft(reply);
      setText(reply.text);
    });
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="mt-2">
      <div className="flex flex-wrap gap-2">
        <button type="button" className={BUTTON} disabled={busy} onClick={showWhy}>Why?</button>
        <button type="button" className={BUTTON} disabled={busy} onClick={() => write("notice")}>Draft notice</button>
        {open && (
          <button type="button" className={BUTTON} onClick={() => setOpen(null)}>Hide</button>
        )}
      </div>

      {open && (
        <div data-testid="alert-assist" className="mt-2 rounded-lg bg-white/10 p-3 text-xs text-white space-y-2">
          {busy && <p role="status">{open === "why" ? "Checking related data..." : "Writing a draft..."}</p>}
          {!busy && failed && <p role="alert">That did not work. Try again in a moment.</p>}

          {!busy && !failed && open === "why" && why && (
            <>
              {why.source === "unavailable" && <p>The AI could not look for reasons right now.</p>}
              {why.source === "ai" && why.reasons.length === 0 && (
                <p>No reason can be told from the data UrbanOS has.</p>
              )}
              {why.reasons.length > 0 && (
                <>
                  <p className="font-semibold text-[#c6e75a]">Possible reasons, not confirmed</p>
                  <ul className="space-y-1">
                    {why.reasons.map((reason) => (
                      <li key={reason.text}>
                        {reason.text} <span className="text-white/70">Based on: {reason.based_on.join(", ")}.</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              <p className="font-semibold">What was checked, as of now</p>
              <ul className="space-y-0.5 text-white/70">
                {why.checked.map((line) => <li key={line}>{line}</li>)}
              </ul>
            </>
          )}

          {!busy && !failed && open === "draft" && draft && (
            <>
              <p className="font-semibold text-[#c6e75a]">
                {draft.source === "ai" ? "AI draft. Check every fact before using it." : "Basic template (the AI draft was not usable)."}
              </p>
              <textarea
                aria-label="Notice draft"
                value={text}
                onChange={(e) => { setText(e.target.value); setCopied(false); }}
                rows={4}
                className="w-full rounded-lg border border-white/20 bg-white/10 p-2 text-xs text-white focus:border-[#c6e75a] focus:outline-none"
              />
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" className={BUTTON} onClick={() => void copy()}>{copied ? "Copied" : "Copy"}</button>
                <button type="button" className={BUTTON} onClick={() => write("sms")}>Shorter (SMS)</button>
                <span className="text-white/70">Nothing is sent from UrbanOS.</span>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
