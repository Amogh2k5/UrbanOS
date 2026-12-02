import { describe, expect, it } from "vitest";
import { LINES } from "./lines";
import type { BusArrivals } from "./live";
import {
  boundsOf, lineBounds, lineOfCode, minutesAway, pickStationCode, positionedBuses,
  stationCollection, stationPositions, stopsQuery, type RawStation,
} from "./streetMap";

const raw: RawStation[] = [
  { geometry: { coordinates: [103.945, 1.353] }, properties: { name: "Tampines", stops: [{ code: "EW2", line: "EWL" }, { code: "DT32", line: "DTL" }] } },
  { geometry: { coordinates: [103.95, 1.343] }, properties: { name: "Simei", stops: [{ code: "EW3", line: "EWL" }] } },
];

const bus = (latitude: number | null, longitude: number | null, eta = "2026-12-01T14:09:00+08:00") => ({
  eta, load: "SEA" as const, type: "DD" as const, wheelchair: true, tracked: latitude !== null, latitude, longitude,
});

describe("station dots", () => {
  it("flattens each station so a map layer can filter on it", () => {
    const [tampines, simei] = stationCollection(raw).features;
    expect(tampines.properties).toMatchObject({ name: "Tampines", codes: "EW2,DT32", ids: ",EWL,DTL,", interchange: true });
    expect(simei.properties).toMatchObject({ codes: "EW3", ids: ",EWL,", interchange: false });
    expect(simei.properties.color).toBe(LINES.find((l) => l.id === "EWL")?.color);
    expect(tampines.geometry.coordinates).toEqual([103.945, 1.353]);
  });

  it("finds each code's position, including the second code of an interchange", () => {
    const positions = stationPositions(raw);
    expect(positions.get("DT32")).toEqual([103.945, 1.353]);
    expect(positions.get("EW3")).toEqual([103.95, 1.343]);
    expect(positions.get("XX1")).toBeUndefined();
  });

  it("matches a code to its line, and never invents one", () => {
    expect(lineOfCode("EW2")).toBe("EWL");
    expect(lineOfCode("DT32")).toBe("DTL");
    expect(lineOfCode("CG2")).toBe("EWL");
    expect(lineOfCode("NOPE")).toBeNull();
  });

  it("keeps the line being viewed when an interchange is clicked", () => {
    expect(pickStationCode("EW2,DT32", "DTL")).toBe("DT32");
    expect(pickStationCode("EW2,DT32", "EWL")).toBe("EW2");
    expect(pickStationCode("EW2,DT32", "NSL")).toBe("EW2");
    expect(pickStationCode("", "EWL")).toBeNull();
  });
});

describe("buses on the map", () => {
  const arrivals = {
    fetched_at: "x", stop_code: "75009", stop: null, nearby: [],
    services: [
      { service_no: "10", operator: "SBST", buses: [bus(1.35, 103.94), bus(null, null)] },
      { service_no: "20", operator: "SBST", buses: [bus(null, null)] },
      { service_no: "30", operator: "SBST", buses: [] },
    ],
  } as BusArrivals;

  it("places only the next bus of a service that has a position", () => {
    const placed = positionedBuses(arrivals);
    expect(placed).toHaveLength(1);
    expect(placed[0]).toMatchObject({ service: "10", at: [103.94, 1.35] });
  });

  it("has nothing to place before arrivals load", () => {
    expect(positionedBuses(null)).toEqual([]);
  });

  it("counts whole minutes and never goes below the arriving mark", () => {
    const now = new Date("2026-12-01T14:00:00+08:00").getTime();
    expect(minutesAway("2026-12-01T14:09:30+08:00", now)).toBe(9);
    expect(minutesAway("2026-12-01T14:00:20+08:00", now)).toBe(0);
    expect(minutesAway("2026-12-01T13:59:00+08:00", now)).toBeLessThan(0);
  });
});

describe("map boxes", () => {
  it("builds the smallest box around points", () => {
    expect(boundsOf([[103.9, 1.3], [104.0, 1.4], [103.95, 1.35]])).toEqual([[103.9, 1.3], [104.0, 1.4]]);
    expect(boundsOf([])).toBeNull();
  });

  it("fits one line from its own tracks only", () => {
    const lines = {
      features: [
        { properties: { id: "EWL" }, geometry: { coordinates: [[[103.6, 1.3], [103.9, 1.33]]] as [number, number][][] } },
        { properties: { id: "NSL" }, geometry: { coordinates: [[[103.8, 1.2], [103.85, 1.45]]] as [number, number][][] } },
      ],
    };
    expect(lineBounds(lines, "EWL")).toEqual([[103.6, 1.3], [103.9, 1.33]]);
    expect(lineBounds(lines, "PLRT")).toBeNull();
  });

  it("writes the stop request in the order the backend expects", () => {
    expect(stopsQuery({ west: 103.93, south: 1.34, east: 103.96, north: 1.36 }))
      .toBe("west=103.93000&south=1.34000&east=103.96000&north=1.36000");
  });
});
