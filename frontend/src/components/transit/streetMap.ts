// Pure helpers for the Transit street map. Kept apart from the React component
// so they can be tested without a browser map.

import { LINES } from "./lines";
import type { Bus, BusArrivals } from "./live";

/** Bus stops are only requested and drawn from this zoom level. */
export const STOP_ZOOM = 14;
/** Station dots for every line appear from this zoom level. */
export const ALL_STATIONS_ZOOM = 12.5;
/** Station names appear beside the dots from this zoom level. */
export const LABEL_ZOOM = 13.5;

export type LngLat = [number, number];

export interface RawStation {
  geometry: { coordinates: LngLat };
  properties: { name: string; stops: { code: string; line: string }[] };
}

export interface StationProps {
  name: string;
  /** Comma-separated station codes, for example "EW2,DT32". */
  codes: string;
  /** Comma-wrapped line ids so a map filter can test for ",EWL,". */
  ids: string;
  color: string;
  interchange: boolean;
}

export interface PointFeature<P> {
  type: "Feature";
  geometry: { type: "Point"; coordinates: LngLat };
  properties: P;
}

export interface FeatureCollection<F> {
  type: "FeatureCollection";
  features: F[];
}

/** Flat properties: map layers only keep simple values on a feature. */
export function stationCollection(raw: RawStation[]): FeatureCollection<PointFeature<StationProps>> {
  return {
    type: "FeatureCollection",
    features: raw.map((station) => {
      const stops = station.properties.stops;
      return {
        type: "Feature" as const,
        geometry: { type: "Point" as const, coordinates: station.geometry.coordinates },
        properties: {
          name: station.properties.name,
          codes: stops.map((s) => s.code).join(","),
          ids: "," + stops.map((s) => s.line).join(",") + ",",
          color: LINES.find((l) => l.id === stops[0]?.line)?.color ?? "#5f6f62",
          interchange: stops.length > 1,
        },
      };
    }),
  };
}

export function lineOfCode(code: string): string | null {
  return LINES.find((line) => line.stations.some((s) => s.code === code))?.id ?? null;
}

/** Where each station code sits, so a station chosen elsewhere can be found on the map. */
export function stationPositions(raw: RawStation[]): Map<string, LngLat> {
  const positions = new Map<string, LngLat>();
  raw.forEach((station) =>
    station.properties.stops.forEach((s) => positions.set(s.code, station.geometry.coordinates)));
  return positions;
}

/**
 * A click on an interchange offers several codes. Keep the line being viewed
 * when it serves the station; otherwise take the first code.
 */
export function pickStationCode(codes: string, currentLine: string): string | null {
  const list = codes.split(",").map((c) => c.trim()).filter(Boolean);
  if (!list.length) return null;
  return list.find((code) => lineOfCode(code) === currentLine) ?? list[0];
}

export interface MappedBus {
  service: string;
  at: LngLat;
  bus: Bus;
}

/** The next bus of each service, only when LTA gave it a position. */
export function positionedBuses(arrivals: BusArrivals | null): MappedBus[] {
  if (!arrivals) return [];
  return arrivals.services.flatMap((service) => {
    const bus = service.buses[0];
    if (!bus || bus.latitude === null || bus.longitude === null) return [];
    return [{ service: service.service_no, at: [bus.longitude, bus.latitude] as LngLat, bus }];
  });
}

export const minutesAway = (eta: string, now: number): number =>
  Math.floor((new Date(eta).getTime() - now) / 60_000);

export function boundsOf(points: LngLat[]): [LngLat, LngLat] | null {
  if (!points.length) return null;
  const lngs = points.map((p) => p[0]);
  const lats = points.map((p) => p[1]);
  return [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]];
}

export interface Box { west: number; south: number; east: number; north: number }

export function stopsQuery(box: Box): string {
  const round = (n: number) => n.toFixed(5);
  return `west=${round(box.west)}&south=${round(box.south)}&east=${round(box.east)}&north=${round(box.north)}`;
}

export interface LineGeometry {
  features: { properties: { id: string }; geometry: { coordinates: LngLat[][] } }[];
}

export function lineBounds(lines: LineGeometry, lineId: string): [LngLat, LngLat] | null {
  return boundsOf(
    lines.features.filter((f) => f.properties.id === lineId).flatMap((f) => f.geometry.coordinates.flat()),
  );
}
