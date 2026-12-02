"use client";

import { useEffect, useState } from "react";
import { Accessibility, Search } from "lucide-react";
import { LIVE, clockTime, useLive, type Bus, type BusArrivals, type LiveResult, type Stop } from "./live";

const LOAD = {
  SEA: { text: "Seats free", filled: 1 },
  SDA: { text: "Standing room", filled: 2 },
  LSD: { text: "Nearly full", filled: 3 },
} as const;
const VEHICLE = { SD: "Single deck", DD: "Double deck", BD: "Bendy" } as const;

export interface NetworkCounts {
  bus_services_count: number;
  bus_routes_count: number;
  bus_stops_count: number;
  reference_notice?: string | null;
}

function StopSearch({ onPick }: { onPick: (code: string) => void }) {
  const [text, setText] = useState("");
  const query = text.trim();
  const results = useLive<{ stops: Stop[] }>(
    query.length >= 2 ? `${LIVE}/stops?q=${encodeURIComponent(query)}` : null, 10 * 60_000);
  const pick = (code: string) => { onPick(code); setText(""); };

  return (
    <div className="relative w-full max-w-md">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (/^\d{5}$/.test(query)) pick(query);
          else if (results.data?.stops[0]) pick(results.data.stops[0].code);
        }}
        className="flex items-center gap-2 rounded-full bg-white px-4 py-2.5"
      >
        <Search size={16} className="shrink-0 text-slate-500" aria-hidden="true" />
        <input
          value={text}
          onChange={(event) => setText(event.target.value)}
          aria-label="Find a bus stop"
          placeholder="Find a stop by name, road or 5-digit code"
          className="w-full bg-transparent text-sm text-slate-900 outline-none placeholder:text-slate-500"
        />
      </form>
      {query.length >= 2 && (
        <div className="absolute z-20 mt-1 w-full overflow-hidden rounded-2xl bg-[#191d27] py-1 text-sm text-white shadow-xl">
          {results.loading && <p className="px-4 py-2 text-white/70">Searching…</p>}
          {results.error && <p className="px-4 py-2 text-[#fda4af]">Stop search is unavailable. {results.error}</p>}
          {results.data?.stops.length === 0 && <p className="px-4 py-2 text-white/70">No stored stop matches. A 5-digit code still works: press Enter.</p>}
          {results.data?.stops.map((stop) => (
            <button key={stop.code} type="button" onClick={() => pick(stop.code)} className="flex w-full justify-between gap-3 px-4 py-2 text-left hover:bg-white/10">
              <span><span className="block font-semibold">{stop.name}</span><span className="block text-xs text-white/65">{stop.road}</span></span>
              <span className="text-[#c6e75a]">{stop.code}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Arrival({ bus, now, first }: { bus: Bus | undefined; now: number; first: boolean }) {
  if (!bus) return <div className="text-white/50"><span className="text-lg">–</span><span className="block text-[11px]">None listed</span></div>;
  const minutes = Math.floor((new Date(bus.eta).getTime() - now) / 60_000);
  const source = bus.tracked ? "Live position" : "Timetable estimate";
  const load = bus.load ? LOAD[bus.load] : null;
  return (
    <div className="min-w-0">
      <span className={`font-heading font-bold tabular-nums ${minutes < 1 ? "text-sm sm:text-xl" : first ? "text-2xl sm:text-3xl" : "text-xl sm:text-2xl"} ${first ? "text-[#c6e75a]" : "text-white"}`}>
        {minutes < 1 ? "Arriving" : minutes}
        {minutes >= 1 && <span className="ml-1 text-xs font-normal">min</span>}
      </span>
      <span className="ml-1.5 align-middle text-sm text-white/70" role="img" aria-label={source} title={source}>{bus.tracked ? "●" : "○"}</span>
      <span className="mt-0.5 flex items-center gap-1.5 text-[11px] leading-4 text-white/70">
        {load && (
          <span className="flex gap-[2px]" aria-hidden="true">
            {[1, 2, 3].map((n) => <span key={n} className={`h-2.5 w-1.5 rounded-sm ${n <= load.filled ? "bg-white" : "bg-white/25"}`} />)}
          </span>
        )}
        {load?.text ?? "Load not given"}
      </span>
      <span className="flex items-center gap-1 text-[11px] leading-4 text-white/70">
        {bus.type ? VEHICLE[bus.type] : "Type not given"}
        {bus.wheelchair && <Accessibility size={11} aria-label="Wheelchair accessible" />}
      </span>
    </div>
  );
}

function Board({ code, arrivals }: { code: string; arrivals: LiveResult<BusArrivals> }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 10_000);
    return () => window.clearInterval(timer);
  }, []);
  const data = arrivals.data;
  const listed = data?.services.filter((s) => s.buses.length > 0) ?? [];
  const message = "px-5 py-10 text-center text-sm text-white/75";

  return (
    <section aria-labelledby="board-title" className="overflow-hidden rounded-3xl bg-[#30394a] text-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b-[3px] border-[#c6e75a] bg-[#191d27] px-5 py-3">
        <h2 id="board-title" className="font-heading text-lg font-bold !text-white">
          {data?.stop?.name ?? "Bus stop"}
          <span className="ml-2 rounded-full border border-[#c6e75a] px-2 py-0.5 align-middle text-xs text-[#c6e75a]">{code}</span>
        </h2>
        <span className="text-xs text-white/70">{data ? `Checked at ${clockTime(data.fetched_at)}` : arrivals.loading ? "Loading" : "Last check failed"}</span>
      </div>
      {arrivals.loading && <p className={message}>Loading bus arrivals…</p>}
      {arrivals.error && (
        <div role="alert" className={message}>
          <p className="font-semibold text-white">Bus arrivals are unavailable.</p>
          <p className="mt-1">{arrivals.error} Old times are hidden so they are not mistaken for live ones.</p>
        </div>
      )}
      {data && listed.length === 0 && (
        <div className={message}>
          <p className="font-semibold text-white">No buses listed right now.</p>
          <p className="mt-1">LTA answered but listed no buses for this stop. It does not say why. Check the stop code or try again shortly.</p>
        </div>
      )}
      {listed.length > 0 && (
        <>
          <div className="grid grid-cols-[54px_repeat(3,minmax(0,1fr))] gap-2 px-3 pt-3 text-xs text-white/60 sm:grid-cols-[72px_repeat(3,minmax(0,1fr))] sm:px-5">
            <span>Service</span><span>Next</span><span>Then</span><span>After that</span>
          </div>
          <ul>
            {listed.map((service) => (
              <li key={service.service_no} className="grid grid-cols-[54px_repeat(3,minmax(0,1fr))] items-center gap-2 border-t border-white/10 px-3 py-2 first:border-t-0 sm:grid-cols-[72px_repeat(3,minmax(0,1fr))] sm:px-5">
                <span className="rounded-xl bg-[#191d27] py-1.5 text-center font-heading text-lg font-bold sm:text-xl">{service.service_no}</span>
                {[0, 1, 2].map((i) => <Arrival key={i} bus={service.buses[i]} now={now} first={i === 0} />)}
              </li>
            ))}
          </ul>
          <p className="border-t border-white/10 px-5 py-3 text-xs text-white/65">
            ● based on the bus’s location. ○ timetable estimate. <Accessibility size={11} className="inline" aria-hidden="true" /> wheelchair accessible.
          </p>
        </>
      )}
    </section>
  );
}

export default function BusView({ stopCode, onStopChange, counts, arrivals }: {
  stopCode: string; onStopChange: (code: string) => void; counts: NetworkCounts | null; arrivals: LiveResult<BusArrivals>;
}) {
  const data = arrivals.data;
  return (
    <div className="space-y-5">
      <StopSearch onPick={onStopChange} />
      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Board code={stopCode} arrivals={arrivals} />
        <div className="space-y-8">
          {data && data.nearby.length > 0 && (
            <section aria-labelledby="nearby-title">
              <h2 id="nearby-title" className="font-heading text-lg font-bold text-slate-900">Stops within 500 m</h2>
              <ul className="mt-2">
                {data.nearby.map((stop) => (
                  <li key={stop.code}>
                    <button type="button" onClick={() => onStopChange(stop.code)} className="flex w-full justify-between gap-3 rounded-xl px-2 py-2 text-left text-sm hover:bg-[#e7ebf0]">
                      <span className="font-semibold text-slate-900">{stop.name} <span className="font-normal text-slate-500">{stop.code}</span></span>
                      <span className="shrink-0 text-slate-500">{stop.distance_m} m</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
      {counts && (
        <p className="text-xs text-slate-500">
          Stored bus network: {counts.bus_services_count.toLocaleString()} service records, {counts.bus_routes_count.toLocaleString()} route records and {counts.bus_stops_count.toLocaleString()} stops. Stop names and locations come from this stored copy.
        </p>
      )}
      {counts?.reference_notice && <p role="status" className="rounded-2xl bg-amber-50 p-3 text-sm text-amber-800">{counts.reference_notice}</p>}
    </div>
  );
}
