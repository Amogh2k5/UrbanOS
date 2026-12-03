"""Where Plan Check gets its data. Each source reports success or a plain failure.

A failed source is reported as unavailable. It is never replaced with a fixture,
an old reading or a guess.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Callable, Dict

log = logging.getLogger(__name__)

Source = Dict[str, Any]  # {"ok": True, "data": ...} or {"ok": False, "error": "..."}


def _offline() -> bool:
    return os.getenv("URBANOS_API_OFFLINE", "0") == "1"


def _safe(label: str, call: Callable[[], Any]) -> Source:
    try:
        return {"ok": True, "data": call()}
    except _Unavailable as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # any upstream failure becomes "unavailable"
        log.warning("Plan Check source %s failed: %s", label, type(exc).__name__)
        return {"ok": False, "error": f"{label} could not be fetched."}


class _Unavailable(Exception):
    """A source answered, but not with something usable."""


def preload() -> None:
    """Import what the sources use, once, before they run side by side.

    Two threads importing the same module for the first time can deadlock, which
    showed up as a train status check failing on a freshly started process.
    """
    from backend.app.environment.flood import api as _flood  # noqa: F401
    from backend.app.environment.pm25 import live_service as _pm25  # noqa: F401
    from backend.app.environment.weather import api as _weather  # noqa: F401
    from backend.app.mobility.traffic import api as _traffic  # noqa: F401
    from backend.app.mobility.transit import data as _transit_data  # noqa: F401
    from backend.app.mobility.transit import live as _transit_live  # noqa: F401


def fetch_weather() -> Source:
    def call() -> Dict[str, Any]:
        if _offline():
            raise _Unavailable("Live data is switched off (offline mode).")
        from backend.app.environment.weather.api import WeatherApiClient
        snapshot = WeatherApiClient(allow_fallback_fixture=False).fetch()
        if not snapshot.is_live:
            raise _Unavailable("The weather forecast is not confirmed as live.")
        return snapshot.to_dict()

    return _safe("The weather forecast", call)


def fetch_air_quality() -> Source:
    def call() -> Dict[str, Any]:
        from backend.app.environment.pm25.live_service import get_pm25_live_service
        service = get_pm25_live_service()
        # Same step the Air Quality page takes: one live fetch, only if the held reading
        # is old. Without it, a freshly started backend only has the stored reading.
        service.refresh_if_stale()
        snapshot = service.snapshot()
        if snapshot is None:
            raise _Unavailable("No air quality reading is available.")
        return snapshot.to_dict()

    return _safe("Air quality", call)


def fetch_flood_alerts() -> Source:
    def call() -> Dict[str, Any]:
        if _offline():
            raise _Unavailable("Live data is switched off (offline mode).")
        from backend.app.environment.flood.api import FloodAlertsApiClient
        snapshot = FloodAlertsApiClient(offline=False, allow_fallback_fixture=False).fetch()
        if not snapshot.is_live:
            raise _Unavailable("Flood alerts are not confirmed as live.")
        return snapshot.to_dict()

    return _safe("Flood alerts", call)


def fetch_train_status() -> Source:
    def call() -> Dict[str, Any]:
        from backend.app.mobility.transit import live
        return live.train_alerts()

    return _safe("Train service status", call)


def fetch_traffic_incidents() -> Source:
    def call() -> Dict[str, Any]:
        if _offline():
            raise _Unavailable("Live data is switched off (offline mode).")
        from backend.app.mobility.traffic.api import TrafficIncidentsApiClient
        snapshot = TrafficIncidentsApiClient(allow_fallback_fixture=False).fetch()
        if not snapshot.is_live:
            raise _Unavailable("Traffic incidents are not confirmed as live.")
        return snapshot.to_dict()

    return _safe("Traffic incidents", call)


#: Station "interchange" and "terminal" stops in LTA's stop names end like this.
_HUB_ENDINGS = (" int", " ter")


def fetch_nearby_transit(area: str) -> Source:
    """Stations in or beside the area, bus stops in it, and today's station crowd forecast.

    Stations come from a local file. Bus stops come from the stored stop list. The crowd
    forecast is a live LTA call, and a failure there is recorded rather than hiding the rest.
    """
    from backend.app.plancheck import geo

    def call() -> Dict[str, Any]:
        found = geo.stations_for(area)
        data: Dict[str, Any] = {"stations": found, "bus_stops": None, "bus_error": None,
                                "forecast": {}, "forecast_date": None, "forecast_error": None}

        try:
            from backend.app.mobility.transit.data import TransitDataStore
            store = TransitDataStore()
            west, south, east, north = geo.box_of(area)
            inside = [s for s in store.get_bus_stops_in_box(south, north, west, east, limit=5000)
                      if geo.point_in_area(area, s.latitude, s.longitude)]
            hubs = sorted({s.description for s in inside if s.description.lower().endswith(_HUB_ENDINGS)})
            data["bus_stops"] = {"count": len(inside), "hubs": hubs[:4],
                                 "stored_at": (store.get_stats().get("bus_stops_fetched_range") or {}).get("max")}
        except Exception as exc:
            log.warning("Plan Check bus stop lookup failed: %s", type(exc).__name__)
            data["bus_error"] = "The stored bus stop list could not be read."

        lines = sorted({stop["line"] for station in found for stop in station["stops"]})
        if lines:
            try:
                from backend.app.mobility.transit import live
                for line in lines:
                    forecast = live.crowd_forecast(line)
                    data["forecast_date"] = data["forecast_date"] or (forecast.get("date") or "")[:10]
                    for code, slots in forecast.get("stations", {}).items():
                        data["forecast"][code] = slots
            except Exception as exc:
                log.warning("Plan Check crowd forecast failed: %s", type(exc).__name__)
                data["forecast_error"] = "LTA's station crowd forecast could not be fetched."
        return data

    return _safe("Nearby transport", call)


#: How far from a picked spot things are listed, in metres (straight line).
SPOT_STATION_M = 800
SPOT_BUS_M = 300


def fetch_spot(lat: float, lon: float) -> Source:
    """Stations and stored bus stops close to a picked spot."""
    from backend.app.plancheck import geo

    def call() -> Dict[str, Any]:
        near = []
        for station in geo.stations():
            metres = geo.metres_between(lon, lat, *station["at"])
            if metres <= SPOT_STATION_M:
                near.append({"name": station["name"], "metres": round(metres)})
        data: Dict[str, Any] = {"stations": sorted(near, key=lambda s: s["metres"]), "bus_stops": None}
        try:
            from backend.app.mobility.transit.data import TransitDataStore
            pad = 0.004  # a little over SPOT_BUS_M in degrees
            stops = TransitDataStore().get_bus_stops_in_box(lat - pad, lat + pad, lon - pad, lon + pad, limit=500)
            close = sorted((geo.metres_between(lon, lat, s.longitude, s.latitude), s.description) for s in stops)
            data["bus_stops"] = [{"name": n, "metres": round(m)} for m, n in close if m <= SPOT_BUS_M]
        except Exception as exc:
            log.warning("Plan Check spot bus lookup failed: %s", type(exc).__name__)
        return data

    return _safe("Places near your spot", call)


def fetch_all(area: str) -> Dict[str, Source]:
    return {
        "weather": fetch_weather(),
        "air": fetch_air_quality(),
        "flood": fetch_flood_alerts(),
        "trains": fetch_train_status(),
        "traffic": fetch_traffic_incidents(),
        "transit": fetch_nearby_transit(area),
    }
