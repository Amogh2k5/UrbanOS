"use client";

import { useState } from "react";
import Map, { Marker, NavigationControl } from "react-map-gl/maplibre";
import type { StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import "@/components/map/maplibreWorker";
import type { Spot } from "./helpers";

const STYLE: StyleSpecification = {
  version: 8,
  sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "&copy; OpenStreetMap contributors" } },
  layers: [{ id: "osm", source: "osm", type: "raster" }],
};

export default function VenueMap({ spot, onPick }: { spot: Spot | null; onPick: (spot: Spot) => void }) {
  const [tileError, setTileError] = useState(false);
  return (
    <div>
      <div className="overflow-hidden rounded-2xl">
        <Map
          initialViewState={spot ? { longitude: spot.lon, latitude: spot.lat, zoom: 13 } : { longitude: 103.82, latitude: 1.352, zoom: 9.7 }}
          style={{ width: "100%", height: 260 }}
          maxBounds={[103.5, 1.1, 104.2, 1.55]}
          dragRotate={false}
          mapStyle={STYLE}
          onError={() => setTileError(true)}
          onClick={(event) => onPick({ lat: Number(event.lngLat.lat.toFixed(6)), lon: Number(event.lngLat.lng.toFixed(6)) })}
        >
          <NavigationControl showCompass={false} position="top-right" />
          {spot && (
            <Marker longitude={spot.lon} latitude={spot.lat}>
              <div className="h-4 w-4 rounded-full border-2 border-white bg-red-500 shadow" />
            </Marker>
          )}
        </Map>
      </div>
      {tileError && <p className="mt-1 text-xs !text-amber-300"> {/* on solid card */}The base map could not be loaded.</p>}
    </div>
  );
}
