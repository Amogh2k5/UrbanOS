"use client";

import { useCallback, useEffect, useState } from "react";
import type { AlertSegment } from "./lines";

export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
export const LIVE = `${API_BASE}/api/mobility/transit/live`;

export interface Stop {
  code: string;
  name: string;
  road: string;
  latitude: number;
  longitude: number;
}

export interface Bus {
  eta: string;
  load: "SEA" | "SDA" | "LSD" | null;
  type: "SD" | "DD" | "BD" | null;
  wheelchair: boolean;
  tracked: boolean;
  latitude: number | null;
  longitude: number | null;
}

export interface BusArrivals {
  fetched_at: string;
  stop_code: string;
  stop: Stop | null;
  nearby: (Stop & { distance_m: number })[];
  services: { service_no: string; operator: string; buses: Bus[] }[];
}

export interface TrainAlerts {
  fetched_at: string;
  status: "normal" | "disrupted" | "unknown";
  segments: AlertSegment[];
  messages: { content: string; created: string | null }[];
}

export type Level = "l" | "m" | "h";

export interface Crowd {
  fetched_at: string;
  line: string;
  period_start: string | null;
  period_end: string | null;
  stations: Record<string, Level>;
  warnings: string[];
}

export interface Forecast {
  fetched_at: string;
  line: string;
  date: string | null;
  stations: Record<string, { start: string; level: Level }[]>;
  warnings: string[];
}

export interface Lifts {
  fetched_at: string;
  lifts: { line: string; station_code: string; station_name: string; lift_id: string | null; description: string }[];
}

export interface LiveResult<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

/**
 * Fetch a live endpoint and refresh it on a timer. A failed refresh clears the
 * data, so an old reading is never shown as if it were current.
 */
export function useLive<T>(url: string | null, refreshMs: number): LiveResult<T> {
  const [state, setState] = useState<{ url: string; data: T | null; error: string | null } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!url) return;
    let cancelled = false;
    const load = async () => {
      try {
        const response = await fetch(url, { cache: "no-store" });
        const body = await response.json().catch(() => null);
        if (!response.ok) {
          throw new Error(typeof body?.detail === "string" ? body.detail : "The request failed.");
        }
        if (!cancelled) setState({ url, data: body as T, error: null });
      } catch (error) {
        const message = error instanceof TypeError
          ? "UrbanOS could not be reached."
          : error instanceof Error ? error.message : "The request failed.";
        if (!cancelled) setState({ url, data: null, error: message });
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), refreshMs);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [url, refreshMs, attempt]);

  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  // A reply for a previous stop or line must not appear under the new one.
  const current = state && state.url === url ? state : null;
  return {
    data: current?.data ?? null,
    error: current?.error ?? null,
    loading: Boolean(url) && !current,
    reload,
  };
}

export const clockTime = (iso: string): string =>
  new Date(iso).toLocaleTimeString("en-SG", {
    hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Singapore",
  });

export const singaporeDate = (value: Date | string): string =>
  new Date(value).toLocaleDateString("en-CA", { timeZone: "Asia/Singapore" });
