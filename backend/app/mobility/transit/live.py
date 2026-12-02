"""Live public transport data from LTA DataMall, fetched on request.

Covers bus arrivals, station crowding (now and forecast), train service alerts
and lift maintenance. Nothing is stored. Short caches keep repeated page loads
from hammering LTA. A failed fetch is reported as unavailable (HTTP 503) and is
never replaced with older or made-up data.
"""

from __future__ import annotations

import logging
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter, HTTPException, Query

from backend.app.mobility.transit.data import TransitDataStore

log = logging.getLogger(__name__)

SG = timezone(timedelta(hours=8))
BASE_URL = "https://datamall2.mytransport.sg/ltaodataservice/"
TIMEOUT_SECONDS = 15.0

# Seconds each kind of response may be reused.
BUS_TTL = 20
ALERT_TTL = 60
CROWD_TTL = 60
FORECAST_TTL = 30 * 60
LIFT_TTL = 10 * 60
STOPS_TTL = 10 * 60

# LTA line codes accepted by the crowd endpoints. The East West Line tab also
# shows the Changi Airport branch, which LTA serves separately as CGL.
CROWD_LINES: Dict[str, Tuple[str, ...]] = {
    "NSL": ("NSL",),
    "EWL": ("EWL", "CGL"),
    "NEL": ("NEL",),
    "CCL": ("CCL",),
    "DTL": ("DTL",),
    "TEL": ("TEL",),
    "BPL": ("BPL",),
    "SLRT": ("SLRT",),
    "PLRT": ("PLRT",),
}
CROWD_LEVELS = {"l", "m", "h"}

_cache: Dict[str, Tuple[float, Any]] = {}
_cache_lock = threading.Lock()


class LiveDataUnavailable(Exception):
    """LTA could not provide the requested data."""


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _cached(key: str, ttl: int, load: Callable[[], Any]) -> Any:
    """Return a cached value younger than ``ttl``. Failures are not cached."""
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[0] > now:
            return hit[1]
    value = load()
    with _cache_lock:
        if len(_cache) > 500:
            for old in [k for k, (expiry, _) in _cache.items() if expiry <= now]:
                del _cache[old]
        _cache[key] = (now + ttl, value)
    return value


def _request(path: str, params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    if os.getenv("URBANOS_API_OFFLINE", "0") == "1":
        raise LiveDataUnavailable("Live data is switched off (offline mode).")
    key = os.getenv("LTA_API_KEY") or os.getenv("LTA_ACCOUNT_KEY")
    if not key:
        raise LiveDataUnavailable("No LTA DataMall key is configured.")
    try:
        response = httpx.get(
            BASE_URL + path,
            params=params,
            headers={"AccountKey": key, "accept": "application/json"},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("LTA %s failed: %s", path, type(exc).__name__)
        raise LiveDataUnavailable("LTA DataMall did not return this data.") from exc
    if not isinstance(payload, dict):
        raise LiveDataUnavailable("LTA DataMall returned an unexpected response.")
    return payload


def _rows(payload: Dict[str, Any], key: str = "value") -> List[Dict[str, Any]]:
    rows = payload.get(key)
    if not isinstance(rows, list):
        raise LiveDataUnavailable("LTA DataMall returned an unexpected response.")
    return [row for row in rows if isinstance(row, dict)]


def _now_iso() -> str:
    return datetime.now(SG).isoformat(timespec="seconds")


def _coordinate(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number else None


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    """Straight-line distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return round(2 * 6_371_000 * math.asin(math.sqrt(a)))


def _service_order(service_no: str) -> Tuple[int, str]:
    match = re.match(r"\d+", service_no)
    return (int(match.group()) if match else 10_000, service_no)


# ---------------------------------------------------------------- bus stops

def _stored_stops() -> List[Any]:
    return _cached("stops", STOPS_TTL, lambda: TransitDataStore().get_all_bus_stops(limit=20_000))


def _stop_dict(stop: Any) -> Dict[str, Any]:
    return {
        "code": stop.bus_stop_code,
        "name": stop.description,
        "road": stop.road_name,
        "latitude": stop.latitude,
        "longitude": stop.longitude,
    }


def search_stops(query: str, limit: int = 8) -> List[Dict[str, Any]]:
    """Match stored stops by code prefix, name or road."""
    text = query.strip().lower()
    if not text:
        return []
    matches = []
    for stop in _stored_stops():
        name = (stop.description or "").lower()
        if stop.bus_stop_code.startswith(text):
            rank = 0
        elif name.startswith(text):
            rank = 1
        elif text in name:
            rank = 2
        elif text in (stop.road_name or "").lower():
            rank = 3
        else:
            continue
        matches.append((rank, name, stop.bus_stop_code, stop))
    matches.sort(key=lambda m: m[:3])
    return [_stop_dict(m[3]) for m in matches[:limit]]


def stop_with_neighbours(code: str, limit: int = 4) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    stops = _stored_stops()
    here = next((s for s in stops if s.bus_stop_code == code), None)
    if here is None:
        return None, []
    nearby = []
    for stop in stops:
        if stop.bus_stop_code == code:
            continue
        metres = _distance_m(here.latitude, here.longitude, stop.latitude, stop.longitude)
        if metres <= 500:
            nearby.append({**_stop_dict(stop), "distance_m": metres})
    nearby.sort(key=lambda s: s["distance_m"])
    return _stop_dict(here), nearby[:limit]


# ---------------------------------------------------------------- bus arrivals

def parse_bus_arrivals(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    services = []
    for row in _rows(payload, "Services"):
        buses = []
        for slot in ("NextBus", "NextBus2", "NextBus3"):
            bus = row.get(slot) or {}
            if not bus.get("EstimatedArrival"):
                continue
            latitude = _coordinate(bus.get("Latitude"))
            longitude = _coordinate(bus.get("Longitude"))
            positioned = latitude is not None and longitude is not None
            buses.append({
                "eta": bus["EstimatedArrival"],
                "load": bus.get("Load") if bus.get("Load") in {"SEA", "SDA", "LSD"} else None,
                "type": bus.get("Type") if bus.get("Type") in {"SD", "DD", "BD"} else None,
                "wheelchair": bus.get("Feature") == "WAB",
                "tracked": str(bus.get("Monitored")) == "1",
                "latitude": latitude if positioned else None,
                "longitude": longitude if positioned else None,
            })
        services.append({
            "service_no": str(row.get("ServiceNo") or ""),
            "operator": row.get("Operator") or "",
            "buses": buses,
        })
    services.sort(key=lambda s: _service_order(s["service_no"]))
    return services


def bus_arrivals(code: str) -> Dict[str, Any]:
    def load() -> Dict[str, Any]:
        payload = _request("v3/BusArrival", {"BusStopCode": code})
        return {"fetched_at": _now_iso(), "services": parse_bus_arrivals(payload)}

    result = _cached(f"bus:{code}", BUS_TTL, load)
    try:
        stop, nearby = stop_with_neighbours(code)
    except Exception:  # stored reference data is optional for arrivals
        log.exception("Stored bus stop lookup failed")
        stop, nearby = None, []
    return {**result, "stop_code": code, "stop": stop, "nearby": nearby}


# ---------------------------------------------------------------- train alerts

def parse_train_alerts(payload: Dict[str, Any]) -> Dict[str, Any]:
    value = payload.get("value")
    if not isinstance(value, dict):
        raise LiveDataUnavailable("LTA DataMall returned an unexpected response.")
    # LTA: 1 = normal train service, 2 = disrupted. Anything else is unknown.
    status = {"1": "normal", "2": "disrupted"}.get(str(value.get("Status")), "unknown")
    segments = []
    for item in value.get("AffectedSegments") or []:
        if not isinstance(item, dict):
            continue
        segments.append({
            "line": str(item.get("Line") or ""),
            "direction": item.get("Direction") or None,
            "stations": [s.strip() for s in str(item.get("Stations") or "").split(",") if s.strip()],
            "free_public_bus": item.get("FreePublicBus") or None,
            "shuttle": item.get("MRTShuttleDirection") or None,
        })
    messages = [
        {"content": str(m.get("Content")), "created": m.get("CreatedDate") or None}
        for m in value.get("Message") or []
        if isinstance(m, dict) and m.get("Content")
    ]
    return {"status": status, "segments": segments, "messages": messages}


def train_alerts() -> Dict[str, Any]:
    return _cached("alerts", ALERT_TTL, lambda: {
        "fetched_at": _now_iso(), **parse_train_alerts(_request("TrainServiceAlerts"))})


# ---------------------------------------------------------------- crowding

def station_crowd(line: str) -> Dict[str, Any]:
    def load() -> Dict[str, Any]:
        stations: Dict[str, str] = {}
        starts, ends, warnings = [], [], []
        for index, code in enumerate(CROWD_LINES[line]):
            try:
                rows = _rows(_request("PCDRealTime", {"TrainLine": code}))
            except LiveDataUnavailable:
                if index == 0:
                    raise
                warnings.append(f"Crowding for the {code} branch is unavailable.")
                continue
            for row in rows:
                level = str(row.get("CrowdLevel") or "").lower()
                if row.get("Station") and level in CROWD_LEVELS:
                    stations[row["Station"]] = level
                    if row.get("StartTime") and row.get("EndTime"):
                        starts.append(row["StartTime"])
                        ends.append(row["EndTime"])
        return {
            "fetched_at": _now_iso(),
            "line": line,
            "period_start": max(starts) if starts else None,
            "period_end": max(ends) if ends else None,
            "stations": stations,
            "warnings": warnings,
        }

    return _cached(f"crowd:{line}", CROWD_TTL, load)


def parse_crowd_forecast(payload: Dict[str, Any]) -> Tuple[Optional[str], Dict[str, List[Dict[str, str]]]]:
    date: Optional[str] = None
    stations: Dict[str, List[Dict[str, str]]] = {}
    for day in _rows(payload):
        date = date or day.get("Date")
        for station in day.get("Stations") or []:
            slots = [
                {"start": i["Start"], "level": str(i.get("CrowdLevel") or "").lower()}
                for i in station.get("Interval") or []
                if i.get("Start") and str(i.get("CrowdLevel") or "").lower() in CROWD_LEVELS
            ]
            if station.get("Station") and slots:
                stations.setdefault(station["Station"], []).extend(slots)
    return date, stations


def crowd_forecast(line: str) -> Dict[str, Any]:
    def load() -> Dict[str, Any]:
        date: Optional[str] = None
        stations: Dict[str, List[Dict[str, str]]] = {}
        warnings: List[str] = []
        for index, code in enumerate(CROWD_LINES[line]):
            try:
                day, found = parse_crowd_forecast(_request("PCDForecast", {"TrainLine": code}))
            except LiveDataUnavailable:
                if index == 0:
                    raise
                warnings.append(f"The forecast for the {code} branch is unavailable.")
                continue
            date = date or day
            stations.update(found)
        return {"fetched_at": _now_iso(), "line": line, "date": date,
                "stations": stations, "warnings": warnings}

    # The date is part of the key so yesterday's forecast is not reused after midnight.
    return _cached(f"forecast:{line}:{datetime.now(SG).date()}", FORECAST_TTL, load)


# ---------------------------------------------------------------- lifts

def lift_maintenance() -> Dict[str, Any]:
    def load() -> Dict[str, Any]:
        lifts = [
            {
                "line": row.get("Line") or "",
                "station_code": row.get("StationCode") or "",
                "station_name": row.get("StationName") or "",
                "lift_id": row.get("LiftID") or None,
                "description": row.get("LiftDesc") or "",
            }
            for row in _rows(_request("v2/FacilitiesMaintenance"))
        ]
        return {"fetched_at": _now_iso(), "lifts": lifts}

    return _cached("lifts", LIFT_TTL, load)


# ---------------------------------------------------------------- routes
# Plain ``def`` handlers: FastAPI runs them in a thread, so a slow LTA call
# does not block other requests.

router = APIRouter(prefix="/api/mobility/transit/live", tags=["mobility", "transit"])


def _serve(load: Callable[[], Any]) -> Any:
    try:
        return load()
    except LiveDataUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _check_line(line: str) -> str:
    code = line.upper()
    if code not in CROWD_LINES:
        raise HTTPException(status_code=400, detail="Unknown train line.")
    return code


@router.get("/stops")
def get_live_stops(q: str = Query(..., min_length=2, max_length=60)) -> Dict[str, Any]:
    return {"stops": search_stops(q)}


MAX_STOPS_IN_VIEW = 800


@router.get("/stops-in-view")
def get_stops_in_view(
    west: float = Query(..., ge=103.0, le=105.0),
    south: float = Query(..., ge=1.0, le=1.8),
    east: float = Query(..., ge=103.0, le=105.0),
    north: float = Query(..., ge=1.0, le=1.8),
) -> Dict[str, Any]:
    """Stored bus stops inside a map box. This is reference data, not a live feed."""
    if east <= west or north <= south:
        raise HTTPException(status_code=400, detail="The map box is not valid.")
    try:
        found = TransitDataStore().get_bus_stops_in_box(
            south, north, west, east, limit=MAX_STOPS_IN_VIEW + 1)
    except Exception as exc:
        log.exception("Stored bus stop lookup failed")
        raise HTTPException(status_code=503, detail="The stored bus stop list could not be read.") from exc
    return {
        "truncated": len(found) > MAX_STOPS_IN_VIEW,
        "stops": [_stop_dict(stop) for stop in found[:MAX_STOPS_IN_VIEW]],
    }


@router.get("/bus-arrivals")
def get_bus_arrivals(stop: str = Query(..., pattern=r"^\d{5}$")) -> Dict[str, Any]:
    return _serve(lambda: bus_arrivals(stop))


@router.get("/train-alerts")
def get_live_train_alerts() -> Dict[str, Any]:
    return _serve(train_alerts)


@router.get("/crowd")
def get_station_crowd(line: str = Query(...)) -> Dict[str, Any]:
    code = _check_line(line)
    return _serve(lambda: station_crowd(code))


@router.get("/crowd-forecast")
def get_crowd_forecast(line: str = Query(...)) -> Dict[str, Any]:
    code = _check_line(line)
    return _serve(lambda: crowd_forecast(code))


@router.get("/lifts")
def get_lift_maintenance() -> Dict[str, Any]:
    return _serve(lift_maintenance)
