"use client";

import { useEffect, useState } from "react";
import { LINES, segmentMatches, type RailLine, type Station } from "./lines";
import { LIVE, clockTime, singaporeDate, useLive, type Crowd, type Forecast, type Level, type Lifts, type LiveResult, type TrainAlerts } from "./live";

const LEVEL_NAME: Record<Level, string> = { l: "Low", m: "Moderate", h: "High" };
const LEVEL_CHIP: Record<Level, string> = {
  l: "bg-[#ecfdf5] text-[#065f46]",
  m: "bg-[#fffbeb] text-[#92400e]",
  h: "bg-[#fff1f2] text-[#9f1239]",
};
const LEVEL_FILL: Record<Level, string> = { l: "#15803d", m: "#b45309", h: "#be123c" };
const LEVEL_HEIGHT: Record<Level, number> = { l: 34, m: 67, h: 100 };

export function affectedStations(alerts: TrainAlerts | null, line: RailLine): Set<string> {
  const codes = new Set<string>();
  alerts?.segments.filter((s) => segmentMatches(s, line)).forEach((s) => s.stations.forEach((c) => codes.add(c)));
  return codes;
}

function lineStatus(alerts: TrainAlerts | null, line: RailLine): { text: string; dot: string } {
  if (!alerts || alerts.status === "unknown") return { text: "Status unknown", dot: "#97a0b2" };
  if (alerts.status === "normal") return { text: "No disruption reported", dot: "#34d399" };
  if (alerts.segments.some((s) => segmentMatches(s, line))) return { text: "Disruption reported", dot: "#fb7185" };
  // LTA reports a disruption but did not say it is on this line.
  const matched = alerts.segments.some((s) => LINES.some((other) => segmentMatches(s, other)));
  return matched ? { text: "No disruption reported", dot: "#34d399" } : { text: "Check the alert", dot: "#fbbf24" };
}

function LinePicker({ alerts, selected, onSelect }: {
  alerts: TrainAlerts | null; selected: string; onSelect: (id: string) => void;
}) {
  return (
    <section aria-label="Train lines" className="rounded-3xl bg-[#30394a] p-3 sm:p-4">
      <div className="grid grid-cols-2 gap-1 lg:grid-cols-3">
        {LINES.map((line) => {
          const status = lineStatus(alerts, line);
          const active = line.id === selected;
          return (
            <button
              key={line.id}
              type="button"
              aria-pressed={active}
              onClick={() => onSelect(line.id)}
              className={`flex flex-col items-start gap-1.5 rounded-2xl px-3 py-2.5 text-left transition-colors sm:flex-row sm:items-center sm:gap-3 ${active ? "bg-white/15 ring-2 ring-[#c6e75a]" : "hover:bg-white/10"}`}
            >
              <span className="w-12 shrink-0 rounded-full py-1 text-center text-xs font-bold ring-1 ring-white/70" style={{ background: line.color, color: line.ink }}>
                {line.id}
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-semibold leading-5 text-white sm:truncate">{line.name}</span>
                <span className="flex items-center gap-1.5 text-xs text-white/75">
                  <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: status.dot }} />
                  {status.text}
                </span>
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}

function StationStrip({ line, crowd, alerts, selected, onSelect }: {
  line: RailLine; crowd: LiveResult<Crowd>; alerts: TrainAlerts | null; selected: string; onSelect: (code: string) => void;
}) {
  const affected = affectedStations(alerts, line);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const data = crowd.data;
  const old = Boolean(data?.period_end && now - new Date(data.period_end).getTime() > 20 * 60_000);
  const period = data?.period_start && data.period_end
    ? `LTA reading for ${clockTime(data.period_start)} to ${clockTime(data.period_end)}`
    : crowd.loading ? "Loading" : "Not available";

  const chip = (station: Station) => {
    if (station.notOpen) return { text: "Not open", tone: "bg-[#e7ebf0] text-[#5f687a]" };
    const level = data?.stations[station.code];
    if (level) return { text: LEVEL_NAME[level], tone: LEVEL_CHIP[level] };
    return { text: crowd.loading ? "Loading" : "No reading", tone: "bg-[#e7ebf0] text-[#5f687a]" };
  };

  return (
    <section aria-labelledby="crowd-title">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="crowd-title" className="font-heading text-lg font-bold text-slate-900">{line.name}: station crowding</h2>
        <span className="text-xs text-slate-500">{period}</span>
      </div>
      {crowd.error && <p role="alert" className="mt-2 text-sm text-[#9f1239]">Station crowding is unavailable. {crowd.error}</p>}
      {old && <p className="mt-2 text-sm text-[#92400e]">This reading is more than 20 minutes old.</p>}
      {data?.warnings.map((w) => <p key={w} className="mt-2 text-sm text-[#92400e]">{w}</p>)}
      <div className="mt-3 overflow-x-auto pb-3">
        <ol className="relative flex w-max">
          {line.stations.map((station, index) => {
            const { text, tone } = chip(station);
            const hit = affected.has(station.code);
            const active = station.code === selected;
            const branchStart = station.code === "CG1";
            return (
              <li key={station.code} className={`relative w-[104px] ${branchStart ? "ml-8" : ""}`}>
                <span
                  aria-hidden="true"
                  className={`absolute top-[17px] h-1.5 ${index === 0 || branchStart ? "left-1/2" : "left-0"} ${index === line.stations.length - 1 || station.code === "EW33" ? "right-1/2" : "right-0"}`}
                  style={{ background: line.color, opacity: station.notOpen ? 0.3 : 1 }}
                />
                <button
                  type="button"
                  aria-pressed={active}
                  disabled={station.notOpen}
                  onClick={() => onSelect(station.code)}
                  className={`relative flex w-full flex-col items-center gap-1.5 rounded-2xl px-1 pb-2 pt-1 ${active ? "bg-[#dfe4eb]" : "enabled:hover:bg-[#e7ebf0]"}`}
                >
                  <span
                    className={`rounded-full border-[3px] px-2 py-0.5 text-xs font-bold ${active ? "bg-[#191d27] text-[#c6e75a]" : "bg-[#f1f3f6] text-[#1f2633]"} ${hit ? "border-dashed" : ""}`}
                    style={{ borderColor: hit ? "#be123c" : active ? "#191d27" : station.notOpen ? "#c5ccd7" : line.color }}
                  >
                    {station.code}
                  </span>
                  <span className="min-h-8 text-center text-xs leading-4 text-slate-900">{station.name}</span>
                  <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${tone}`}>{text}</span>
                  {hit && <span className="text-[11px] font-bold text-[#9f1239]">Affected</span>}
                </button>
              </li>
            );
          })}
        </ol>
      </div>
      <p className="text-xs text-slate-500">
        {line.id === "EWL" && "The gap before CG1 marks the Changi Airport branch. "}
        {line.stations.some((s) => s.notOpen) && "Stations marked “Not open” are in LTA’s feed but were not open on 1 December 2026, so their levels are hidden. "}
        Next-train times and train positions are not shown: UrbanOS has no data for them.
      </p>
    </section>
  );
}

function ForecastChart({ station, forecast }: { station: Station | undefined; forecast: LiveResult<Forecast> }) {
  const [hover, setHover] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  // 6:00 am onwards, Singapore time. The hour is read from the +08:00 string.
  const slots = (station && forecast.data?.stations[station.code] || [])
    .filter((slot) => Number(slot.start.slice(11, 13)) >= 6);
  const isToday = forecast.data?.date ? singaporeDate(forecast.data.date) === singaporeDate(new Date(now)) : false;
  const current = isToday
    ? slots.findIndex((s) => { const t = new Date(s.start).getTime(); return now >= t && now < t + 30 * 60_000; })
    : -1;
  const shown = hover ?? (current >= 0 ? current : null);

  return (
    <section aria-labelledby="forecast-title">
      <h2 id="forecast-title" className="font-heading text-lg font-bold text-slate-900">
        {station ? `${station.name}: expected crowding` : "Expected crowding"}
      </h2>
      <p className="text-xs text-slate-500">
        {forecast.data?.date ? `LTA forecast for ${isToday ? "today" : singaporeDate(forecast.data.date)}. Select a station above to change it.` : "Select a station above to change it."}
      </p>
      {forecast.loading && <p className="mt-4 text-sm text-slate-500">Loading the forecast…</p>}
      {forecast.error && <p role="alert" className="mt-4 text-sm text-[#9f1239]">The crowd forecast is unavailable. {forecast.error}</p>}
      {forecast.data && slots.length === 0 && <p className="mt-4 text-sm text-slate-500">LTA sent no forecast for this station.</p>}
      {slots.length > 0 && (
        <>
          <p className="mt-3 min-h-5 text-sm font-semibold text-slate-900" aria-live="polite">
            {shown !== null && slots[shown] ? `${hover === null ? "Now, " : ""}${clockTime(slots[shown].start)}: ${LEVEL_NAME[slots[shown].level]}` : ""}
          </p>
          <div className="mt-2 flex h-28 items-end gap-[2px] border-b border-[#9aa4b5]" onMouseLeave={() => setHover(null)}>
            {slots.map((slot, index) => (
              <button
                key={slot.start}
                type="button"
                aria-label={`${clockTime(slot.start)}: ${LEVEL_NAME[slot.level]}`}
                onMouseEnter={() => setHover(index)}
                onFocus={() => setHover(index)}
                onBlur={() => setHover(null)}
                className="flex h-full flex-1 items-end"
              >
                <span
                  className={`block w-full rounded-t ${index === current ? "outline outline-2 outline-[#1f2633]" : ""} ${hover === index ? "brightness-75" : ""}`}
                  style={{ height: `${LEVEL_HEIGHT[slot.level]}%`, background: LEVEL_FILL[slot.level] }}
                />
              </button>
            ))}
          </div>
          <div className="mt-1 flex justify-between text-xs text-slate-500">
            <span>6 am</span><span>Noon</span><span>6 pm</span><span>Midnight</span>
          </div>
          <div className="mt-2 flex flex-wrap gap-4 text-xs text-slate-500">
            {(["l", "m", "h"] as Level[]).map((level) => (
              <span key={level} className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm" style={{ background: LEVEL_FILL[level] }} />{LEVEL_NAME[level]}
              </span>
            ))}
            <span>Taller means more crowded</span>
          </div>
          <details className="mt-3 text-sm text-slate-900">
            <summary className="cursor-pointer text-xs font-semibold">View as table</summary>
            <table className="mt-2 text-xs">
              <thead><tr><th className="pr-6 text-left">Time</th><th className="text-left">Expected crowding</th></tr></thead>
              <tbody>{slots.map((s) => <tr key={s.start}><td className="pr-6">{clockTime(s.start)}</td><td>{LEVEL_NAME[s.level]}</td></tr>)}</tbody>
            </table>
          </details>
        </>
      )}
    </section>
  );
}

function LiftNotices({ line, lifts }: { line: RailLine; lifts: LiveResult<Lifts> }) {
  const onLine = (code: string) => line.aliases.includes(code.toUpperCase());
  const rows = [...(lifts.data?.lifts ?? [])].sort((a, b) => Number(onLine(b.line)) - Number(onLine(a.line)));
  return (
    <section aria-labelledby="lift-title">
      <h2 id="lift-title" className="font-heading text-lg font-bold text-slate-900">Lift maintenance</h2>
      <p className="text-xs text-slate-500">All lines, with the selected line first.</p>
      {lifts.loading && <p className="mt-4 text-sm text-slate-500">Loading lift notices…</p>}
      {lifts.error && <p role="alert" className="mt-4 text-sm text-[#9f1239]">Lift information is unavailable. {lifts.error}</p>}
      {lifts.data && rows.length === 0 && <p className="mt-4 text-sm text-slate-500">LTA lists no lift maintenance right now.</p>}
      <ul className="mt-3 space-y-3">
        {rows.map((lift, index) => (
          <li key={`${lift.station_code}-${lift.lift_id ?? index}`} className="text-sm text-slate-900">
            <span className="font-semibold">{lift.station_name} ({lift.station_code})</span>
            <span className="block text-slate-500">{lift.description}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function RailView({ alerts, lineId, onLineChange, stationCode, onStationChange, refreshKey }: {
  alerts: TrainAlerts | null; lineId: string; onLineChange: (id: string) => void;
  stationCode: string; onStationChange: (code: string) => void; refreshKey: number;
}) {
  const line = LINES.find((l) => l.id === lineId) ?? LINES[0];
  const code = stationCode;
  const crowd = useLive<Crowd>(`${LIVE}/crowd?line=${line.id}&r=${refreshKey}`, 60_000);
  const forecast = useLive<Forecast>(`${LIVE}/crowd-forecast?line=${line.id}&r=${refreshKey}`, 30 * 60_000);
  const lifts = useLive<Lifts>(`${LIVE}/lifts?r=${refreshKey}`, 10 * 60_000);

  return (
    <div className="space-y-8">
      <LinePicker alerts={alerts} selected={line.id} onSelect={onLineChange} />
      <StationStrip
        line={line}
        crowd={crowd}
        alerts={alerts}
        selected={code}
        onSelect={onStationChange}
      />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <ForecastChart station={line.stations.find((s) => s.code === code)} forecast={forecast} />
        <LiftNotices line={line} lifts={lifts} />
      </div>
    </div>
  );
}
