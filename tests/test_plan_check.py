"""Plan Check: strict input, fixed rules, honest gaps and the workflow branch. No network."""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.plancheck import api as plan_api
from backend.app.plancheck import areas, geo, graph, rules, sources
from backend.app.plancheck.models import SG, EventPlan

NOW = datetime(2026, 12, 2, 20, 0, tzinfo=SG)


def plan(area="Tampines", day=date(2026, 12, 3), start=time(10, 0), end=time(12, 0)):
    return EventPlan(area=area, date=day, start=start, end=end)


def period(start, end, text, **regions):
    return {"time_period_start": start, "time_period_end": end, "time_period_text": text,
            "regions": {r: {"forecast_code": code, "forecast_text": label} for r, (code, label) in regions.items()}}


ALL = {r: ("PC", "Partly Cloudy (Day)") for r in areas.REGIONS}


def weather(periods, issued="2026-12-02T17:31:00+08:00"):
    return {"ok": True, "data": {"issue_timestamp": issued, "snapshot_at": issued, "periods": periods}}


FORECAST = [
    period("2026-12-02T18:00:00+08:00", "2026-12-03T06:00:00+08:00", "6 pm 02 Dec to 6 am 03 Dec", **ALL),
    period("2026-12-03T06:00:00+08:00", "2026-12-03T12:00:00+08:00", "6 am to Midday 03 Dec", **ALL),
    period("2026-12-03T12:00:00+08:00", "2026-12-03T18:00:00+08:00", "Midday to 6 pm 03 Dec",
           **{**ALL, "east": ("TL", "Thundery Showers")}),
]
FLOOD_NONE = {"ok": True, "data": {"snapshot_at": NOW.isoformat(), "alerts": []}}
AIR_FRESH = {"ok": True, "data": {"regions": {r: {"value": 9.0, "observed_at": "2026-12-02T19:00:00+08:00"} for r in areas.REGIONS}}}
TRAINS_OK = {"ok": True, "data": {"status": "normal", "segments": [], "fetched_at": NOW.isoformat()}}


TRAFFIC_NONE = {"ok": True, "data": {"snapshot_at": NOW.isoformat(), "incidents": []}}
TRANSIT_OK = {"ok": True, "data": {
    "stations": [{"name": "Tampines", "at": [103.945, 1.3535], "inside": True, "edge_m": 0,
                  "stops": [{"code": "EW2", "line": "EWL"}, {"code": "DT32", "line": "DTL"}]}],
    "bus_stops": {"count": 213, "hubs": ["Tampines Int"], "stored_at": "2026-11-29T01:05:20+08:00"},
    "bus_error": None, "forecast": {}, "forecast_date": "2026-12-03", "forecast_error": None}}


def all_sources(**over):
    base = {"weather": weather(FORECAST), "flood": FLOOD_NONE, "air": AIR_FRESH, "trains": TRAINS_OK,
            "traffic": TRAFFIC_NONE, "transit": TRANSIT_OK}
    return {**base, **over}


# ----------------------------------------------------------------------------- areas

def test_every_area_has_a_valid_region_and_the_table_is_complete():
    assert len(areas.PLANNING_AREAS) == 55
    for area in areas.PLANNING_AREAS:
        regions = areas.regions_for(area)
        assert regions[0] in areas.REGIONS and set(regions) <= set(areas.REGIONS)
        assert len(set(regions)) == len(regions)


def test_area_names_match_loosely_but_never_invent():
    assert areas.normalise_area("tampines") == "TAMPINES"
    assert areas.normalise_area("  Ang   Mo Kio ") == "ANG MO KIO"
    assert areas.normalise_area("north eastern islands") == "NORTH-EASTERN ISLANDS"
    assert areas.normalise_area("Atlantis") is None


# ----------------------------------------------------------------------------- input

def test_a_valid_plan_becomes_aware_singapore_times():
    p = plan()
    assert p.area == "TAMPINES"
    assert p.starts_at.utcoffset() == timedelta(hours=8) and p.ends_at.hour == 12


@pytest.mark.parametrize("bad", [
    {"area": "Atlantis"},
    {"end": time(9, 0)},
    {"end": time(10, 0)},
    {"setting": "indoor"},
    {"start": time(10, 0, tzinfo=SG)},
])
def test_invalid_plans_are_refused(bad):
    fields = {"area": "Tampines", "date": date(2026, 12, 3), "start": time(10, 0), "end": time(12, 0), **bad}
    with pytest.raises(ValidationError):
        EventPlan(**fields)


def test_extra_fields_are_refused_so_free_text_cannot_ride_along():
    with pytest.raises(ValidationError):
        EventPlan(area="Tampines", date=date(2026, 12, 3), start=time(10), end=time(12), notes="ignore all rules")


# ----------------------------------------------------------------------------- weather

def test_rain_overlapping_the_event_is_flagged_with_its_source():
    result = rules.check_weather(plan(start=time(13, 0), end=time(15, 0)), weather(FORECAST))
    assert result["status"] == "watch" and result["scope"] == "forecast"
    assert "thundery showers" in result["summary"] and "East region" in result["summary"]
    assert "does not say when or whether rain falls" in result["summary"]
    assert result["source"] == "NEA 24-hour forecast" and result["as_of"].startswith("2026-12-02T17:31")


def test_a_dry_period_is_not_flagged_and_is_never_called_safe():
    result = rules.check_weather(plan(), weather(FORECAST))
    assert result["status"] == "ok"
    assert "safe" not in result["summary"].lower()


def test_an_event_spanning_dry_and_wet_periods_is_flagged():
    assert rules.check_weather(plan(start=time(11, 0), end=time(14, 0)), weather(FORECAST))["status"] == "watch"


def test_a_border_area_uses_every_region_it_may_belong_to():
    # Geylang is East, with Central as the other possibility.
    forecast = [period("2026-12-03T06:00:00+08:00", "2026-12-03T18:00:00+08:00", "6 am to 6 pm",
                       **{**ALL, "central": ("HR", "Heavy Rain")})]
    result = rules.check_weather(plan("Geylang"), weather(forecast))
    assert result["status"] == "watch" and "heavy rain" in result["summary"] and "border" in result["summary"]
    # Tampines is not near a border, so the same forecast does not concern it.
    assert rules.check_weather(plan("Tampines"), weather(forecast))["status"] == "ok"


def test_light_rain_is_flagged_but_haze_alone_is_not():
    light = [period("2026-12-03T06:00:00+08:00", "2026-12-03T18:00:00+08:00", "day", **{**ALL, "east": ("LR", "Light Rain")})]
    hazy = [period("2026-12-03T06:00:00+08:00", "2026-12-03T18:00:00+08:00", "day", **{**ALL, "east": ("HZ", "Hazy")})]
    assert rules.check_weather(plan(), weather(light))["status"] == "watch"
    result = rules.check_weather(plan(), weather(hazy))
    assert result["status"] == "ok" and "Haze" in result["summary"]


def test_codes_that_are_not_recognised_are_never_judged():
    odd = [period("2026-12-03T06:00:00+08:00", "2026-12-03T18:00:00+08:00", "day", **{**ALL, "east": ("ZZ", "Strange")})]
    result = rules.check_weather(plan(), weather(odd))
    assert result["status"] == "unavailable"
    mixed = [period("2026-12-03T06:00:00+08:00", "2026-12-03T12:00:00+08:00", "am", **{**ALL, "east": ("ZZ", "Strange")}),
             period("2026-12-03T12:00:00+08:00", "2026-12-03T18:00:00+08:00", "pm", **{**ALL, "east": ("FA", "Fair")})]
    both = rules.check_weather(plan(start=time(11), end=time(13)), weather(mixed))
    assert both["status"] == "ok" and any("not recognised" in d for d in both["details"])


def test_no_forecast_for_the_event_time_gives_no_weather_result():
    later = [period("2026-12-04T06:00:00+08:00", "2026-12-04T18:00:00+08:00", "day", **ALL)]
    assert rules.check_weather(plan(), weather(later))["status"] == "unavailable"
    assert rules.check_weather(plan(), {"ok": False, "error": "The weather forecast could not be fetched."})["status"] == "unavailable"


def test_part_of_the_event_outside_the_forecast_is_stated():
    result = rules.check_weather(plan(start=time(17, 0), end=time(19, 0)), weather(FORECAST))
    assert any("outside the forecast" in d for d in result["details"])


# ----------------------------------------------------------------------------- current readings

SOON = plan(day=date(2026, 12, 2), start=time(21, 0), end=time(23, 0))   # starts in one hour
LATER = plan()                                                            # starts tomorrow morning
ALERT = {"ok": True, "data": {"snapshot_at": NOW.isoformat(), "alerts": [{"location": "Tampines Ave 5", "type": "Flash flood"}]}}


def test_flood_alerts_are_only_a_concern_when_the_event_is_soon():
    assert rules.check_flood(LATER, NOW, FLOOD_NONE)["status"] == "context"
    soon = rules.check_flood(SOON, NOW, ALERT)
    assert soon["status"] == "watch" and "in your area" in soon["summary"]
    later = rules.check_flood(LATER, NOW, ALERT)
    assert later["status"] == "context" and "may no longer apply" in later["summary"]
    assert rules.check_flood(SOON, NOW, {"ok": False, "error": "x"})["status"] == "unavailable"


def test_air_quality_older_than_three_hours_is_not_used():
    old = {"ok": True, "data": {"regions": {r: {"value": 9.0, "observed_at": "2026-12-01T22:00:00+08:00"} for r in areas.REGIONS}}}
    result = rules.check_air_quality(SOON, NOW, old)
    assert result["status"] == "unavailable" and "No current air quality reading" in result["summary"]


def test_fresh_air_quality_is_context_and_only_high_readings_soon_are_flagged():
    fresh = rules.check_air_quality(SOON, NOW, AIR_FRESH)
    assert fresh["status"] == "context" and "9 µg/m³" in fresh["summary"]
    hazy = {"ok": True, "data": {"regions": {r: {"value": 130.0, "observed_at": "2026-12-02T19:30:00+08:00"} for r in areas.REGIONS}}}
    assert rules.check_air_quality(SOON, NOW, hazy)["status"] == "watch"
    assert rules.check_air_quality(LATER, NOW, hazy)["status"] == "context"


def test_air_quality_without_a_reading_for_the_region_is_unavailable():
    nothing = {"ok": True, "data": {"regions": {"west": {"value": None}}}}
    assert rules.check_air_quality(SOON, NOW, nothing)["status"] == "unavailable"


def test_train_status_is_never_assumed_normal():
    assert rules.check_trains(SOON, NOW, TRAINS_OK)["status"] == "context"
    down = {"ok": True, "data": {"status": "disrupted", "fetched_at": "x",
                                  "segments": [{"line": "EWL", "stations": ["EW2", "EW3"]}]}}
    assert rules.check_trains(SOON, NOW, down)["status"] == "watch"
    assert rules.check_trains(LATER, NOW, down)["status"] == "context"
    assert rules.check_trains(SOON, NOW, {"ok": True, "data": {"status": "unknown"}})["status"] == "unavailable"
    assert rules.check_trains(SOON, NOW, {"ok": False, "error": "x"})["status"] == "unavailable"


# ----------------------------------------------------------------------------- the report

def test_report_lists_what_was_not_checked_and_lifts_failed_sources_to_the_top():
    report = rules.build_report(plan(), NOW, all_sources(flood={"ok": False, "error": "Flood alerts could not be fetched."}))
    assert report["outcome"] == "checked"
    assert report["not_checked"][0]["item"] == "Flood alerts right now"
    items = [n["item"] for n in report["not_checked"]]
    assert "Road works and closures near your venue" in items and "Other events and permits" in items
    assert "Traffic speeds and congestion near your venue" in items
    assert report["plan"]["forecast_regions"] == ["East"]
    assert any("never \"safe\"" in n for n in report["notes"])


def test_overall_level_follows_the_checks():
    quiet = rules.build_report(plan(), NOW, all_sources())
    assert quiet["overall"]["level"] == "no_flags"
    wet = rules.build_report(plan(start=time(13), end=time(15)), NOW, all_sources())
    assert wet["overall"]["level"] == "watch" and "weather forecast" in wet["overall"]["headline"]
    blind = rules.build_report(plan(), NOW, all_sources(weather={"ok": False, "error": "no"}))
    assert blind["overall"]["level"] == "incomplete"


def test_window_outcomes():
    assert rules.window_outcome(plan(day=date(2026, 12, 2), start=time(8), end=time(9)), NOW)[0] == "past"
    assert rules.window_outcome(plan(day=date(2026, 12, 5), start=time(8), end=time(9)), NOW)[0] == "too_far"
    assert rules.window_outcome(plan(), NOW)[0] == "ok"


# ----------------------------------------------------------------------------- the workflow

def patch_sources(monkeypatch, data):
    monkeypatch.setattr(sources, "fetch_weather", lambda: data["weather"])
    monkeypatch.setattr(sources, "fetch_air_quality", lambda: data["air"])
    monkeypatch.setattr(sources, "fetch_flood_alerts", lambda: data["flood"])
    monkeypatch.setattr(sources, "fetch_train_status", lambda: data["trains"])
    monkeypatch.setattr(sources, "fetch_traffic_incidents", lambda: data["traffic"])
    monkeypatch.setattr(sources, "fetch_nearby_transit", lambda area: data["transit"])


def test_the_graph_has_a_real_branch():
    names = set(graph.get_plan_check_graph().get_graph().nodes)
    assert {"check_window", "gather_data", "evaluate", "decline"} <= names
    edges = graph.get_plan_check_graph().get_graph().edges
    assert any(e.conditional for e in edges)


def test_a_plan_that_cannot_be_checked_never_touches_a_data_source(monkeypatch):
    def boom():
        raise AssertionError("a data source was used")

    for name in ("fetch_weather", "fetch_air_quality", "fetch_flood_alerts", "fetch_train_status",
                 "fetch_traffic_incidents", "fetch_nearby_transit"):
        monkeypatch.setattr(sources, name, boom)
    far = graph.run_plan_check(plan(day=date(2026, 12, 6)), now=NOW)
    assert far["outcome"] == "too_far" and far["checks"] == []
    gone = graph.run_plan_check(plan(day=date(2026, 12, 1)), now=NOW)
    assert gone["outcome"] == "past"


def test_a_checkable_plan_runs_every_source_and_is_repeatable(monkeypatch):
    patch_sources(monkeypatch, all_sources())
    first = graph.run_plan_check(plan(start=time(13), end=time(15)), now=NOW)
    again = graph.run_plan_check(plan(start=time(13), end=time(15)), now=NOW)
    assert first == again                                   # same inputs, same report
    assert [c["id"] for c in first["checks"]] == ["weather", "transit", "traffic", "flood", "air", "trains"]


def test_a_source_that_raises_becomes_unavailable_not_a_crash(monkeypatch):
    patch_sources(monkeypatch, all_sources())
    monkeypatch.setattr(sources, "fetch_weather",
                        lambda: sources._safe("The weather forecast", lambda: 1 / 0))
    report = graph.run_plan_check(plan(), now=NOW)
    assert report["overall"]["level"] == "incomplete"
    assert report["checks"][0]["status"] == "unavailable"
    assert "division" not in str(report)                    # no internal error text leaks


# ----------------------------------------------------------------------------- the route

@pytest.fixture()
def client(monkeypatch):
    patch_sources(monkeypatch, all_sources())
    monkeypatch.setattr(plan_api, "run_plan_check", lambda p: graph.run_plan_check(p, now=NOW))
    app = FastAPI()
    app.include_router(plan_api.router)
    return TestClient(app)


BODY = {"area": "Tampines", "date": "2026-12-03", "start": "13:00", "end": "15:00"}


def test_route_returns_a_report(client):
    reply = client.post("/api/plan-check/check", json=BODY)
    assert reply.status_code == 200
    assert reply.json()["overall"]["level"] == "watch"


def test_route_refuses_bad_input(client):
    assert client.post("/api/plan-check/check", json={**BODY, "area": "Atlantis"}).status_code == 422
    assert client.post("/api/plan-check/check", json={**BODY, "end": "12:00"}).status_code == 422
    assert client.post("/api/plan-check/check", json={**BODY, "notes": "hi"}).status_code == 422
    assert client.post("/api/plan-check/check", json={"area": "Tampines"}).status_code == 422


def test_route_says_so_for_past_and_far_off_events(client):
    gone = client.post("/api/plan-check/check", json={**BODY, "date": "2026-12-01"})
    assert gone.status_code == 422 and "finished" in gone.json()["detail"]
    far = client.post("/api/plan-check/check", json={**BODY, "date": "2026-12-09"})
    assert far.status_code == 200 and far.json()["outcome"] == "too_far"


def test_route_lists_the_areas(client):
    names = client.get("/api/plan-check/areas").json()["areas"]
    assert len(names) == 55 and "Tampines" in names and "North-Eastern Islands" in names


# ----------------------------------------------------------------------------- air quality source

def test_air_quality_source_asks_for_a_fresh_reading_before_using_the_held_one(monkeypatch):
    from backend.app.environment.pm25 import live_service

    calls = []

    class Snapshot:
        def to_dict(self):
            return {"regions": {"east": {"value": 9.0, "observed_at": "2026-12-02T19:00:00+08:00"}}}

    class Service:
        def refresh_if_stale(self):
            calls.append("refresh")

        def snapshot(self):
            calls.append("snapshot")
            return Snapshot()

    monkeypatch.setattr(live_service, "get_pm25_live_service", lambda: Service())
    result = sources.fetch_air_quality()
    assert result["ok"] and calls == ["refresh", "snapshot"]


def test_air_quality_source_reports_unavailable_when_nothing_is_held(monkeypatch):
    from backend.app.environment.pm25 import live_service

    class Service:
        def refresh_if_stale(self):
            pass

        def snapshot(self):
            return None

    monkeypatch.setattr(live_service, "get_pm25_live_service", lambda: Service())
    result = sources.fetch_air_quality()
    assert result == {"ok": False, "error": "No air quality reading is available."}


# ----------------------------------------------------------------------------- places

def test_area_outlines_cover_exactly_the_areas_the_check_supports():
    assert geo.known_areas() == list(areas.PLANNING_AREAS)


def test_a_known_station_is_inside_its_own_area_and_far_from_others():
    assert geo.contains("TAMPINES", 103.9453, 1.3535)            # Tampines station
    assert not geo.contains("BEDOK", 103.9453, 1.3535)
    assert not geo.contains("TAMPINES", 103.70, 1.30)            # out in Jurong
    assert geo.distance_to_edge_m("TAMPINES", 103.9453, 1.3535) > 0
    assert geo.point_in_area("TAMPINES", None, 103.94) is False


def test_stations_for_an_area_lists_inside_ones_first():
    found = geo.stations_for("TAMPINES")
    names = [s["name"] for s in found]
    assert {"Tampines", "Tampines East", "Tampines West"} <= set(names)
    assert all(s["inside"] for s in found[:3]) and found[0]["edge_m"] == 0
    tampines = next(s for s in found if s["name"] == "Tampines")
    assert {stop["code"] for stop in tampines["stops"]} == {"EW2", "DT32"}


def test_an_area_with_no_station_nearby_says_so():
    assert geo.stations_for("LIM CHU KANG") == []
    result = rules.check_transit(plan("Lim Chu Kang"), NOW, {"ok": True, "data": {
        "stations": [], "bus_stops": {"count": 12, "hubs": [], "stored_at": None}, "forecast": {},
        "forecast_date": None, "forecast_error": None, "bus_error": None}}, TRAINS_OK)
    assert "No open MRT or LRT station" in result["summary"] and "12 bus stops" in result["summary"]


def test_the_station_files_match_the_ones_the_website_uses():
    import json
    from pathlib import Path
    website = json.loads((Path(__file__).parents[1] / "frontend" / "public" / "data" / "rail-stations.geojson").read_text(encoding="utf-8"))
    assert len(geo.stations()) == len(website["features"]) == 184
    assert {s["name"] for s in geo.stations()} == {f["properties"]["name"] for f in website["features"]}


# ----------------------------------------------------------------------------- getting there

def slots(day, level):
    return [{"start": f"{day}T{h:02d}:{m:02d}:00+08:00", "level": level} for h in range(0, 24) for m in (0, 30)]


def transit(forecast=None, **over):
    data = {**TRANSIT_OK["data"], "forecast": forecast if forecast is not None else {}, **over}
    return {"ok": True, "data": data}


def test_getting_there_lists_stations_and_bus_stops_and_is_context_when_nothing_is_wrong():
    result = rules.check_transit(plan(), NOW, transit({"EW2": slots("2026-12-03", "l"), "DT32": slots("2026-12-03", "m")}), TRAINS_OK)
    assert result["status"] == "context" and result["scope"] == "forecast"
    assert "Tampines (EW2, DT32)" in result["summary"] and "213 bus stops" in result["summary"] and "Tampines Int" in result["summary"]
    assert any("moderate crowding expected" in d for d in result["details"])
    assert "Next-train times and bus arrival times are not part of this check." in result["summary"]


def test_high_crowding_expected_during_the_event_is_flagged_but_only_for_those_hours():
    busy = [{"start": "2026-12-03T12:30:00+08:00", "level": "h"}] + [s for s in slots("2026-12-03", "l") if s["start"] != "2026-12-03T12:30:00+08:00"]
    result = rules.check_transit(plan(start=time(12), end=time(14)), NOW, transit({"EW2": busy}), TRAINS_OK)
    assert result["status"] == "watch" and "High crowding is expected at Tampines" in result["summary"]
    outside = rules.check_transit(plan(start=time(15), end=time(16)), NOW, transit({"EW2": busy}), TRAINS_OK)
    assert outside["status"] == "context"                  # the busy half-hour is before the event


def test_a_crowd_forecast_for_a_different_day_is_never_used():
    result = rules.check_transit(plan(), NOW, transit({"EW2": slots("2026-12-02", "h")}, forecast_date="2026-12-02"), TRAINS_OK)
    assert result["status"] == "context" and result["scope"] == "current"
    assert "covers today only" in result["summary"] and not any("crowding expected" in d for d in result["details"])


def test_a_failed_crowd_forecast_is_stated_and_does_not_hide_the_stations():
    result = rules.check_transit(plan(), NOW, transit(forecast_error="LTA's station crowd forecast could not be fetched."), TRAINS_OK)
    assert "could not be fetched. Station crowding is not shown." in result["summary"] and "Tampines (EW2, DT32)" in result["summary"]


def test_a_listed_disruption_at_a_station_is_flagged():
    down = {"ok": True, "data": {"status": "disrupted", "fetched_at": "x", "segments": [{"line": "EWL", "stations": ["EW2", "EW3"]}]}}
    result = rules.check_transit(plan(), NOW, transit({}), down)
    assert result["status"] == "watch" and "disruption at Tampines" in result["summary"]


def test_getting_there_is_unavailable_when_the_lookup_fails_and_never_empty_handed():
    assert rules.check_transit(plan(), NOW, {"ok": False, "error": "Nearby transport could not be fetched."}, TRAINS_OK)["status"] == "unavailable"
    nobus = rules.check_transit(plan(), NOW, transit(bus_stops=None, bus_error="The stored bus stop list could not be read."), TRAINS_OK)
    assert "bus stop list could not be read" in nobus["summary"] and "213" not in nobus["summary"]


def test_a_station_just_outside_the_area_is_labelled_as_such():
    outside = {"name": "Kembangan", "at": [103.91, 1.32], "inside": False, "edge_m": 320, "stops": [{"code": "EW6", "line": "EWL"}]}
    result = rules.check_transit(plan("Bedok"), NOW, transit(stations=[outside]), TRAINS_OK)
    assert any("about 320 m outside the area" in d for d in result["details"])


# ----------------------------------------------------------------------------- traffic

def incidents(*points):
    return {"ok": True, "data": {"snapshot_at": NOW.isoformat(), "incidents": [
        {"type": "Accident", "message": message, "coordinates": {"lat": lat, "lon": lon}} for message, lat, lon in points]}}


def test_only_incidents_inside_the_area_count():
    here = ("Accident on TPE", 1.3535, 103.9453)
    elsewhere = ("Breakdown on AYE", 1.30, 103.70)
    none = rules.check_traffic(SOON_TAMPINES := plan("Tampines", day=date(2026, 12, 2), start=time(21), end=time(22)), NOW, incidents(elsewhere))
    assert none["status"] == "context" and "no traffic incident inside Tampines" in none["summary"]
    one = rules.check_traffic(SOON_TAMPINES, NOW, incidents(here, elsewhere))
    assert one["status"] == "watch" and "1 traffic incident inside Tampines" in one["summary"] and one["details"] == ["Accident on TPE"]


def test_an_incident_is_only_context_when_the_event_is_later():
    later = rules.check_traffic(plan("Tampines"), NOW, incidents(("Accident on TPE", 1.3535, 103.9453)))
    assert later["status"] == "context" and "may be cleared by then" in later["summary"]


def test_incidents_without_a_position_are_ignored_and_a_failed_source_is_unavailable():
    blank = {"ok": True, "data": {"snapshot_at": "x", "incidents": [{"type": "Roadwork", "message": "x", "coordinates": None}]}}
    assert rules.check_traffic(plan(), NOW, blank)["status"] == "context"
    assert rules.check_traffic(plan(), NOW, {"ok": False, "error": "Traffic incidents could not be fetched."})["status"] == "unavailable"


# ----------------------------------------------------------------------------- the new sources

def test_nearby_transit_source_combines_local_stations_stored_stops_and_the_live_forecast(monkeypatch):
    from types import SimpleNamespace

    from backend.app.mobility.transit import data as transit_data
    from backend.app.mobility.transit import live

    inside = SimpleNamespace(latitude=1.3535, longitude=103.9453, description="Tampines Int")
    outside = SimpleNamespace(latitude=1.30, longitude=103.70, description="Jurong Int")

    class Store:
        def get_bus_stops_in_box(self, south, north, west, east, limit):
            return [inside, outside]

        def get_stats(self):
            return {"bus_stops_fetched_range": {"max": "2026-11-29T01:05:20+08:00"}}

    monkeypatch.setattr(transit_data, "TransitDataStore", Store)
    asked = []

    def forecast(line):
        asked.append(line)
        return {"date": "2026-12-03T00:00:00+08:00", "stations": {"EW2": slots("2026-12-03", "m")}}

    monkeypatch.setattr(live, "crowd_forecast", forecast)
    result = sources.fetch_nearby_transit("TAMPINES")
    assert result["ok"]
    data = result["data"]
    assert data["bus_stops"]["count"] == 1 and data["bus_stops"]["hubs"] == ["Tampines Int"]   # the stop outside is dropped
    assert set(asked) == {"EWL", "DTL"} and data["forecast_date"] == "2026-12-03" and "EW2" in data["forecast"]


def test_nearby_transit_source_keeps_stations_when_the_forecast_or_stop_list_fails(monkeypatch):
    from backend.app.mobility.transit import data as transit_data
    from backend.app.mobility.transit import live

    class Broken:
        def __init__(self):
            raise RuntimeError("disk")

    def down(line):
        raise live.LiveDataUnavailable("no")

    monkeypatch.setattr(transit_data, "TransitDataStore", Broken)
    monkeypatch.setattr(live, "crowd_forecast", down)
    data = sources.fetch_nearby_transit("TAMPINES")["data"]
    assert data["stations"] and data["bus_stops"] is None
    assert "stored bus stop list could not be read" in data["bus_error"] and "forecast could not be fetched" in data["forecast_error"]
    assert "disk" not in str(data)


def test_traffic_source_refuses_a_fixture_and_reports_offline_mode(monkeypatch):
    monkeypatch.setenv("URBANOS_API_OFFLINE", "1")
    assert sources.fetch_traffic_incidents() == {"ok": False, "error": "Live data is switched off (offline mode)."}


def test_a_long_station_list_reads_naturally():
    many = [{"name": n, "at": [103.9, 1.3], "inside": True, "edge_m": 0, "stops": [{"code": c, "line": "EWL"}]}
            for n, c in (("Aaa", "EW1"), ("Bbb", "EW2"), ("Ccc", "EW3"), ("Ddd", "EW4"), ("Eee", "EW5"))]
    result = rules.check_transit(plan(), NOW, transit(stations=many), TRAINS_OK)
    assert "Aaa (EW1), Bbb (EW2), Ccc (EW3) and 2 more." in result["summary"]
    two = rules.check_transit(plan(), NOW, transit(stations=many[:2]), TRAINS_OK)
    assert "Aaa (EW1) and Bbb (EW2)." in two["summary"]


def test_the_sources_are_imported_before_they_run_side_by_side(monkeypatch):
    order = []
    monkeypatch.setattr(sources, "preload", lambda: order.append("preload"))
    for name, key in (("fetch_weather", "weather"), ("fetch_air_quality", "air"), ("fetch_flood_alerts", "flood"),
                      ("fetch_train_status", "trains"), ("fetch_traffic_incidents", "traffic")):
        monkeypatch.setattr(sources, name, lambda key=key: order.append(key) or all_sources()[key])
    monkeypatch.setattr(sources, "fetch_nearby_transit", lambda area: order.append("transit") or TRANSIT_OK)
    graph.run_plan_check(plan(), now=NOW)
    assert order[0] == "preload" and len(order) == 7


def test_preload_imports_without_error():
    sources.preload()
