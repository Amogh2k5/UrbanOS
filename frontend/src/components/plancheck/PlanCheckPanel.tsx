"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { X } from "lucide-react";
import {
  API_BASE, addDays, describeFailure, describeWhen, groupChecks, singaporeToday, validatePlan,
  type PlanForm, type PlanReport, type ReadReply, type Spot,
} from "./helpers";

// Loaded only when asked for, and only in the browser.
const VenueMap = dynamic(() => import("./VenueMap"), { ssr: false, loading: () => <p className="text-xs text-white/60">Loading the map…</p> });

type View = "form" | "loading" | "results";

// Amber for things to watch. The panel is a dark slate card, so a light tone reads well.
const WATCH = "text-amber-300"; // on solid card
const WATCH_STRONG = "!text-amber-300"; // on solid card (kept whole so Tailwind can find it)

const field = "bg-transparent text-[#c6e75a] border-0 border-b-2 border-white/50 font-heading font-semibold text-[17px] px-0.5 [color-scheme:dark] focus:outline-none focus:border-primary";

export default function PlanCheckPanel({ open, onClose, now = () => new Date() }: {
  open: boolean;
  onClose: () => void;
  /** Only tests pass this. */
  now?: () => Date;
}) {
  const [areaReply, setAreaReply] = useState<{ areas: string[] | null; error: string | null } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [form, setForm] = useState<PlanForm>({ area: "", date: "", start: "", end: "" });
  const [view, setView] = useState<View>("form");
  const [problem, setProblem] = useState<string | null>(null);
  const [report, setReport] = useState<PlanReport | null>(null);
  const [text, setText] = useState("");
  const [reading, setReading] = useState(false);
  const [readNotes, setReadNotes] = useState<string[]>([]);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [mapOpen, setMapOpen] = useState(false);
  const [spotNote, setSpotNote] = useState<string | null>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const firstField = useRef<HTMLSelectElement>(null);
  const areas = areaReply?.areas ?? null;
  const areasError = areaReply?.error ?? null;

  // Load the areas the first time the panel opens (and again on "Try again").
  useEffect(() => {
    if (!open || areaReply !== null) return;
    let cancelled = false;
    (async () => {
      try {
        const response = await fetch(`${API_BASE}/api/plan-check/areas`, { cache: "no-store" });
        if (!response.ok) throw new Error("bad status");
        const body = (await response.json()) as { areas: string[] };
        if (!cancelled) setAreaReply({ areas: body.areas, error: null });
      } catch {
        if (!cancelled) setAreaReply({ areas: null, error: "The list of areas could not be loaded. Check that the backend is running." });
      }
    })();
    return () => { cancelled = true; };
  }, [open, areaReply, attempt]);

  useEffect(() => {
    if (open && view === "form") firstField.current?.focus();
  }, [open, view]);

  useEffect(() => {
    bodyRef.current?.scrollTo?.({ top: 0 });
  }, [view]);

  const today = singaporeToday(now());
  const date = form.date || today; // an empty date means "today"

  const update = (key: keyof PlanForm) => (event: { target: { value: string } }) =>
    setForm((was) => ({ ...was, [key]: event.target.value }));

  // The picked spot decides the area, so the two can never disagree.
  const pick = async (next: Spot) => {
    setSpotNote("Finding the area…");
    try {
      const response = await fetch(`${API_BASE}/api/plan-check/area-at?lat=${next.lat}&lon=${next.lon}`);
      if (!response.ok) throw new Error("bad status");
      const { area } = (await response.json()) as { area: string | null };
      if (!area) {
        setSpotNote("That spot is not inside a planning area. Pick another.");
        return;
      }
      setSpot(next);
      setForm((was) => ({ ...was, area }));
      setSpotNote(`Spot picked in ${area}.`);
    } catch {
      setSpotNote("The spot could not be checked. Try again.");
    }
  };

  const clearSpot = () => { setSpot(null); setSpotNote(null); };

  // A follow-up changes the last plan, then shows the form to confirm.
  const followUp = async (words: string): Promise<string | null> => {
    if (!report) return null;
    const { area, date: day, start, end, lat, lon } = report.plan;
    const previous = { area, date: day, start, end, ...(lat != null && lon != null ? { lat, lon } : {}) };
    try {
      const response = await fetch(`${API_BASE}/api/plan-check/read`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: words, previous }),
      });
      if (!response.ok) throw new Error("bad status");
      const body = (await response.json()) as ReadReply;
      const fields = body.fields;
      if (!body.ok || !fields) return body.message ?? "That could not be read.";
      setForm({ area: fields.area ?? "", date: fields.date ?? "", start: fields.start ?? "", end: fields.end ?? "" });
      setSpot(fields.lat != null && fields.lon != null ? { lat: fields.lat, lon: fields.lon } : null);
      setSpotNote(null);
      setText(words);
      setReadNotes(["Check the changed plan below, then press Check my plan.", ...fields.notes]);
      setProblem(null);
      setView("form");
      return null;
    } catch {
      return "That could not be read. Use Edit plan instead.";
    }
  };

  // The AI only fills the form. The user checks it and runs the check themselves.
  const read = async () => {
    setReading(true);
    setReadNotes([]);
    setProblem(null);
    try {
      const response = await fetch(`${API_BASE}/api/plan-check/read`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: text.trim() }),
      });
      if (!response.ok) throw new Error("bad status");
      const body = (await response.json()) as ReadReply;
      const fields = body.fields;
      if (!body.ok || !fields) {
        setReadNotes([body.message ?? "That could not be read. Fill in the form below instead."]);
        return;
      }
      // Replace every field, so nothing from an earlier plan is left behind.
      setForm({ area: fields.area ?? "", date: fields.date ?? "", start: fields.start ?? "", end: fields.end ?? "" });
      clearSpot();
      setReadNotes(["Check what was filled in below, then press Check my plan.", ...fields.notes]);
    } catch {
      setReadNotes(["That could not be read. Fill in the form below instead."]);
    } finally {
      setReading(false);
    }
  };

  const submit = async () => {
    const reason = validatePlan({ ...form, date }, now());
    setProblem(reason);
    if (reason) return;
    setView("loading");
    let status: number | null = null;
    try {
      const response = await fetch(`${API_BASE}/api/plan-check/check`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ area: form.area, date, start: form.start, end: form.end, ...(spot ?? {}) }),
      });
      status = response.status;
      const body = await response.json().catch(() => null);
      if (!response.ok) throw new Error(describeFailure(status, body));
      setReport(body as PlanReport);
      setView("results");
    } catch (error) {
      setProblem(status === null ? describeFailure(null, null) : error instanceof Error ? error.message : describeFailure(status, null));
      setView("form");
    }
  };

  return (
    <div
      role="dialog"
      aria-label="Plan Check"
      data-testid="plancheck-panel"
      hidden={!open}
      onKeyDown={(event) => { if (event.key === "Escape") onClose(); }}
      className="fixed bottom-24 right-6 z-[90] flex h-[640px] max-h-[calc(100vh-8rem)] w-[440px] max-w-[calc(100vw-3rem)] flex-col overflow-hidden rounded-[28px] bg-card text-white shadow-2xl"
    >
      <div className="flex items-start gap-3 px-5 pt-4">
        <div>
          <h2 className="text-[15px] font-bold leading-tight !text-[#c6e75a]">Plan Check</h2>
          <p className="text-xs text-white/70">What could affect your event?</p>
        </div>
        <button type="button" onClick={onClose} aria-label="Close Plan Check" className="ml-auto flex h-8 w-8 items-center justify-center rounded-full text-white/70 hover:bg-white/10 hover:text-[#c6e75a]">
          <X size={18} />
        </button>
      </div>

      <div ref={bodyRef} className="flex-1 overflow-y-auto px-5 pb-5 pt-3 custom-scrollbar">
        {view !== "results" && (
          <div>
            <h3 className="font-heading text-2xl font-semibold leading-tight !text-white">What are you planning?</h3>
            <p className="mb-4 mt-2 text-[13.5px] text-white/80">
              This version checks outdoor events that end within the next 24 hours.
            </p>

            <div className="mb-4">
              <textarea
                aria-label="Describe your event"
                value={text}
                maxLength={300}
                rows={2}
                onChange={(event) => setText(event.target.value)}
                placeholder="Describe it, e.g. fun run in Bedok tomorrow 4 to 6 pm"
                className="w-full resize-none rounded-2xl border border-white/30 bg-transparent px-3 py-2 text-[13.5px] text-white placeholder:text-white/50 focus:border-primary focus:outline-none"
              />
              <button
                type="button"
                onClick={() => void read()}
                disabled={reading || !areas || text.trim().length < 3}
                className="mt-1 rounded-full border border-white/40 px-4 py-1.5 text-[13px] font-semibold disabled:opacity-50"
              >
                {reading ? "Reading…" : "Fill the form with AI"}
              </button>
              {readNotes.length > 0 && (
                <ul role="status" className="mt-2 space-y-0.5 text-[12.5px] text-white/80">
                  {readNotes.map((note) => <li key={note}>{note}</li>)}
                </ul>
              )}
            </div>

            <form
              onSubmit={(event) => { event.preventDefault(); void submit(); }}
              className="font-heading text-xl font-medium leading-[2.4]"
              aria-describedby={problem ? "plancheck-problem" : undefined}
            >
              An outdoor event in{" "}
              <select ref={firstField} aria-label="Area" value={form.area} onChange={(event) => { clearSpot(); update("area")(event); }} disabled={!areas} className={`${field} max-w-[14rem]`}>
                <option value="" className="bg-card text-white">{areas ? "choose an area" : "loading areas…"}</option>
                {(areas ?? []).map((name) => <option key={name} value={name} className="bg-card text-white">{name}</option>)}
              </select>
              <br />
              on <input type="date" aria-label="Date" value={date} min={today} max={addDays(today, 1)} onChange={update("date")} className={field} />
              <br />
              from <input type="time" aria-label="Start time" value={form.start} onChange={update("start")} className={field} />
              {" "}to <input type="time" aria-label="End time" value={form.end} onChange={update("end")} className={field} />
              <div className="mt-2 font-sans text-[13px] font-normal leading-5">
                <button type="button" onClick={() => setMapOpen((was) => !was)} className="underline underline-offset-4">
                  {mapOpen ? "Hide the map" : "Pick the exact spot on a map (optional)"}
                </button>
                {mapOpen && <div className="mt-2"><VenueMap spot={spot} onPick={(next) => void pick(next)} /></div>}
                {spotNote && <p role="status" className="mt-1 text-white/80">{spotNote}</p>}
                {spot && <button type="button" onClick={clearSpot} className="mt-1 underline underline-offset-4">Remove the spot</button>}
              </div>
              <button
                type="submit"
                disabled={view === "loading" || !areas}
                className="mt-5 w-full rounded-full bg-primary py-3 text-base font-bold text-obsidian disabled:cursor-not-allowed disabled:opacity-50"
              >
                {view === "loading" ? "Checking…" : "Check my plan"}
              </button>
            </form>

            {problem && <p id="plancheck-problem" role="alert" className={`mt-3 text-[13px] ${WATCH}`}>{problem}</p>}
            {areasError && (
              <p role="alert" className={`mt-3 text-[13px] ${WATCH}`}>
                {areasError}{" "}
                <button type="button" onClick={() => { setAreaReply(null); setAttempt((n) => n + 1); }} className="underline">Try again</button>
              </p>
            )}
            <p className="mt-6 text-xs leading-5 text-white/65">
              Times are Singapore time. The area is matched to NEA&apos;s five forecast regions with an approximate table, not an official boundary.
            </p>
          </div>
        )}

        {view === "results" && report && <Results report={report} onFollowUp={followUp} onEdit={() => setView("form")} onNew={() => { setReport(null); setForm({ area: "", date: today, start: "", end: "" }); setText(""); setReadNotes([]); clearSpot(); setMapOpen(false); setProblem(null); setView("form"); }} />}
      </div>
    </div>
  );
}

function Summary({ reportId }: { reportId: string }) {
  const [summary, setSummary] = useState<{ source: "ai" | "unavailable"; text: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const response = await fetch(`${API_BASE}/api/plan-check/summary/${reportId}`, { cache: "no-store" });
        if (!response.ok) throw new Error("bad status");
        const body = (await response.json()) as { source: "ai" | "unavailable"; text: string };
        if (!cancelled) setSummary(body);
      } catch {
        if (!cancelled) setSummary({ source: "unavailable", text: "" });
      }
    })();
    return () => { cancelled = true; };
  }, [reportId]);

  if (summary?.source !== "ai") {
    return (
      <p data-testid="plancheck-summary" role="status" className="mt-3 text-xs text-white/60">
        {summary ? "AI summary unavailable. The results below are complete." : "Writing the summary…"}
      </p>
    );
  }
  return (
    <section data-testid="plancheck-summary" aria-live="polite" className="mt-3 rounded-2xl bg-white/10 px-3 py-2">
      <h4 className="font-heading text-xs font-semibold !text-[#c6e75a]">AI summary</h4>
      <p className="mt-1 text-[13.5px]">{summary.text}</p>
    </section>
  );
}

function FollowUp({ onAsk }: { onAsk: (words: string) => Promise<string | null> }) {
  const [words, setWords] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const ask = async () => {
    if (words.trim().length < 3) return;
    setBusy(true);
    setMessage(await onAsk(words.trim()));
    setBusy(false);
  };

  return (
    <form className="mt-6" onSubmit={(event) => { event.preventDefault(); void ask(); }}>
      <div className="flex gap-2">
        <input
          aria-label="Ask for a change"
          value={words}
          maxLength={300}
          onChange={(event) => setWords(event.target.value)}
          placeholder="What about 8 pm instead?"
          className="min-w-0 flex-1 rounded-full border border-white/30 bg-transparent px-3 py-1.5 text-[13.5px] text-white placeholder:text-white/50 focus:border-primary focus:outline-none"
        />
        <button type="submit" disabled={busy || words.trim().length < 3} className="rounded-full border border-white/40 px-4 text-[13px] font-semibold disabled:opacity-50">
          {busy ? "Reading…" : "Change"}
        </button>
      </div>
      {message && <p role="status" className={`mt-2 text-[12.5px] ${WATCH}`}>{message}</p>}
    </form>
  );
}

function Results({ report, onEdit, onNew, onFollowUp }: { report: PlanReport; onEdit: () => void; onNew: () => void; onFollowUp: (words: string) => Promise<string | null> }) {
  const actions = (
    <div className="mt-6 flex justify-center gap-6 text-[13px]">
      <button type="button" onClick={onEdit} className="underline underline-offset-4 hover:text-[#c6e75a]">Edit plan</button>
      <button type="button" onClick={onNew} className="underline underline-offset-4 hover:text-[#c6e75a]">New check</button>
    </div>
  );

  if (report.outcome !== "checked" || !report.overall) {
    return (
      <div>
        <p className="text-[13px] text-white/70">{describeWhen(report.plan)}</p>
        <h3 className="mt-1 font-heading text-2xl font-semibold !text-white">Too far ahead to check</h3>
        <p className="mt-2 text-[14.5px]">{report.message ?? "This plan could not be checked."}</p>
        {actions}
      </div>
    );
  }

  const groups = groupChecks(report.checks);
  const weather = report.checks.find((c) => c.id === "weather");
  const transit = report.checks.find((c) => c.id === "transit");
  const spotCheck = report.checks.find((c) => c.id === "spot");
  const own = ["weather", "transit", "spot"];
  const otherWatch = groups.watch.filter((c) => !own.includes(c.id));
  const context = [...groups.context, ...groups.ok].filter((c) => !own.includes(c.id));
  const headlineColor = report.overall.level === "watch" ? WATCH_STRONG : "!text-white";

  return (
    <div data-testid="plancheck-results">
      <p className="text-[13px] text-white/70">{describeWhen(report.plan)}</p>
      <h3 className={`mt-1 font-heading text-2xl font-semibold leading-tight ${headlineColor}`}>{report.overall.headline}</h3>

      {report.report_id && report.checks.some((c) => c.status === "watch") && <Summary key={report.report_id} reportId={report.report_id} />}

      {weather && (
        <div className="mt-3">
          <p className="text-[14.5px]">{weather.summary}</p>
          {weather.details.length > 0 && (
            <ul className="mt-2 list-disc space-y-0.5 pl-5 text-[12.5px] text-white/70">
              {weather.details.map((line) => <li key={line}>{line}</li>)}
            </ul>
          )}
          {weather.source && <p className="mt-2 text-xs text-white/60">{weather.as_of ? `Forecast issued ${new Date(weather.as_of).toLocaleString("en-SG", { timeZone: "Asia/Singapore", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}. ` : ""}It covers a whole region, not your exact venue.</p>}
        </div>
      )}

      {report.other_times && (
        <section className="mt-6">
          <h4 className="mb-1 font-heading text-sm font-semibold !text-[#c6e75a]">Other times</h4>
          {report.other_times.length === 0 ? (
            <p className="text-[13.5px]">No forecast block in the next 24 hours that fits your event is without rain.</p>
          ) : (
            <>
              <p className="text-[13.5px]">No rain is forecast in:</p>
              <ul className="mt-1 list-disc pl-5 text-[13px]">{report.other_times.map((t) => <li key={t.start}>{t.text}</li>)}</ul>
              <p className="mt-1 text-xs text-white/60">Only the part of a block within the next 24 hours can be checked.</p>
            </>
          )}
        </section>
      )}

      {spotCheck && (
        <section className="mt-6">
          <h4 className={`mb-1 font-heading text-sm font-semibold ${spotCheck.status === "watch" ? WATCH_STRONG : "!text-[#c6e75a]"}`}>{spotCheck.title}</h4>
          <p className="text-[13.5px]">{spotCheck.summary}</p>
          {spotCheck.details.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-[12.5px] text-white/70">{spotCheck.details.map((line) => <li key={line}>{line}</li>)}</ul>
          )}
        </section>
      )}

      {transit && (
        <section className="mt-6" aria-labelledby="plancheck-getting-there">
          <h4
            id="plancheck-getting-there"
            className={`mb-1 font-heading text-sm font-semibold ${transit.status === "watch" ? WATCH_STRONG : "!text-[#c6e75a]"}`}
          >
            {transit.title}
          </h4>
          <p className="text-[13.5px]">{transit.summary}</p>
          {transit.details.length > 0 && (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-[12.5px] text-white/75">
              {transit.details.map((line) => <li key={line}>{line}</li>)}
            </ul>
          )}
        </section>
      )}

      {otherWatch.map((check) => (
        <section key={check.id} className="mt-6">
          <h4 className={`mb-1 font-heading text-sm font-semibold ${WATCH_STRONG}`}>{check.title}</h4>
          <p className="text-[13.5px]">{check.summary}</p>
          {check.details.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-[12.5px] text-white/70">{check.details.map((line) => <li key={line}>{line}</li>)}</ul>
          )}
        </section>
      ))}

      {context.length > 0 && (
        <section className="mt-6">
          <h4 className="mb-2 font-heading text-sm font-semibold !text-[#c6e75a]">Right now</h4>
          <p className="mb-2 text-xs text-white/60">These readings do not show conditions during your event.</p>
          <ul className="space-y-3 text-[13.5px]">
            {context.map((check) => (
              <li key={check.id}>
                {check.summary}
                {check.details.length > 0 && (
                  <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[12.5px] text-white/70">
                    {check.details.map((line) => <li key={line}>{line}</li>)}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="mt-6">
        <h4 className="mb-1 font-heading text-sm font-semibold !text-[#c6e75a]">Not checked</h4>
        <p className="text-[13.5px]">{report.not_checked.map((n) => n.item).join(", ")}.</p>
        <details className="mt-2 text-[13px]">
          <summary className="cursor-pointer underline underline-offset-4">Why not?</summary>
          <ul className="mt-2 space-y-2">
            {report.not_checked.map((n) => (
              <li key={n.item}><span className="block font-semibold">{n.item}</span><span className="text-white/75">{n.reason}</span></li>
            ))}
          </ul>
        </details>
      </section>

      {report.notes && report.notes.length > 0 && (
        <ul className="mt-6 space-y-1 text-xs leading-5 text-white/60">{report.notes.map((note) => <li key={note}>{note}</li>)}</ul>
      )}
      <FollowUp onAsk={onFollowUp} />
      {actions}
    </div>
  );
}

