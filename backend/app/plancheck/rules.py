"""Fixed rules that turn fetched data into findings. No AI decides anything here.

Two kinds of finding, kept apart on purpose:

* forecast: data that looks ahead to the event time (the weather forecast).
* current: a reading from right now. It is shown as context, and only raised
  as something to watch when the event starts soon, because it says nothing
  about conditions later on.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from backend.app.plancheck import geo
from backend.app.plancheck.sources import SPOT_STATION_M
from backend.app.plancheck.areas import display_name, regions_for
from backend.app.plancheck.models import SG, EventPlan

#: A reading from right now only counts as a concern if the event starts within this many hours.
NEAR_TERM_HOURS = 3
#: An air quality reading older than this is not used.
AIR_QUALITY_MAX_AGE_HOURS = 3
#: UrbanOS's existing air quality threshold (µg/m³), the same one the Overview uses.
PM25_WATCH_ABOVE = 100
#: How far ahead a plan may be checked, matching the 24-hour forecast.
MAX_HOURS_AHEAD = 24

# NEA two-letter forecast codes: (severity, plain label).
# 0 = nothing to flag, 1 = haze, 2 = light rain, 3 = rain, 4 = heavy or thundery rain.
_CODES: Dict[str, Tuple[int, str]] = {
    "FA": (0, "fair"), "FN": (0, "fair"), "FW": (0, "fair and warm"), "PC": (0, "partly cloudy"),
    "PN": (0, "partly cloudy"), "CL": (0, "cloudy"), "OC": (0, "overcast"), "WD": (0, "windy"),
    "WC": (0, "windy and cloudy"), "WF": (0, "windy and fair"), "SW": (0, "strong winds"),
    "BR": (0, "mist"), "FG": (0, "foggy"),
    "HZ": (1, "hazy"), "LH": (1, "slightly hazy"),
    "DR": (2, "drizzle"), "LR": (2, "light rain"), "LS": (2, "light showers"),
    "MR": (3, "moderate rain"), "RA": (3, "rain"), "SH": (3, "showers"), "PS": (3, "passing showers"),
    "WR": (3, "windy with rain"), "WS": (3, "windy with showers"),
    "HR": (4, "heavy rain"), "HS": (4, "heavy showers"), "HT": (4, "heavy thundery showers"),
    "TL": (4, "thundery showers"), "TS": (4, "thunderstorms"), "TRW": (4, "thundery showers"),
}


def classify_forecast(code: Optional[str]) -> Optional[Tuple[int, str]]:
    """Severity and label for an NEA code, or None when the code is not recognised."""
    return _CODES.get((code or "").strip().upper())


def _dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=SG)


def _clock(moment: datetime) -> str:
    local = moment.astimezone(SG)
    return local.strftime("%I:%M %p").lstrip("0").lower()


def _join(items: List[str]) -> str:
    items = list(dict.fromkeys(items))
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _check(check_id: str, title: str, status: str, scope: str, summary: str,
           details: Optional[List[str]] = None, source: Optional[str] = None,
           as_of: Optional[str] = None) -> Dict[str, Any]:
    return {"id": check_id, "title": title, "status": status, "scope": scope,
            "summary": summary, "details": details or [], "source": source, "as_of": as_of}


def _unavailable(check_id: str, title: str, scope: str, why: str) -> Dict[str, Any]:
    return _check(check_id, title, "unavailable", scope, why)


def _soon(plan: EventPlan, now: datetime) -> bool:
    return plan.starts_at <= now + timedelta(hours=NEAR_TERM_HOURS)


# --------------------------------------------------------------------------- weather

def check_weather(plan: EventPlan, source: Dict[str, Any]) -> Dict[str, Any]:
    title = "Weather forecast"
    if not source.get("ok"):
        return _unavailable("weather", title, "forecast", f"{source.get('error')} No weather result is given.")
    data = source["data"]
    periods = data.get("periods") or []
    regions = regions_for(plan.area)
    start, end = plan.starts_at, plan.ends_at
    overlapping = [p for p in periods if _dt(p["time_period_start"]) < end and _dt(p["time_period_end"]) > start]
    if not overlapping:
        return _unavailable("weather", title, "forecast", "The forecast does not cover your event time, so no weather result is given.")

    details: List[str] = []
    worst: Tuple[int, str, str, str] = (-1, "", "", "")  # severity, label, region, period text
    unknown_codes: List[str] = []
    seen_region = False
    for period in overlapping:
        for region in regions:
            row = (period.get("regions") or {}).get(region)
            if not row:
                continue
            seen_region = True
            known = classify_forecast(row.get("forecast_code"))
            text = row.get("forecast_text") or row.get("forecast_code") or "no description"
            details.append(f"{region.title()}, {period.get('time_period_text')}: {text}")
            if known is None:
                unknown_codes.append(str(row.get("forecast_code")))
                continue
            if known[0] > worst[0]:
                worst = (known[0], text, region, str(period.get("time_period_text")))
    if not seen_region:
        return _unavailable("weather", title, "forecast", "The forecast has no entry for your area's region, so no weather result is given.")

    names = _join([r.title() for r in regions])
    as_of = data.get("issue_timestamp") or data.get("snapshot_at")
    source_name = "NEA 24-hour forecast"
    gap = start < min(_dt(p["time_period_start"]) for p in periods) or end > max(_dt(p["time_period_end"]) for p in periods)
    tail = " Forecast periods are several hours long, so this does not say when or whether rain falls during your event."
    if gap:
        details.append("Part of your event time is outside the forecast, so it was not checked.")
    if unknown_codes:
        details.append("Forecast codes not recognised, and so not judged: " + _join(unknown_codes) + ".")

    if worst[0] >= 2:
        where = f"the {worst[2].title()} region" if len(regions) == 1 else f"the {worst[2].title()} region (one of {names}, since {display_name(plan.area)} sits near a border)"
        summary = f"The forecast for {where} is {worst[1].lower()} ({worst[3]}), which overlaps your event." + tail
        status = "watch"
    elif worst[0] < 0:
        return _unavailable("weather", title, "forecast", "The forecast codes for your event time were not recognised, so no weather result is given.")
    else:
        summary = f"The forecast for the {names} region shows no rain during your event." + (" Haze is forecast." if worst[0] == 1 else "") + tail
        status = "ok"
    return _check("weather", title, status, "forecast", summary, details, source_name, as_of)


# --------------------------------------------------------------------------- current readings

def check_flood(plan: EventPlan, now: datetime, source: Dict[str, Any]) -> Dict[str, Any]:
    title = "Flood alerts right now"
    if not source.get("ok"):
        return _unavailable("flood", title, "current", f"{source.get('error')} Flood alerts could not be checked.")
    data = source["data"]
    alerts = data.get("alerts") or []
    as_of = data.get("snapshot_at")
    if not alerts:
        return _check("flood", title, "context", "current", "PUB lists no flood alerts right now. This does not show flood risk during your event.",
                      source="PUB flood alerts", as_of=as_of)
    area_name = display_name(plan.area).lower()
    local = [a for a in alerts if area_name in str(a.get("location") or "").lower()]
    soon = _soon(plan, now)
    summary = f"PUB lists {len(alerts)} flood alert{'s' if len(alerts) != 1 else ''} right now" + (", including one in your area" if local else "") + "."
    summary += " Your event starts soon, so check them." if soon else " Your event is later, so these may no longer apply."
    details = [f"{a.get('location') or 'Location not given'}" + (f": {a.get('type')}" if a.get("type") else "") for a in alerts[:6]]
    return _check("flood", title, "watch" if soon else "context", "current", summary, details, "PUB flood alerts", as_of)


def check_air_quality(plan: EventPlan, now: datetime, source: Dict[str, Any]) -> Dict[str, Any]:
    title = "Air quality right now"
    if not source.get("ok"):
        return _unavailable("air", title, "current", f"{source.get('error')} Air quality could not be checked.")
    data = source["data"]
    rows = data.get("regions") or {}
    regions = regions_for(plan.area)
    mine = {r: rows[r] for r in regions if isinstance(rows.get(r), dict) and isinstance(rows[r].get("value"), (int, float))}
    if not mine:
        return _unavailable("air", title, "current", "No air quality reading is available for your area's region.")
    newest = max(_dt(r["observed_at"]) for r in mine.values() if r.get("observed_at")) if any(r.get("observed_at") for r in mine.values()) else None
    if newest is None or now - newest > timedelta(hours=AIR_QUALITY_MAX_AGE_HOURS):
        when = f"from {newest.astimezone(SG).strftime('%d %b, %I:%M %p').lstrip('0')}" if newest else "with no time given"
        return _unavailable("air", title, "current", f"The newest air quality reading is {when}, too old to use, so no result is given.")
    value = max(r["value"] for r in mine.values())
    names = _join([r.title() for r in mine])
    high = value > PM25_WATCH_ABOVE
    soon = _soon(plan, now)
    summary = f"PM2.5 is {value:g} µg/m³ in the {names} region as of {_clock(newest)}."
    if high:
        summary += f" That is above UrbanOS's {PM25_WATCH_ABOVE} µg/m³ level."
    summary += " It does not show air quality during your event."
    return _check("air", title, "watch" if (high and soon) else "context", "current", summary,
                  source="NEA PM2.5", as_of=newest.isoformat())


def check_trains(plan: EventPlan, now: datetime, source: Dict[str, Any]) -> Dict[str, Any]:
    title = "Train service right now"
    if not source.get("ok"):
        return _unavailable("trains", title, "current", f"{source.get('error')} Train service could not be checked.")
    data = source["data"]
    status = data.get("status")
    as_of = data.get("fetched_at")
    if status == "normal":
        return _check("trains", title, "context", "current", "LTA reports no train disruption right now. This can change before your event.",
                      source="LTA train service alerts", as_of=as_of)
    if status == "disrupted":
        segments = data.get("segments") or []
        details = [" ".join(filter(None, [s.get("line"), "stations " + ", ".join(s.get("stations") or []) if s.get("stations") else None])) for s in segments]
        soon = _soon(plan, now)
        summary = "LTA reports a train disruption right now." + (" Your event starts soon, so check how people will travel." if soon else " Your event is later, so it may be over by then.")
        return _check("trains", title, "watch" if soon else "context", "current", summary, [d for d in details if d], "LTA train service alerts", as_of)
    return _unavailable("trains", title, "current", "LTA did not say whether train service is normal. This does not mean it is.")


# --------------------------------------------------------------------------- getting there and traffic

_LEVEL_ORDER = {"l": 0, "m": 1, "h": 2}
_LEVEL_WORDS = {"l": "low", "m": "moderate", "h": "high"}
MAX_STATIONS_LISTED = 8


def _expected_level(slots: List[Dict[str, Any]], start: datetime, end: datetime) -> Optional[str]:
    """The highest crowd level LTA forecasts in any half-hour that overlaps the event."""
    levels = [s["level"] for s in slots
              if s.get("level") in _LEVEL_ORDER and _dt(s["start"]) < end and _dt(s["start"]) + timedelta(minutes=30) > start]
    return max(levels, key=_LEVEL_ORDER.get) if levels else None


def check_transit(plan: EventPlan, now: datetime, source: Dict[str, Any], trains: Dict[str, Any]) -> Dict[str, Any]:
    title = "Getting there"
    if not source.get("ok"):
        return _unavailable("transit", title, "current", f"{source.get('error')} Nearby stations and bus stops could not be listed.")
    data = source["data"]
    stations = data.get("stations") or []
    bus = data.get("bus_stops")
    area_name = display_name(plan.area)
    start, end = plan.starts_at, plan.ends_at

    # Crowd forecasts are for one day only, so use them only when they match the event date.
    forecast_ok = not data.get("forecast_error") and data.get("forecast_date") == plan.date.isoformat()
    disrupted: set = set()
    if trains.get("ok") and trains["data"].get("status") == "disrupted":
        for segment in trains["data"].get("segments") or []:
            disrupted.update(segment.get("stations") or [])

    details: List[str] = []
    busy: List[str] = []
    disruption_at: List[str] = []
    for station in stations[:MAX_STATIONS_LISTED]:
        codes = [stop["code"] for stop in station["stops"]]
        label = f"{station['name']} ({', '.join(codes)})"
        if not station.get("inside", True):
            label += f", about {station['edge_m']} m outside the area"
        notes: List[str] = []
        if forecast_ok:
            known = [lv for lv in (_expected_level(data["forecast"].get(c, []), start, end) for c in codes) if lv]
            if known:
                worst = max(known, key=_LEVEL_ORDER.get)
                notes.append(f"{_LEVEL_WORDS[worst]} crowding expected during your event")
                if worst == "h":
                    busy.append(station["name"])
            else:
                notes.append("no crowd forecast for your event times")
        if disrupted & set(codes):
            notes.append("LTA lists a disruption here")
            disruption_at.append(station["name"])
        details.append(label + (": " + "; ".join(notes) if notes else ""))
    if len(stations) > MAX_STATIONS_LISTED:
        details.append(f"And {len(stations) - MAX_STATIONS_LISTED} more.")

    parts: List[str] = []
    if busy:
        parts.append(f"High crowding is expected at {_join(busy)} during your event.")
    if disruption_at:
        parts.append(f"LTA lists a disruption at {_join(disruption_at)}.")
    if stations:
        shown = [f"{st['name']} ({', '.join(stop['code'] for stop in st['stops'])})" for st in stations[:3]]
        listed = f"{', '.join(shown)} and {len(stations) - 3} more" if len(stations) > 3 else _join(shown)
        parts.append(f"MRT and LRT stations in or beside {area_name}: {listed}.")
    else:
        parts.append(f"No open MRT or LRT station is in {area_name} or within {geo.NEAR_EDGE_METRES} m of its edge.")
    if bus:
        hubs = f", including {_join(bus['hubs'])}" if bus.get("hubs") else ""
        when = f" (stored list, updated {bus['stored_at'][:10]})" if bus.get("stored_at") else ""
        parts.append(f"{bus['count']} bus stops are in the area{hubs}{when}.")
    elif data.get("bus_error"):
        parts.append(data["bus_error"])
    if data.get("forecast_error"):
        parts.append(data["forecast_error"] + " Station crowding is not shown.")
    elif stations and not forecast_ok:
        parts.append("LTA's station crowd forecast covers today only, so crowding for your event date is not shown.")
    parts.append("Next-train times and bus arrival times are not part of this check.")

    return _check("transit", title, "watch" if (busy or disruption_at) else "context",
                  "forecast" if forecast_ok else "current", " ".join(parts), details,
                  "Station positions: OpenStreetMap. Crowding: LTA. Bus stops: stored LTA list.")


def check_traffic(plan: EventPlan, now: datetime, source: Dict[str, Any]) -> Dict[str, Any]:
    title = "Traffic incidents right now"
    if not source.get("ok"):
        return _unavailable("traffic", title, "current", f"{source.get('error')} Traffic could not be checked.")
    data = source["data"]
    area_name = display_name(plan.area)
    inside = []
    for incident in data.get("incidents") or []:
        at = incident.get("coordinates") or {}
        if geo.point_in_area(plan.area, at.get("lat"), at.get("lon")):
            inside.append(str(incident.get("message") or incident.get("type") or "Incident"))
    as_of = data.get("snapshot_at")
    tail = " This does not show traffic during your event."
    if not inside:
        return _check("traffic", title, "context", "current", f"LTA lists no traffic incident inside {area_name} right now." + tail,
                      source="LTA traffic incidents", as_of=as_of)
    soon = _soon(plan, now)
    summary = f"LTA lists {len(inside)} traffic incident{'s' if len(inside) != 1 else ''} inside {area_name} right now."
    summary += " Your event starts soon, so check the routes in." if soon else " Your event is later, so these may be cleared by then."
    return _check("traffic", title, "watch" if soon else "context", "current", summary, inside[:5], "LTA traffic incidents", as_of)


# --------------------------------------------------------------------------- picked spot

SPOT_INCIDENT_M = 1000


def check_spot(plan: EventPlan, now: datetime, source: Dict[str, Any], traffic: Dict[str, Any]) -> Dict[str, Any]:
    title = "Near your spot"
    if not source.get("ok"):
        return _unavailable("spot", title, "current", f"{source.get('error')} Nothing near your spot could be listed.")
    data = source["data"]
    details = [f"{s['name']} station, about {s['metres']} m" for s in data["stations"][:5]]
    stops = data.get("bus_stops")
    details += [f"Bus stop {s['name']}, about {s['metres']} m" for s in (stops or [])[:5]]
    parts = [f"MRT or LRT stations within {SPOT_STATION_M} m: {len(data['stations'])}."]
    parts.append("The stored bus stop list could not be read." if stops is None else f"Bus stops within 300 m: {len(stops)}.")
    close: List[str] = []
    if not traffic.get("ok"):
        parts.append("Traffic incidents near the spot could not be checked.")
    else:
        for incident in traffic["data"].get("incidents") or []:
            at = incident.get("coordinates") or {}
            if at.get("lat") is None or at.get("lon") is None:
                continue
            metres = geo.metres_between(plan.lon, plan.lat, at["lon"], at["lat"])
            if metres <= SPOT_INCIDENT_M:
                close.append(f"{incident.get('message') or incident.get('type') or 'Incident'} (about {round(metres)} m)")
        parts.append(f"Traffic incidents listed within 1 km right now: {len(close)}.")
    parts.append("Distances are straight lines, not walking routes.")
    status = "watch" if close and _soon(plan, now) else "context"
    return _check("spot", title, status, "current", " ".join(parts), details + close[:5],
                  "Station positions: OpenStreetMap. Bus stops: stored LTA list. Incidents: LTA.")


# --------------------------------------------------------------------------- other times

def other_times(plan: EventPlan, now: datetime, source: Dict[str, Any]) -> List[Dict[str, str]]:
    """Forecast blocks in the next 24 hours with no rain for the area's regions.

    A block only counts if enough of it is still ahead to hold an event of the same length.
    """
    if not source.get("ok"):
        return []
    length = plan.ends_at - plan.starts_at
    horizon = now + timedelta(hours=MAX_HOURS_AHEAD)
    found = []
    for period in source["data"].get("periods") or []:
        start, end = _dt(period["time_period_start"]), _dt(period["time_period_end"])
        if min(end, horizon) - max(start, now) < length:
            continue
        rows = [(period.get("regions") or {}).get(r) for r in regions_for(plan.area)]
        known = [classify_forecast(row.get("forecast_code")) if row else None for row in rows]
        if all(k is not None and k[0] < 2 for k in known):
            found.append({"start": start.isoformat(), "end": end.isoformat(), "text": str(period.get("time_period_text"))})
    return found


# --------------------------------------------------------------------------- the whole report

def not_checked(checks: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    items = [
        {"item": "Air quality during your event", "reason": "UrbanOS's next-day estimate has not been tested for this use."},
        {"item": "Flooding during your event", "reason": "Flood alerts show what is happening now, not what will happen."},
        {"item": "Road works and closures near your venue", "reason": "The road works list has road names but no locations, so this version does not check roads."},
        {"item": "Traffic speeds and congestion near your venue", "reason": "Only listed incidents are checked, and only for right now."},
        {"item": "Traffic and crowds your event may cause", "reason": "There is no tested way to estimate this."},
        {"item": "Other events and permits", "reason": "No data for these is connected."},
    ]
    for check in checks:
        if check["status"] == "unavailable":
            items.insert(0, {"item": check["title"], "reason": check["summary"]})
    return items


def overall(checks: List[Dict[str, Any]]) -> Dict[str, str]:
    weather = next(c for c in checks if c["id"] == "weather")
    watching = [c for c in checks if c["status"] == "watch"]
    if weather["status"] == "unavailable":
        return {"level": "incomplete", "headline": "The weather could not be checked"}
    if watching:
        names = _join([c["title"].replace(" right now", "").lower() for c in watching])
        count = len(watching)
        return {"level": "watch", "headline": f"{count} thing{'s' if count != 1 else ''} to watch: {names}"}
    return {"level": "no_flags", "headline": "No concern flagged by the checks that ran"}


def build_report(plan: EventPlan, now: datetime, sources: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    checks = [
        check_weather(plan, sources["weather"]),
        check_transit(plan, now, sources["transit"], sources["trains"]),
        check_traffic(plan, now, sources["traffic"]),
        check_flood(plan, now, sources["flood"]),
        check_air_quality(plan, now, sources["air"]),
        check_trains(plan, now, sources["trains"]),
    ]
    if plan.lat is not None:
        missing = {"ok": False, "error": "Places near your spot were not fetched."}
        checks.insert(1, check_spot(plan, now, sources.get("spot", missing), sources["traffic"]))
    regions = regions_for(plan.area)
    rain = checks[0]["status"] == "watch"
    return {
        "outcome": "checked",
        # None when no rain was flagged, so there is no reason to suggest another time.
        "other_times": other_times(plan, now, sources["weather"]) if rain else None,
        "generated_at": now.isoformat(),
        "plan": {
            "area": display_name(plan.area),
            "date": plan.date.isoformat(),
            "start": plan.start.strftime("%H:%M"),
            "end": plan.end.strftime("%H:%M"),
            "setting": plan.setting,
            "lat": plan.lat,
            "lon": plan.lon,
            "forecast_regions": [r.title() for r in regions],
        },
        "overall": overall(checks),
        "checks": checks,
        "not_checked": not_checked(checks),
        "notes": [
            "The area is matched to NEA forecast regions using UrbanOS's own approximate table, not an official boundary."
            + (" This area sits near a border, so both regions were checked." if len(regions) > 1 else ""),
            "No result means \"nothing flagged\", never \"safe\".",
        ],
    }


def window_outcome(plan: EventPlan, now: datetime) -> Tuple[str, str]:
    """Can this plan be checked? One of: ok, past, too_far, with a plain message."""
    if plan.ends_at <= now:
        return "past", "That event has already finished."
    if plan.ends_at > now + timedelta(hours=MAX_HOURS_AHEAD):
        return "too_far", (f"This version checks events that end within {MAX_HOURS_AHEAD} hours from now. "
                           "Try again closer to the time.")
    return "ok", ""
