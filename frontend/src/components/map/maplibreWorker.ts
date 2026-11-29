// Import this before rendering any MapLibre map.
// The files are copied by scripts/copy-maplibre-worker.mjs.
import { setWorkerUrl } from "maplibre-gl";

if (typeof window !== "undefined") {
  setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");
}
