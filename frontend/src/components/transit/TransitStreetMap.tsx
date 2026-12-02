"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Map, {
  Layer, Marker, NavigationControl, Popup, Source,
  type MapLayerMouseEvent, type MapRef,
} from "react-map-gl/maplibre";
import type { ExpressionSpecification, StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import "@/components/map/maplibreWorker";
import { LIVE, useLive, type BusArrivals } from "./live";
import {
  ALL_STATIONS_ZOOM, LABEL_ZOOM, STOP_ZOOM,
  boundsOf, lineBounds, minutesAway, pickStationCode, positionedBuses, stationCollection,
  stationPositions, stopsQuery,
  type Box, type LineGeometry, type LngLat, type RawStation, type StationProps,
} from "./streetMap";

const MAP_STYLE: StyleSpecification = {
  version: 8,
  sources: {
    osm: {
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      attribution: "&copy; OpenStreetMap contributors",
    },
  },
  layers: [{ id: "osm-layer", source: "osm", type: "raster", minzoom: 0, maxzoom: 19 }],
};

const RAIL_ATTRIBUTION = "Rail data &copy; OpenStreetMap contributors (ODbL)";
const NONE_YET: ExpressionSpecification = ["==", ["get", "name"], ""];
const expr = (value: unknown) => value as ExpressionSpecification;

export type MapFocus =
  | { kind: "line"; id: string; n: number }
  | { kind: "station"; id: string; n: number }
  | { kind: "stop"; id: string; n: number };

interface Props {
  tab: "rail" | "bus";
  lineId: string;
  stationCode: string | null;
  stopCode: string;
  arrivals: BusArrivals | null;
  focus: MapFocus | null;
  onPickLine: (id: string) => void;
  onPickStation: (code: string) => void;
  onPickStop: (code: string) => void;
}

interface Stop { code: string; name: string; latitude: number; longitude: number }
interface StopsReply { truncated: boolean; stops: Stop[] }
interface Hover { at: LngLat; text: string }

export default function TransitStreetMap({
  tab, lineId, stationCode, stopCode, arrivals, focus, onPickLine, onPickStation, onPickStop,
}: Props) {
  const mapRef = useRef<MapRef>(null);
  const [showRail, setShowRail] = useState(true);
  const [showBuses, setShowBuses] = useState(true);
  const [showStops, setShowStops] = useState(true);
  const [tileError, setTileError] = useState(false);
  const [view, setView] = useState<{ zoom: number; box: Box | null }>({ zoom: 11, box: null });
  const [hover, setHover] = useState<Hover | null>(null);
  const [busPopup, setBusPopup] = useState<Hover | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const lastFocus = useRef(-1);
  const fittedStop = useRef("");

  const lines = useLive<LineGeometry & object>("/data/rail-lines.geojson", 24 * 60 * 60_000);
  const rawStations = useLive<{ features: RawStation[] }>("/data/rail-stations.geojson", 24 * 60 * 60_000);

  const stations = useMemo(
    () => (rawStations.data ? stationCollection(rawStations.data.features) : null), [rawStations.data]);
  const positions = useMemo(
    () => (rawStations.data ? stationPositions(rawStations.data.features) : new globalThis.Map<string, LngLat>()),
    [rawStations.data]);
  const mapped = useMemo(() => positionedBuses(arrivals), [arrivals]);
  const here = arrivals?.stop ?? null;

  // Bus stops in view, from the stored list. Only requested when zoomed in.
  const wantStops = showStops && view.zoom >= STOP_ZOOM && view.box !== null;
  const stopsUrl = wantStops && view.box ? `${LIVE}/stops-in-view?${stopsQuery(view.box)}` : null;
  const stops = useLive<StopsReply>(stopsUrl, 24 * 60 * 60_000);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 20_000);
    return () => window.clearInterval(timer);
  }, []);

  // Move the map when something is chosen elsewhere on the page (once per choice).
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focus || focus.n === lastFocus.current) return;
    if (focus.kind === "line" && lines.data) {
      lastFocus.current = focus.n;
      const box = lineBounds(lines.data, focus.id);
      if (box) map.fitBounds(box, { padding: 50, maxZoom: 14.5, duration: 600 });
    } else if (focus.kind === "station") {
      const at = positions.get(focus.id);
      if (at) {
        lastFocus.current = focus.n;
        map.easeTo({ center: at, zoom: Math.max(map.getZoom(), 14), duration: 600 });
      }
    } else if (focus.kind === "stop" && arrivals?.stop_code === focus.id && fittedStop.current !== `${focus.n}`) {
      fittedStop.current = `${focus.n}`;
      lastFocus.current = focus.n;
      const box = boundsOf([...(here ? [[here.longitude, here.latitude] as LngLat] : []), ...mapped.map((m) => m.at)]);
      if (box) map.fitBounds(box, { padding: 70, maxZoom: 16, duration: 600 });
    }
  }, [focus, lines.data, positions, arrivals, here, mapped]);

  const selectedStationName = useMemo(() => {
    if (!stationCode || !stations) return "";
    return stations.features.find((f) => f.properties.codes.split(",").includes(stationCode))?.properties.name ?? "";
  }, [stationCode, stations]);

  const stationFilter: ExpressionSpecification = tab === "rail"
    ? expr(["in", `,${lineId},`, ["get", "ids"]])
    : view.zoom >= ALL_STATIONS_ZOOM ? expr(["has", "name"]) : NONE_YET;

  const labelled = useMemo(() => {
    if (!stations || !showRail || view.zoom < LABEL_ZOOM || !view.box) return [];
    const { box } = view;
    return stations.features.filter((f) => {
      const [lng, lat] = f.geometry.coordinates;
      const onLine = tab !== "rail" || f.properties.ids.includes(`,${lineId},`);
      return onLine && lng >= box.west && lng <= box.east && lat >= box.south && lat <= box.north;
    }).slice(0, 40);
  }, [stations, showRail, view, tab, lineId]);

  const onClick = (event: MapLayerMouseEvent) => {
    const hit = (id: string) => event.features?.find((f) => f.layer.id === id);
    const station = hit("stations");
    if (station) {
      const props = station.properties as StationProps;
      const code = pickStationCode(props.codes, lineId);
      if (code) onPickStation(code);
      return;
    }
    const stop = hit("stops");
    if (stop) {
      onPickStop(String(stop.properties.code));
      return;
    }
    const track = hit("rail-hit");
    if (track) {
      const ids = (event.features ?? []).filter((f) => f.layer.id === "rail-hit").map((f) => String(f.properties.id));
      onPickLine(ids.includes(lineId) && tab === "rail" ? lineId : ids[0]);
    }
  };

  const onMouseMove = (event: MapLayerMouseEvent) => {
    const feature = event.features?.[0];
    if (!feature) return setHover(null);
    const text = feature.layer.id === "stops"
      ? `${feature.properties.name} (${feature.properties.code})`
      : String(feature.properties.name);
    setHover({ at: [event.lngLat.lng, event.lngLat.lat], text });
  };

  const placed = mapped.length;
  const listed = arrivals?.services.filter((s) => s.buses.length > 0).length ?? 0;
  const box = (target: { getBounds: () => { getWest(): number; getSouth(): number; getEast(): number; getNorth(): number } }): Box => {
    const b = target.getBounds();
    return { west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() };
  };

  const toggle = "flex items-center gap-2 text-sm font-semibold text-slate-900";
  return (
    <section aria-labelledby="street-map-title" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <h2 id="street-map-title" className="font-heading text-lg font-bold text-slate-900">Map</h2>
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          <label className={toggle}><input type="checkbox" className="h-4 w-4 accent-[#30394a]" checked={showRail} onChange={(e) => setShowRail(e.target.checked)} />MRT and LRT</label>
          <label className={toggle}><input type="checkbox" className="h-4 w-4 accent-[#30394a]" checked={showBuses} onChange={(e) => setShowBuses(e.target.checked)} />Buses at the selected stop</label>
          <label className={toggle}><input type="checkbox" className="h-4 w-4 accent-[#30394a]" checked={showStops} onChange={(e) => setShowStops(e.target.checked)} />Bus stops</label>
        </div>
      </div>

      <div
        data-testid="transit-street-map"
        className="relative h-[380px] overflow-hidden rounded-3xl bg-[#e7ebf0] sm:h-[480px]"
        style={{ touchAction: "pan-y" }}
      >
        <Map
          ref={mapRef}
          initialViewState={{ longitude: 103.8198, latitude: 1.3521, zoom: 11 }}
          style={{ width: "100%", height: "100%" }}
          mapStyle={MAP_STYLE}
          maxBounds={[103.5, 1.1, 104.2, 1.5]}
          minZoom={9.5}
          maxZoom={18}
          dragRotate={false}
          pitchWithRotate={false}
          touchPitch={false}
          cooperativeGestures
          interactiveLayerIds={["stations", "stops", "rail-hit"]}
          onClick={onClick}
          onMouseMove={onMouseMove}
          onMouseLeave={() => setHover(null)}
          onLoad={(e) => setView({ zoom: e.target.getZoom(), box: box(e.target) })}
          onMoveEnd={(e) => setView({ zoom: e.viewState.zoom, box: box(e.target) })}
          onError={(e) => {
            const message = String((e as { error?: Error })?.error?.message ?? "");
            if (/tile|source|404|403|network|fetch/i.test(message)) setTileError(true);
          }}
          cursor={hover ? "pointer" : undefined}
        >
          <NavigationControl showCompass={false} position="top-right" />

          {lines.data && showRail && (
            <Source id="rail" type="geojson" data={lines.data as never} attribution={RAIL_ATTRIBUTION}>
              <Layer id="rail-edge" type="line" layout={{ "line-cap": "round", "line-join": "round" }}
                paint={{
                  "line-color": "#ffffff",
                  "line-width": tab === "rail" ? expr(["case", ["==", ["get", "id"], lineId], 9, 5]) : 5,
                  "line-opacity": tab === "rail" ? expr(["case", ["==", ["get", "id"], lineId], 1, 0.3]) : 1,
                }} />
              <Layer id="rail" type="line" layout={{ "line-cap": "round", "line-join": "round" }}
                paint={{
                  "line-color": expr(["get", "color"]),
                  "line-width": tab === "rail" ? expr(["case", ["==", ["get", "id"], lineId], 5.5, 3]) : 3.5,
                  "line-opacity": tab === "rail" ? expr(["case", ["==", ["get", "id"], lineId], 1, 0.3]) : 1,
                }} />
              {/* A wide invisible line makes the thin tracks easy to click and tap. */}
              <Layer id="rail-hit" type="line" layout={{ "line-cap": "round" }}
                paint={{ "line-color": "#000000", "line-opacity": 0, "line-width": 16 }} />
            </Source>
          )}

          {wantStops && stops.data && (
            <Source
              id="stops"
              type="geojson"
              data={{
                type: "FeatureCollection",
                features: stops.data.stops.map((s) => ({
                  type: "Feature" as const,
                  geometry: { type: "Point" as const, coordinates: [s.longitude, s.latitude] },
                  properties: { code: s.code, name: s.name },
                })),
              }}
            >
              <Layer id="stops" type="circle" filter={expr(["!=", ["get", "code"], stopCode])}
                paint={{
                  "circle-radius": expr(["interpolate", ["linear"], ["zoom"], 14, 4.5, 17, 8]),
                  "circle-color": "#30394a",
                  "circle-stroke-width": 2,
                  "circle-stroke-color": "#ffffff",
                }} />
            </Source>
          )}

          {stations && showRail && (
            <Source id="stations" type="geojson" data={stations as never}>
              <Layer id="stations" type="circle" filter={stationFilter}
                paint={{
                  "circle-radius": expr(["case", ["get", "interchange"], 6.5, 5]),
                  "circle-color": "#ffffff",
                  "circle-stroke-width": 3,
                  "circle-stroke-color": expr(["case", ["get", "interchange"], "#191d27", ["get", "color"]]),
                }} />
              <Layer id="station-picked" type="circle"
                filter={tab === "rail" && selectedStationName ? expr(["==", ["get", "name"], selectedStationName]) : NONE_YET}
                paint={{ "circle-radius": 9, "circle-color": "#c6e75a", "circle-stroke-width": 3, "circle-stroke-color": "#191d27" }} />
            </Source>
          )}

          {labelled.map((f) => (
            <Marker key={f.properties.name} longitude={f.geometry.coordinates[0]} latitude={f.geometry.coordinates[1]} anchor="left" offset={[10, 0]}>
              <span className="pointer-events-none whitespace-nowrap rounded-md bg-white/90 px-1.5 text-xs font-bold text-[#191d27]">{f.properties.name}</span>
            </Marker>
          ))}

          {showBuses && here && (
            <Marker longitude={here.longitude} latitude={here.latitude}>
              <div aria-label={`Selected stop: ${here.name}`} className="h-[22px] w-[22px] rounded-full border-[3px] border-[#191d27] bg-[#c6e75a] shadow-[0_0_0_4px_rgba(198,231,90,0.45)]" />
            </Marker>
          )}
          {showBuses && mapped.map((m) => (
            <Marker key={m.service} longitude={m.at[0]} latitude={m.at[1]} onClick={(e) => {
              e.originalEvent.stopPropagation();
              const mins = minutesAway(m.bus.eta, now);
              setBusPopup({ at: m.at, text: `Service ${m.service}: ${mins < 1 ? "arriving" : `${mins} min`}` });
            }}>
              <span className="cursor-pointer rounded-full border-2 border-white bg-[#30394a] px-2 text-xs font-bold text-white shadow-md">{m.service}</span>
            </Marker>
          ))}

          {busPopup && (
            <Popup longitude={busPopup.at[0]} latitude={busPopup.at[1]} offset={14} closeButton onClose={() => setBusPopup(null)}>
              <span className="text-sm font-semibold text-slate-900">{busPopup.text}</span>
            </Popup>
          )}
          {hover && (
            <Popup longitude={hover.at[0]} latitude={hover.at[1]} offset={12} closeButton={false} closeOnClick={false} className="pointer-events-none">
              <span className="text-sm font-bold text-slate-900">{hover.text}</span>
            </Popup>
          )}
        </Map>

        {tileError && (
          <div role="status" className="absolute left-1/2 top-3 z-20 -translate-x-1/2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800 shadow-sm">
            Street map images are unavailable. Lines, stations and buses are still drawn.
          </div>
        )}
      </div>

      <ul className="space-y-1 text-xs text-slate-500">
        <li>
          {arrivals ? `${placed} of ${listed} next buses at this stop have a position on the map.` : "Bus positions load with the arrivals."}
          {" "}Select a line, station or bus stop on the map, or use the lists below.
        </li>
        {rawStations.error || lines.error ? <li role="alert" className="text-[#9f1239]">The rail map data could not be loaded.</li> : null}
        {wantStops && stops.error ? <li role="alert" className="text-[#9f1239]">Bus stops can’t be shown. {stops.error}</li> : null}
        {showStops && view.zoom < STOP_ZOOM ? <li>Zoom in to see bus stops.</li> : null}
        {wantStops && stops.data?.truncated ? <li>Showing the first {stops.data.stops.length} stops here. Zoom in for the rest.</li> : null}
        <li>Rail line and station positions: OpenStreetMap, 1 December 2026. Stations not yet open are left out. Hold Ctrl while scrolling to zoom.</li>
      </ul>
    </section>
  );
}

