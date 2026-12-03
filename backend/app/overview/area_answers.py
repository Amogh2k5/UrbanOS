"""Answers about a named planning area, for the overview chat.

Plain rules, no AI. Where a topic's data can be narrowed to the area, say what it
shows there. Where it cannot, say so, so a citywide figure is never read as the
area's own.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend.app.ai.copilot import detect_domains
from backend.app.plancheck import geo, sources
from backend.app.plancheck.areas import display_name, regions_for
from backend.app.plancheck.assist import areas_in

log = logging.getLogger(__name__)

MAX_AREAS = 2
_PRICE_WORDS = re.compile(r"\b(value|price[sd]?|cost|worth|sale|sales|sold|sell\w*)\b", re.I)
_REFERS_BACK = re.compile(r"\b(there|that area|that place|same area|same place)\b", re.I)
_HOME_WORDS = re.compile(r"\b(house|home|bed ?rooms?|[1-5][ -]?bed|[2-5][ -]?room|condo\w*)\b", re.I)
_BEDROOMS = re.compile(r"\b([1-4])[ -]?(?:bed ?rooms?|bed|bhk)\b", re.I)
_ROOMS = re.compile(r"\b([2-5])[ -]?room\b", re.I)
# HDB counts the living room: a 4-room flat usually has 3 bedrooms.
_FLAT_FOR_BEDROOMS = {"1": "2-room", "2": "3-room", "3": "4-room", "4": "5-room"}
# HDB publishes resale figures by town, and a few towns are named differently.
_HDB_TOWN = {
    "DOWNTOWN CORE": "CENTRAL AREA", "OUTRAM": "CENTRAL AREA", "ROCHOR": "CENTRAL AREA",
    "KALLANG": "KALLANG/WHAMPOA",
}


def find_areas(question: str, history: Optional[List[Dict[str, str]]] = None) -> List[str]:
    """Areas named now or, if the question says "there", in the last question that named one."""
    areas = areas_in(question)
    if not areas and _REFERS_BACK.search(question):
        for turn in reversed(history or []):
            if turn.get("role") == "user" and areas_in(turn.get("text") or ""):
                areas = areas_in(turn["text"])
                break
    return areas[:MAX_AREAS]


def topics_for(question: str, module_id: Optional[str], known: Tuple[str, ...]) -> List[str]:
    """Topics asked about, ignoring words that are only part of an area's name."""
    text = question.lower()
    for area in areas_in(question):
        text = re.sub(r"\W+".join(area.lower().split()), " ", text)
    topics = detect_domains(text)
    if _HOME_WORDS.search(text) and _PRICE_WORDS.search(text) and "housing" not in topics:
        topics.append("housing")
    if module_id in known:
        topics = [module_id] + [t for t in topics if t != module_id]
    return topics


def _money(value: float) -> str:
    if value >= 1e9:
        return f"${value / 1e9:.2f} billion"
    if value >= 1e7:
        return f"${value / 1e6:.0f} million"
    if value >= 1e6:
        return f"${value / 1e6:.2f} million"
    return f"${value:,.0f}"


def _live(source: Dict[str, Any]) -> Dict[str, Any]:
    if not source.get("ok"):
        raise LookupError(source.get("error") or "The source is unavailable.")
    return source["data"]


def _land(area: str, question: str) -> str:
    name = display_name(area)
    if _PRICE_WORDS.search(question):
        from backend.app.planning.land.api import get_gls_records
        sold = sorted(
            (r for r in get_gls_records()
             if str(r.get("planning_area") or "").upper() == area
             and r.get("successful_price") and r.get("award_year")),
            key=lambda r: str(r.get("award_date") or r["award_year"]), reverse=True,
        )
        if not sold:
            return f"No government land sales are recorded in {name}, so there is no price to show."
        lines = [f"UrbanOS has no current land valuation for {name}. It has {len(sold)} "
                 "government land sales there. The most recent:"]
        for r in sold[:5]:
            per = f", {_money(r['successful_price'] / r['gfa_sqm'])} per floor area unit" if r.get("gfa_sqm") else ""
            lines.append(f"- {r['award_year']} {r.get('location') or 'location not given'} "
                         f"({r.get('devt_code') or 'type not given'}): {_money(r['successful_price'])}{per}")
        lines.append("These are past sale prices, not adjusted for inflation, and not today's value.")
        return "\n".join(lines)

    from backend.app.planning.land.api import get_land_report
    # Shows the three largest groups of zoned area, which says more than one label.
    for row in get_land_report().planning.planning_areas:
        groups = {g: v for g, v in (row.group_area_sqm or {}).items() if v}
        if row.name.upper() == area and groups:
            total = sum(groups.values())
            top = sorted(groups.items(), key=lambda kv: -kv[1])[:3]
            shares = ", ".join(f"{g} {v / total * 100:.0f}%" for g, v in top)
            return (f"Planned land use in {name}, by zoned area: {shares}. This is Master Plan "
                    "2025 zoning, not current use.")
    return f"No land-use breakdown is available for {name}."


def _weather(area: str, question: str) -> str:
    data = _live(sources.fetch_weather())
    lines = []
    for period in data.get("periods") or []:
        for region in regions_for(area):
            row = (period.get("regions") or {}).get(region) or {}
            if row.get("forecast_text"):
                lines.append(f"- {period.get('time_period_text')}, {region} region: {row['forecast_text']}")
    if not lines:
        raise LookupError("The forecast has no entry for this area's region.")
    return "\n".join([f"NEA's 24-hour forecast around {display_name(area)} (forecasts cover regions, not areas):", *lines])


def _pm25(area: str, question: str) -> str:
    rows = _live(sources.fetch_air_quality()).get("regions") or {}
    lines = []
    for region in regions_for(area):
        row = rows.get(region) or {}
        if row.get("value") is not None:
            seen = str(row.get("observed_at") or "")
            when = datetime.fromisoformat(seen).strftime("%d %b %Y %H:%M") if seen else "time not given"
            lines.append(f"- {region} region: PM2.5 {row['value']:g} µg/m³ (read {when})")
    if not lines:
        raise LookupError("No reading is available for this area's region.")
    return "\n".join([f"Air quality for the region(s) covering {display_name(area)}:", *lines])


def _flood(area: str, question: str) -> str:
    alerts = _live(sources.fetch_flood_alerts()).get("alerts") or []
    name = display_name(area)
    local = [a for a in alerts if name.lower() in str(a.get("location") or "").lower()]
    if local:
        return "\n".join([f"PUB flood alerts naming {name} right now:", *[f"- {a['location']}" for a in local]])
    return (f"PUB lists {len(alerts)} flood alert(s) right now and none names {name}. "
            "This does not show that the area has no flood risk.")


def _traffic(area: str, question: str) -> str:
    inside = []
    for incident in _live(sources.fetch_traffic_incidents()).get("incidents") or []:
        at = incident.get("coordinates") or {}
        if geo.point_in_area(area, at.get("lat"), at.get("lon")):
            inside.append(f"- {incident.get('message') or incident.get('type') or 'Incident'}")
    name = display_name(area)
    if not inside:
        return f"LTA lists no traffic incident inside {name} right now. This does not describe congestion."
    return "\n".join([f"LTA lists {len(inside)} traffic incident(s) inside {name} right now:", *inside[:5]])


def _transit(area: str, question: str) -> str:
    names = [s["name"] for s in geo.stations_for(area)]
    name = display_name(area)
    if not names:
        return f"No open MRT or LRT station is in or beside {name}."
    return f"MRT and LRT stations in or beside {name}: {', '.join(names)}."


def _housing(area: str, question: str) -> str:
    from backend.app.planning.housing.api import get_housing_report
    report = get_housing_report()
    town = _HDB_TOWN.get(area, area)
    row = next((r for r in report.town_prices if str(r.get("town")).upper() == town), None)
    name = display_name(area)
    if row is None:
        return f"HDB publishes no resale median for a town matching {name}."
    period = report.resale_trend[-1]["period"] if report.resale_trend else "latest published period"
    prices = {flat: v for flat, v in row.items() if flat != "town" and isinstance(v, (int, float))}
    label = name if town == area else f"HDB's {town.title()} town, which includes {name}"
    notes = ["These are HDB flats only. UrbanOS has no condo or landed home prices for a single area."]
    wanted = None
    bedrooms, rooms = _BEDROOMS.search(question), _ROOMS.search(question)
    if bedrooms:
        wanted = _FLAT_FOR_BEDROOMS[bedrooms.group(1)]
        notes.insert(0, f"A {bedrooms.group(1)}-bedroom home usually means an HDB {wanted} flat.")
    elif rooms:
        wanted = f"{rooms.group(1)}-room"
    if wanted:
        match = {f: v for f, v in prices.items() if f.lower().replace(" ", "-") == wanted}
        if not match:
            notes.insert(0, f"No {wanted} median is published here for {period}. Other flat types:")
        prices = match or prices
    lines = [f"- {flat}: {_money(v)}" for flat, v in prices.items()]
    return "\n".join([f"Median HDB resale prices for {label} ({period}):", *lines, *notes])


HANDLERS: Dict[str, Callable[[str, str], str]] = {
    "land": _land, "weather": _weather, "pm25": _pm25, "flood": _flood,
    "traffic": _traffic, "transit": _transit, "housing": _housing,
}


def answer(question: str, areas: List[str], topics: List[str], labels: Dict[str, str]) -> Tuple[str, List[str]]:
    """(text for the topics that can be narrowed, names of those that cannot)."""
    sources.preload()
    parts: List[str] = []
    for topic in topics:
        if topic not in HANDLERS:
            continue
        for area in areas:
            try:
                parts.append(HANDLERS[topic](area, question))
            except Exception as exc:  # noqa: BLE001 - say it failed, never substitute
                log.warning("Area answer %s failed: %s", topic, exc)
                parts.append(f"{labels.get(topic, topic.title())} data for {display_name(area)} "
                             "is unavailable right now.")
    return "\n\n".join(parts), [labels.get(t, t.title()) for t in topics if t not in HANDLERS]
