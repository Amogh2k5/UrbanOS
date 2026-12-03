// Pure helpers for the Plan Check panel: input checks, error wording and grouping.

export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface PlanForm {
  area: string;
  /** YYYY-MM-DD, Singapore date. */
  date: string;
  /** HH:MM, Singapore time. */
  start: string;
  end: string;
}

export interface Spot { lat: number; lon: number }

export type CheckStatus = "watch" | "ok" | "context" | "unavailable";

export interface Check {
  id: string;
  title: string;
  status: CheckStatus;
  scope: "forecast" | "current";
  summary: string;
  details: string[];
  source: string | null;
  as_of: string | null;
}

export interface PlanReport {
  outcome: "checked" | "too_far" | "past";
  message?: string;
  generated_at: string;
  plan: { area: string; date: string; start: string; end: string; forecast_regions?: string[]; lat?: number | null; lon?: number | null };
  /** Forecast blocks with no rain; null when no rain was flagged. */
  other_times?: { start: string; end: string; text: string }[] | null;
  overall?: { level: "watch" | "no_flags" | "incomplete"; headline: string };
  checks: Check[];
  not_checked: { item: string; reason: string }[];
  notes?: string[];
  /** Present for a completed check; used to ask for its summary. */
  report_id?: string;
}

export interface ReadReply {
  ok: boolean;
  message?: string;
  fields?: { area: string | null; date: string | null; start: string | null; end: string | null; notes: string[]; lat?: number | null; lon?: number | null };
}

const SINGAPORE = "Asia/Singapore";

/** Today's date in Singapore as YYYY-MM-DD. */
export function singaporeToday(now: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: SINGAPORE, year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
}

/** The current clock time in Singapore as HH:MM. */
export function singaporeClock(now: Date): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: SINGAPORE, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(now);
}

export function addDays(isoDate: string, days: number): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** Why a plan cannot be sent yet, or null when it can. Mirrors the server's own rules. */
export function validatePlan(form: PlanForm, now: Date): string | null {
  if (!form.area) return "Choose an area.";
  if (!form.date) return "Choose a date.";
  if (!form.start || !form.end) return "Add a start and an end time.";
  if (form.end <= form.start) return "The end time must be after the start time. Overnight events are not supported yet.";
  const today = singaporeToday(now);
  if (form.date < today) return "That date has passed.";
  if (form.date === today && form.end <= singaporeClock(now)) return "That event has already finished. Choose a later time.";
  return null;
}

/** Plain words for a failed request. Never shows raw server text or a stack trace. */
export function describeFailure(status: number | null, body: unknown): string {
  if (status === null) return "UrbanOS could not be reached. Check that the backend is running, then try again.";
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (status === 422) {
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length) {
      const first = detail[0] as { msg?: unknown };
      if (typeof first?.msg === "string") return first.msg.replace(/^Value error,\s*/i, "");
    }
    return "That plan could not be checked. Check the area, date and times.";
  }
  return "The check could not run. Try again in a moment.";
}

export function groupChecks(checks: Check[]): Record<CheckStatus, Check[]> {
  const groups: Record<CheckStatus, Check[]> = { watch: [], ok: [], context: [], unavailable: [] };
  checks.forEach((check) => groups[check.status].push(check));
  return groups;
}

/** 13:05 -> "1:05 pm", 12:00 -> "12 pm". */
export function clock12(value: string): string {
  const [h, m] = value.split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return value;
  const suffix = h >= 12 ? "pm" : "am";
  const hour = h % 12 || 12;
  return m ? `${hour}:${String(m).padStart(2, "0")} ${suffix}` : `${hour} ${suffix}`;
}

export function describeWhen(plan: PlanReport["plan"]): string {
  // Built from parts so the wording does not depend on a browser's locale data.
  const parts = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: SINGAPORE })
    .formatToParts(new Date(`${plan.date}T12:00:00+08:00`));
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${plan.area}, ${get("weekday")} ${get("day")} ${get("month")}, ${clock12(plan.start)} to ${clock12(plan.end)}`;
}
