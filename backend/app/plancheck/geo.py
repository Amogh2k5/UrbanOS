"""Where things are, relative to a planning area. Local data only; no network.

Two small files ship with Plan Check (see ``data/``): simplified outlines of the 55
planning areas, and the positions of open MRT and LRT stations. Outlines are
accurate to roughly a street's width, which is enough to say a station or a bus stop
is in or beside an area, but not to say which side of a boundary a venue is on.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DATA = Path(__file__).parent / "data"

#: A station this close to an area's edge counts as "just outside" and is still listed.
NEAR_EDGE_METRES = 500

LonLat = Tuple[float, float]


@lru_cache(maxsize=1)
def _outlines() -> Dict[str, Dict[str, Any]]:
    raw = json.loads((DATA / "area_outlines.json").read_text(encoding="utf-8"))["areas"]
    result: Dict[str, Dict[str, Any]] = {}
    for name, rings in raw.items():
        points = [p for ring in rings for p in ring]
        lons, lats = [p[0] for p in points], [p[1] for p in points]
        result[name] = {"rings": rings, "box": (min(lons), min(lats), max(lons), max(lats))}
    return result


@lru_cache(maxsize=1)
def stations() -> List[Dict[str, Any]]:
    return json.loads((DATA / "rail_stations.json").read_text(encoding="utf-8"))["stations"]


def known_areas() -> List[str]:
    return sorted(_outlines())


def _in_ring(lon: float, lat: float, ring: List[List[float]]) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def box_of(area: str) -> Tuple[float, float, float, float]:
    """west, south, east, north"""
    return _outlines()[area]["box"]


def contains(area: str, lon: float, lat: float) -> bool:
    outline = _outlines()[area]
    west, south, east, north = outline["box"]
    if not (west <= lon <= east and south <= lat <= north):
        return False
    return any(_in_ring(lon, lat, ring) for ring in outline["rings"])


def distance_to_edge_m(area: str, lon: float, lat: float) -> float:
    """Straight-line distance in metres to the nearest edge of the area."""
    k = 111_320 * math.cos(math.radians(lat))
    best = math.inf
    for ring in _outlines()[area]["rings"]:
        points = [((x - lon) * k, (y - lat) * 111_320) for x, y in ring]
        for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
            dx, dy = x2 - x1, y2 - y1
            t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(x1 * dx + y1 * dy) / (dx * dx + dy * dy)))
            best = min(best, math.hypot(x1 + t * dx, y1 + t * dy))
    return best


def stations_for(area: str) -> List[Dict[str, Any]]:
    """Open stations inside the area first, then any just outside its edge."""
    found = []
    for station in stations():
        lon, lat = station["at"]
        if contains(area, lon, lat):
            found.append({**station, "inside": True, "edge_m": 0})
        else:
            edge = distance_to_edge_m(area, lon, lat)
            if edge <= NEAR_EDGE_METRES:
                found.append({**station, "inside": False, "edge_m": round(edge)})
    found.sort(key=lambda s: (not s["inside"], s["edge_m"], s["name"]))
    return found


def point_in_area(area: str, latitude: Optional[float], longitude: Optional[float]) -> bool:
    if latitude is None or longitude is None:
        return False
    return contains(area, longitude, latitude)


def area_at(lon: float, lat: float) -> Optional[str]:
    """The planning area containing a point, or None when it is in none."""
    return next((name for name in known_areas() if contains(name, lon, lat)), None)


def metres_between(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Straight-line distance. Accurate enough across Singapore."""
    k = 111_320 * math.cos(math.radians(lat1))
    return math.hypot((lon2 - lon1) * k, (lat2 - lat1) * 111_320)
