"use client";

import { useState } from "react";
import { AlertTriangle, Bus, CheckCircle2, HelpCircle, RefreshCw, Train } from "lucide-react";
import BusView, { type NetworkCounts } from "./BusView";
import RailView from "./RailView";
import TransitStreetMap, { type MapFocus } from "./TransitStreetMap";
import { LINES, segmentMatches } from "./lines";
import { API_BASE, LIVE, clockTime, useLive, type BusArrivals, type LiveResult, type TrainAlerts } from "./live";
import { lineOfCode } from "./streetMap";

type Tab = "rail" | "bus";

function TrainBanner({ alerts, onShowLine }: { alerts: LiveResult<TrainAlerts>; onShowLine: (id: string) => void }) {
  const data = alerts.data;
  const affected = data ? LINES.filter((line) => data.segments.some((s) => segmentMatches(s, line))) : [];
  const kind = data?.status ?? "unknown";
  const tone = kind === "normal" ? "bg-[#30394a]" : kind === "disrupted" ? "bg-[#7f1d33]" : "bg-[#5f687a]";
  const Icon = kind === "normal" ? CheckCircle2 : kind === "disrupted" ? AlertTriangle : HelpCircle;

  return (
    <div role="status" className={`rounded-3xl px-5 py-4 text-white ${tone}`}>
      <div className="flex items-start gap-3">
        <Icon size={20} className={`mt-0.5 shrink-0 ${kind === "normal" ? "text-[#c6e75a]" : "text-white"}`} aria-hidden="true" />
        <div className="min-w-0 text-sm">
          <p className="font-bold">
            {alerts.loading ? "Checking train service…"
              : kind === "normal" ? "No train disruption reported by LTA."
              : kind === "disrupted" ? `LTA reports a train disruption${affected.length ? `: ${affected.map((l) => l.name).join(", ")}` : ""}.`
              : "Train status is unknown. This does not mean service is normal."}
          </p>
          <p className="text-white/70">
            {data ? `Checked at ${clockTime(data.fetched_at)}. This can change.` : alerts.error ?? ""}
          </p>
          {data?.segments.map((s, i) => (
            <p key={i} className="mt-1">
              {[s.line, s.direction && `towards ${s.direction}`, s.stations.length ? `stations ${s.stations.join(", ")}` : null].filter(Boolean).join(", ")}
              {s.free_public_bus && `. Free public bus: ${s.free_public_bus}`}
              {s.shuttle && `. Shuttle: ${s.shuttle}`}
            </p>
          ))}
          {affected.map((line) => (
            <button key={line.id} type="button" onClick={() => onShowLine(line.id)} className="mr-4 mt-2 font-bold underline">
              Show {line.name}
            </button>
          ))}
          {data && data.messages.length > 0 && (
            <details className="mt-2" open={kind === "disrupted"}>
              <summary className="cursor-pointer font-semibold">
                {data.messages.length} notice{data.messages.length === 1 ? "" : "s"} from LTA
              </summary>
              <ul className="mt-1 space-y-1 text-white/85">
                {data.messages.map((m, i) => <li key={i}>{m.content}</li>)}
              </ul>
            </details>
          )}
        </div>
      </div>
    </div>
  );
}

export default function TransitDashboard() {
  const [tab, setTab] = useState<Tab>("rail");
  const [lineId, setLineId] = useState("EWL");
  const [stationByLine, setStationByLine] = useState<Record<string, string>>({ EWL: "EW2" });
  const [stopCode, setStopCode] = useState("75009");
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const alerts = useLive<TrainAlerts>(`${LIVE}/train-alerts?r=${refreshKey}`, 60_000);
  const status = useLive<NetworkCounts>(`${API_BASE}/api/mobility/transit/status?limit_alerts=1&r=${refreshKey}`, 60_000);
  const arrivals = useLive<BusArrivals>(`${LIVE}/bus-arrivals?stop=${stopCode}&r=${refreshKey}`, 30_000);

  const line = LINES.find((l) => l.id === lineId) ?? LINES[0];
  const stationCode = stationByLine[line.id] ?? line.stations[0].code;
  const next = (kind: MapFocus["kind"], id: string) =>
    setFocus((was) => ({ kind, id, n: (was?.n ?? 0) + 1 }) as MapFocus);

  const chooseLine = (id: string) => { setLineId(id); setTab("rail"); next("line", id); };
  const chooseStation = (code: string) => {
    const id = lineOfCode(code);
    if (!id) return;
    setLineId(id);
    setStationByLine((all) => ({ ...all, [id]: code }));
    setTab("rail");
    next("station", code);
  };
  const chooseStop = (code: string) => { setStopCode(code); setTab("bus"); next("stop", code); };

  return (
    <div className="space-y-6">
      <TrainBanner alerts={alerts} onShowLine={chooseLine} />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" aria-label="Transport type" className="flex gap-1 rounded-full bg-[#e7ebf0] p-1">
          {([["rail", "MRT and LRT", Train], ["bus", "Bus", Bus]] as const).map(([id, label, TabIcon]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              onClick={() => setTab(id)}
              className={`flex items-center gap-2 rounded-full px-5 py-2 text-sm font-bold ${tab === id ? "bg-[#30394a] text-[#c6e75a]" : "text-[#5f687a] hover:text-[#1f2633]"}`}
            >
              <TabIcon size={15} aria-hidden="true" />{label}
            </button>
          ))}
        </div>
        <button type="button" onClick={() => setRefreshKey((n) => n + 1)} className="flex items-center gap-2 rounded-full bg-primary px-5 py-2 text-sm font-bold text-obsidian hover:bg-primary-dim">
          <RefreshCw size={14} aria-hidden="true" />Refresh
        </button>
      </div>

      <TransitStreetMap
        tab={tab}
        lineId={lineId}
        stationCode={stationCode}
        stopCode={stopCode}
        arrivals={arrivals.data}
        focus={focus}
        onPickLine={chooseLine}
        onPickStation={chooseStation}
        onPickStop={chooseStop}
      />

      {tab === "rail"
        ? (
          <RailView
            alerts={alerts.data}
            lineId={lineId}
            onLineChange={chooseLine}
            stationCode={stationCode}
            onStationChange={chooseStation}
            refreshKey={refreshKey}
          />
        )
        : <BusView stopCode={stopCode} onStopChange={chooseStop} counts={status.data} arrivals={arrivals} />}
    </div>
  );
}
