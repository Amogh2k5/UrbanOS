"""Chat answers that need no AI: saved public rules, and why traffic may be heavy.

Both chat routes try this first. ``None`` means the question is not one of these.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.overview import area_answers
from backend.app.plancheck import geo, sources
from backend.app.plancheck.areas import display_name, regions_for
from backend.app.plancheck.models import SG

log = logging.getLogger(__name__)

KB_FILE = Path(__file__).parent / "rules_kb.json"

_ASKS_RULE = re.compile(
    r"\b(rules?|laws?|legal|illegal|allowed|permits?|licen[cs]es?|regulations?|banned?|"
    r"penalt\w+|fined?|can i|may i|am i|do i need)\b", re.I)
# Words that make it a rules question even when no saved rule matches.
_SURELY_RULE = re.compile(r"\b(rules?|laws?|legal|illegal|permits?|licen[cs]es?|regulations?)\b", re.I)
_WHY = re.compile(r"\b(why|how come|reason|cause[sd]?)\b", re.I)
_TRAFFIC = re.compile(r"\b(traffic|jam\w*|congest\w*|crowded roads?|slow)\b", re.I)
_RAIN = re.compile(r"rain|shower|thunder", re.I)


@lru_cache(maxsize=1)
def _kb() -> Dict[str, Any]:
    return json.loads(KB_FILE.read_text(encoding="utf-8"))


def rules_answer(question: str) -> Optional[str]:
    if not _ASKS_RULE.search(question):
        return None
    kb = _kb()
    found = [r for r in kb["rules"] if re.search(r["match"], question, re.I)]
    if not found:
        if not _SURELY_RULE.search(question):
            return None
        topics = ", ".join(r["topic"] for r in kb["rules"])
        return ("I don't have a rule saved on that. This does not mean none applies.\n"
                f"I can answer about {topics}.")
    parts = []
    for rule in found[:2]:
        parts.append("\n".join([
            *rule["answer"],
            f"Source: {rule['agency']}, checked {kb['checked']}: {rule['url']}",
        ]))
    return "\n\n".join(parts)


def _rush_hour(now: datetime) -> Optional[str]:
    if now.weekday() >= 5:
        return None
    hour = now.hour + now.minute / 60
    if 7 <= hour < 9.5:
        return "morning"
    if 17 <= hour < 20:
        return "evening"
    return None


def _raining(area: str, now: datetime) -> bool:
    source = sources.fetch_weather()
    if not source.get("ok"):
        return False
    for period in source["data"].get("periods") or []:
        start = datetime.fromisoformat(period["time_period_start"])
        end = datetime.fromisoformat(period["time_period_end"])
        if start <= now < end:
            return any(_RAIN.search(str(((period.get("regions") or {}).get(r) or {}).get("forecast_text") or ""))
                       for r in regions_for(area))
    return False


def why_traffic(area: Optional[str], now: datetime) -> str:
    """Plain reasons from the clock, LTA incidents and the forecast. Causes are
    worded as likely, since none of these proves why a road is slow."""
    where = display_name(area) if area else "Singapore"
    sources.preload()
    source = sources.fetch_traffic_incidents()
    incidents: Optional[List[str]] = None
    if source.get("ok"):
        incidents = []
        for item in source["data"].get("incidents") or []:
            at = item.get("coordinates") or {}
            if area is None or geo.point_in_area(area, at.get("lat"), at.get("lon")):
                incidents.append(str(item.get("message") or item.get("type") or "an incident"))
    clock = now.strftime("%I:%M %p").lstrip("0")
    rush = _rush_hour(now)
    lines = []
    if rush:
        lines.append(f"Traffic in {where} is probably heavy because it is the weekday {rush} rush hour.")
    if incidents:
        count = len(incidents)
        lead = "It may not help that" if rush else "One likely reason:"
        lines.append(f"{lead} LTA reports {count} traffic incident{'s' if count != 1 else ''} "
                     f"in {where} right now, such as: {incidents[0]}")
    if area and _raining(area, now):
        lines.append("Rain is forecast around now, which usually slows traffic.")
    if not lines:
        lines.append(f"I can't see a clear reason for heavy traffic in {where}. It is {clock}, "
                     "outside the usual weekday rush hours.")
    if incidents is None:
        lines.append("I couldn't check for accidents or road incidents just now.")
    elif not incidents:
        lines.append("LTA reports no accident or incident there right now.")
    return " ".join(lines)


def answer(question: str, history: Optional[List[Dict[str, str]]] = None,
           now: Optional[datetime] = None) -> Optional[str]:
    try:
        if _WHY.search(question) and _TRAFFIC.search(question):
            # "downtown" on its own is how people say Downtown Core.
            text = re.sub(r"\bdowntown\b(?! core)", "downtown core", question, flags=re.I)
            areas = area_answers.find_areas(text, history)
            return why_traffic(areas[0] if areas else None, now or datetime.now(SG))
        return rules_answer(question)
    except Exception as exc:  # noqa: BLE001 - fall back to the usual chat
        log.warning("Instant answer failed: %s", exc)
        return None
