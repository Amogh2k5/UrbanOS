"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import { fetchLandSiteEstimate, type LandSiteEstimateResponse } from "@/services/api";
import type { Spot } from "@/components/plancheck/helpers";

const VenueMap = dynamic(() => import("@/components/plancheck/VenueMap"), {
  ssr: false,
  loading: () => <div className="h-[260px] text-xs text-slate-600">Loading map…</div>,
});

const money = (v: number) => `$${v.toLocaleString("en-SG", { maximumFractionDigits: 0 })}`;
const signed = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(0)}%`;

export default function LandSiteEstimate() {
  const [spot, setSpot] = useState<Spot | null>(null);
  const [gfa, setGfa] = useState("");
  const [gpr, setGpr] = useState("");
  const [condo, setCondo] = useState(true);
  const [result, setResult] = useState<LandSiteEstimateResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const size = Number(gfa);
  const ratio = Number(gpr);
  const invalid = (gfa.trim() !== "" && !(size > 0)) || (gpr.trim() !== "" && !(ratio > 0));
  const ready = spot !== null && size > 0 && ratio > 0;

  // A result only ever describes the spot and size it was asked for.
  const reset = () => {
    setResult(null);
    setError(null);
  };

  async function estimate() {
    if (!spot || !(size > 0) || !(ratio > 0)) return;
    setBusy(true);
    reset();
    try {
      setResult(await fetchLandSiteEstimate(spot.lat, spot.lon, size, ratio, condo));
    } catch {
      setError("The estimate could not be loaded. The sale records may be unavailable; try again.");
    } finally {
      setBusy(false);
    }
  }

  const accuracy = result?.accuracy;

  return (
    <div className="glass-panel rounded-xl border border-slate-200 p-4">
      <h3 className="text-xs font-bold tracking-[0.18em] text-slate-600 mb-1">SITE PRICE ESTIMATE</h3>
      <p className="text-xs text-slate-600 mb-3">
        A rough guide for a residential (non-landed) site, from a ridge regression model trained on past
        government land sales. Click the map to place the site, then give its floor area and plot ratio.
      </p>

      <VenueMap spot={spot} onPick={(next) => { setSpot(next); reset(); }} />

      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="text-xs text-slate-600">
          Gross floor area (URA&apos;s GFA units)
          <input
            type="number"
            min="1"
            value={gfa}
            onChange={(e) => { setGfa(e.target.value); reset(); }}
            className="mt-1 block w-48 rounded border border-slate-200 bg-white px-2 py-1 text-sm text-slate-900"
          />
        </label>
        <label className="text-xs text-slate-600">
          Gross plot ratio
          <input
            type="number"
            min="0.1"
            step="0.1"
            value={gpr}
            onChange={(e) => { setGpr(e.target.value); reset(); }}
            className="mt-1 block w-28 rounded border border-slate-200 bg-white px-2 py-1 text-sm text-slate-900"
          />
        </label>
        <label className="flex items-center gap-1.5 pb-1.5 text-xs text-slate-600">
          <input type="checkbox" checked={condo} onChange={(e) => { setCondo(e.target.checked); reset(); }} />
          Condominium site
        </label>
        <button
          type="button"
          onClick={estimate}
          disabled={!ready || busy}
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-bold text-slate-800 disabled:opacity-50"
        >
          {busy ? "Estimating…" : "Estimate price"}
        </button>
        {!spot && <span className="text-xs text-slate-600">No site picked yet.</span>}
        {invalid && <span className="text-xs text-red-800">Enter numbers above zero.</span>}
      </div>

      {error && <p role="alert" className="mt-3 text-xs text-red-800">{error}</p>}

      {result && (
        <div className="mt-4" data-testid="site-estimate-result">
          <div className="text-2xl font-mono font-bold text-slate-900">
            {money(result.price_per_gfa)} <span className="text-xs text-slate-600">per GFA unit</span>
          </div>
          <div className="text-sm text-slate-700">About {money(result.total_price)} for the whole site</div>
          <p className="mt-1 text-xs text-slate-700">
            {accuracy
              ? `Rough guide only: tested on ${accuracy.sites_tested} past sales (${accuracy.first_year}–${accuracy.last_year}), half were off by more than ${accuracy.median_error_pct.toFixed(0)}% (average error ${accuracy.mean_error_pct.toFixed(0)}%).`
              : "Rough guide only: there is not enough history to say how accurate it is."}
          </p>
          <p className="mt-1 text-xs text-slate-600">
            Ridge regression fitted on {result.training_sites} past sales. {result.market_year} median:{" "}
            {money(result.market_median_per_gfa)}. The nearby sales below are one of its inputs.
          </p>
          {result.warnings.map((w) => (
            <p key={w} className="mt-1 text-xs text-yellow-800">{w}</p>
          ))}

          <div className="overflow-x-auto mt-3">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-[10px] tracking-[0.12em] text-slate-500">
                  <th className="py-1 pr-3">NEARBY SALE</th>
                  <th className="pr-3">AWARDED</th>
                  <th className="pr-3 text-right">DISTANCE</th>
                  <th className="pr-3 text-right">PER GFA UNIT</th>
                  <th className="text-right">VS THAT YEAR</th>
                </tr>
              </thead>
              <tbody>
                {result.comparables.map((c, i) => (
                  <tr key={`${c.location}-${i}`} className="border-b border-slate-200 text-slate-600">
                    <td className="py-1.5 pr-3">{c.location ?? "—"}</td>
                    <td className="pr-3 font-mono">{c.award_year}</td>
                    <td className="pr-3 text-right font-mono">{c.distance_km.toFixed(1)} km</td>
                    <td className="pr-3 text-right font-mono">{money(c.price_per_gfa)}</td>
                    <td className="text-right font-mono">{signed(c.vs_market_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
