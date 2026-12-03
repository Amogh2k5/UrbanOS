"""Plan Check: other times, follow-ups and a picked spot. No network."""
from datetime import date, time

import pytest
from pydantic import ValidationError

from backend.app.plancheck import assist, geo, rules
from backend.app.plancheck.models import EventPlan
from tests.test_plan_check import NOW, all_sources, plan

SPOT = {"lat": 1.3535, "lon": 103.945}


def test_other_times_only_when_rain_is_flagged():
    wet = rules.build_report(plan(start=time(13, 0), end=time(15, 0)), NOW, all_sources())
    assert [t["text"] for t in wet["other_times"]] == ["6 pm 02 Dec to 6 am 03 Dec", "6 am to Midday 03 Dec"]
    assert rules.build_report(plan(), NOW, all_sources())["other_times"] is None


def test_a_follow_up_keeps_everything_it_does_not_change():
    before = plan(start=time(16, 0), end=time(18, 0))
    after = assist.follow_up_fields("what about 8 pm instead", {"start": "20:00", "date": "2026-12-09"}, before)
    assert (after["area"], after["date"], after["start"], after["end"]) == ("Tampines", "2026-12-03", "20:00", "22:00")
    assert assist.follow_up_fields("make it nicer", {}, before) is None
    late = assist.follow_up_fields("11 pm", {"start": "23:00"}, before)
    assert late["end"] is None and "midnight" in late["notes"][0]


def test_a_spot_must_be_inside_its_area():
    assert geo.area_at(SPOT["lon"], SPOT["lat"]) == "TAMPINES"
    with pytest.raises(ValidationError):
        EventPlan(area="Bedok", date=date(2026, 12, 3), start=time(10), end=time(12), **SPOT)
    with pytest.raises(ValidationError):
        EventPlan(area="Tampines", date=date(2026, 12, 3), start=time(10), end=time(12), lat=1.35)


def test_a_spot_adds_what_is_close_to_it():
    here = EventPlan(area="Tampines", date=date(2026, 12, 3), start=time(10), end=time(12), **SPOT)
    spot = {"ok": True, "data": {"stations": [{"name": "Tampines", "metres": 40}], "bus_stops": None}}
    traffic = {"ok": True, "data": {"incidents": [{"message": "Accident", "coordinates": SPOT}]}}
    report = rules.build_report(here, NOW, all_sources(spot=spot, traffic=traffic))
    found = next(c for c in report["checks"] if c["id"] == "spot")
    assert "could not be read" in found["summary"] and "right now: 1." in found["summary"]
    assert "Tampines station, about 40 m" in found["details"]
