"""Read-only lookups the assistant may call. Plain Python: no tool calls the model.

Each returns ``{"ok": True, ...}`` or ``{"ok": False, "error": "..."}``. A source
that fails is reported as failed, never replaced with a fixture or a guess.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from pydantic import ValidationError

from backend.app.plancheck import geo, sources
from backend.app.plancheck.areas import display_name, normalise_area
from backend.app.plancheck.graph import run_plan_check
from backend.app.plancheck.models import SG, EventPlan

log = logging.getLogger(__name__)

Result = Dict[str, Any]


def _fail(error: str) -> Result:
    return {"ok": False, "error": error}


def _clock(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(SG).strftime("%H:%M")


def check_event(area: str, date: str, start: str, end: str) -> Result:
    try:
        plan = EventPlan(area=area, date=date, start=start, end=end)
    except ValidationError as exc:
        return _fail(exc.errors()[0]["msg"].replace("Value error, ", ""))
    report = run_plan_check(plan)
    if report["outcome"] != "checked":
        return _fail(report.get("message") or "That event could not be checked.")
    return {
        "ok": True,
        "area": report["plan"]["area"], "date": date, "start": start, "end": end,
        "headline": report["overall"]["headline"],
        "checks": [{k: c[k] for k in ("title", "status", "scope", "summary")} for c in report["checks"]],
    }


def next_buses(stop: str) -> Result:
    from backend.app.mobility.transit import live

    text = str(stop).strip()
    if not (text.isdigit() and len(text) == 5):
        matches = live.search_stops(text, limit=5)
        if not matches:
            return _fail("No bus stop matches that name.")
        if len(matches) > 1:
            return {"ok": False, "error": "Several stops match. Ask which one.",
                    "matches": [{k: m[k] for k in ("code", "name", "road")} for m in matches]}
        text = matches[0]["code"]
    data = live.bus_arrivals(text)
    now = datetime.now(SG)
    services = []
    for service in data["services"][:12]:
        minutes = [max(0, int((datetime.fromisoformat(b["eta"]) - now).total_seconds() // 60))
                   for b in service["buses"][:2]]
        if minutes:
            services.append({"service": service["service_no"], "minutes_away": minutes})
    stop_info = data.get("stop") or {}
    return {"ok": True, "stop_code": text, "stop_name": stop_info.get("name"),
            "road": stop_info.get("road"), "as_of": _clock(data["fetched_at"]), "services": services}


def train_status() -> Result:
    source = sources.fetch_train_status()
    if not source["ok"]:
        return _fail(source["error"])
    data = source["data"]
    return {"ok": True, "status": data["status"], "affected": data["segments"][:5],
            "messages": [m["content"] for m in data["messages"][:3]]}


def station_crowd(line: str) -> Result:
    from backend.app.mobility.transit import live

    code = str(line).strip().upper()
    if code not in live.CROWD_LINES:
        return _fail("Unknown line. Use one of: " + ", ".join(live.CROWD_LINES) + ".")
    data = live.station_crowd(code)
    names = {s["code"]: station["name"] for station in geo.stations() for s in station["stops"]}
    levels: Dict[str, List[str]] = {"h": [], "m": [], "l": []}
    for station_code, level in data["stations"].items():
        # Unopened stations are not in the station file, so they are left out.
        if level in levels and station_code in names:
            levels[level].append(f"{names[station_code]} ({station_code})")
    if not any(levels.values()):
        return _fail("LTA gave no crowd levels for this line right now.")
    return {"ok": True, "line": code, "high": levels["h"], "moderate": levels["m"], "low_count": len(levels["l"])}


def flood_alerts() -> Result:
    source = sources.fetch_flood_alerts()
    if not source["ok"]:
        return _fail(source["error"])
    found = source["data"].get("alerts") or []
    return {"ok": True, "count": len(found),
            "alerts": [{"location": a.get("location"), "type": a.get("type"), "message": a.get("message")}
                       for a in found[:6]]}


def weather_forecast() -> Result:
    source = sources.fetch_weather()
    if not source["ok"]:
        return _fail(source["error"])
    periods = [{
        "period": period.get("time_period_text"),
        "regions": {name: row.get("forecast_text") for name, row in (period.get("regions") or {}).items()},
    } for period in source["data"].get("periods") or []]
    if not periods:
        return _fail("The weather forecast had no periods.")
    return {"ok": True, "forecast": periods}


def air_quality() -> Result:
    source = sources.fetch_air_quality()
    if not source["ok"]:
        return _fail(source["error"])
    regions = source["data"].get("regions") or {}
    return {"ok": True, "unit": "PM2.5 µg/m³",
            "readings": {name: {"value": row.get("value"), "observed_at": row.get("observed_at")}
                         for name, row in regions.items() if isinstance(row, dict)}}


def traffic_incidents(area: str = "") -> Result:
    wanted = None
    if area:
        wanted = normalise_area(area)
        if wanted is None:
            return _fail("Unknown planning area.")
    source = sources.fetch_traffic_incidents()
    if not source["ok"]:
        return _fail(source["error"])
    incidents = source["data"].get("incidents") or []
    if wanted:
        incidents = [i for i in incidents if i.get("coordinates")
                     and geo.point_in_area(wanted, i["coordinates"]["lat"], i["coordinates"]["lon"])]
    return {"ok": True, "area": display_name(wanted) if wanted else "all of Singapore",
            "count": len(incidents),
            "incidents": [{"type": i.get("type"), "message": i.get("message")} for i in incidents[:6]]}


def _spec(name: str, description: str, properties: Dict[str, str], required: Optional[List[str]] = None) -> Dict[str, Any]:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {k: {"type": "string", "description": v} for k, v in properties.items()},
                       "required": list(properties) if required is None else required},
    }}


#: name -> (function, label shown to the user, schema)
TOOLS: Dict[str, tuple] = {
    "check_event": (check_event, "Event check", _spec(
        "check_event", "Check an outdoor event within the next 24 hours. Call once per area or time to compare.",
        {"area": "Singapore planning area, e.g. Bedok", "date": "YYYY-MM-DD",
         "start": "HH:MM 24-hour", "end": "HH:MM 24-hour"})),
    "next_buses": (next_buses, "Bus arrivals", _spec(
        "next_buses", "Live bus arrival times at one stop.", {"stop": "5-digit stop code or stop name"})),
    "train_status": (train_status, "Train service", _spec("train_status", "Current MRT and LRT disruptions.", {})),
    "station_crowd": (station_crowd, "Station crowd", _spec(
        "station_crowd", "How crowded stations on one line are now.",
        {"line": "NSL, EWL, NEL, CCL, DTL, TEL, BPL, SLRT or PLRT"})),
    "flood_alerts": (flood_alerts, "Flood alerts", _spec("flood_alerts", "Current PUB flood alerts.", {})),
    "weather_forecast": (weather_forecast, "Weather forecast", _spec(
        "weather_forecast", "NEA 24-hour forecast by region.", {})),
    "air_quality": (air_quality, "Air quality", _spec("air_quality", "Latest PM2.5 reading by region.", {})),
    "traffic_incidents": (traffic_incidents, "Traffic incidents", _spec(
        "traffic_incidents", "Current road incidents, optionally in one planning area.",
        {"area": "planning area, or empty for all"}, required=[])),
}


def schemas() -> List[Dict[str, Any]]:
    return [spec for _, _, spec in TOOLS.values()]


def run_tool(name: str, arguments: Dict[str, Any]) -> Result:
    entry = TOOLS.get(name)
    if entry is None:
        return _fail("There is no such lookup.")
    function: Callable[..., Result] = entry[0]
    allowed = entry[2]["function"]["parameters"]["properties"]
    clean = {k: str(v)[:80] for k, v in (arguments or {}).items() if k in allowed}
    try:
        sources.preload()
        result = function(**clean)
    except TypeError:
        result = _fail("The lookup was missing a detail.")
    except Exception as exc:
        log.warning("Assistant lookup %s failed: %s", name, type(exc).__name__)
        result = _fail(f"{entry[1]} could not be fetched.")
    log.info("Assistant lookup %s ok=%s", name, result.get("ok"))
    return result
