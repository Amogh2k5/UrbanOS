// Calls to the gen AI helpers. All are read-only: nothing is sent or changed.
import type { AlertItem } from "@/services/api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface LiveAnswer { ok: boolean; answer: string; checked: string[] }
export interface WhyReply {
  source: "ai" | "unavailable";
  reasons: { text: string; based_on: string[] }[];
  checked: string[];
}
export interface DraftReply { source: "ai" | "template"; text: string }
export type DraftStyle = "notice" | "sms";

/** Alert kinds the helpers accept. */
export const EXPLAINABLE = ["traffic", "flood", "transit", "pm25", "weather"];

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}/api/assistant/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(60_000),
  });
  if (!response.ok) throw new Error(`Assistant request failed (${response.status})`);
  return response.json();
}

function alertBody(alert: AlertItem) {
  return {
    domain: alert.domain.toLowerCase(),
    title: alert.title.slice(0, 160),
    description: (alert.description ?? "").slice(0, 600),
    timestamp: (alert.timestamp ?? "").slice(0, 40),
    affected_zones: (alert.affected_zones ?? []).slice(0, 10),
  };
}

export const askLive = (message: string, history: { role: string; text: string }[]) =>
  post<LiveAnswer>("chat", {
    message,
    history: history.slice(-6).map((h) => ({ role: h.role, text: h.text.slice(0, 4000) })),
  });

export const explainAlert = (alert: AlertItem) => post<WhyReply>("why", { alert: alertBody(alert) });

export const draftNotice = (alert: AlertItem, style: DraftStyle) =>
  post<DraftReply>("draft", { alert: alertBody(alert), style });
