"""Live transit adapters: parsing, caching and honest failure. No network."""
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.mobility.transit import live


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    live.clear_cache()
    monkeypatch.delenv("URBANOS_API_OFFLINE", raising=False)
    monkeypatch.setenv("LTA_API_KEY", "test-key")
    yield
    live.clear_cache()


@pytest.fixture()
def client():
    app = FastAPI()
    app.include_router(live.router)
    return TestClient(app)


def _stop(code, name, road, lat, lon):
    return SimpleNamespace(bus_stop_code=code, description=name, road_name=road,
                           latitude=lat, longitude=lon)


STOPS = [
    _stop("75009", "Tampines Int", "Tampines Ctrl 1", 1.3540, 103.9430),
    _stop("76059", "Opp Our Tampines Hub", "Tampines Ave 5", 1.3545, 103.9400),
    _stop("83139", "Opp Far Away", "Bedok Rd", 1.3180, 103.9050),
]

BUS_PAYLOAD = {"Services": [
    {"ServiceNo": "293", "Operator": "SBST", "NextBus": {"EstimatedArrival": ""}},
    {"ServiceNo": "10", "Operator": "SBST",
     "NextBus": {"EstimatedArrival": "2026-12-01T14:09:00+08:00", "Load": "SEA", "Type": "DD",
                 "Feature": "WAB", "Monitored": 1, "Latitude": "1.35", "Longitude": "103.94"},
     "NextBus2": {"EstimatedArrival": "2026-12-01T14:22:00+08:00", "Load": "??", "Type": "",
                  "Feature": "", "Monitored": 0, "Latitude": "0.0", "Longitude": "0.0"},
     "NextBus3": {"EstimatedArrival": ""}},
]}


def test_bus_arrivals_keep_only_what_lta_sent():
    services = live.parse_bus_arrivals(BUS_PAYLOAD)

    assert [s["service_no"] for s in services] == ["10", "293"]
    first, second = services[0]["buses"]
    assert first["tracked"] and first["latitude"] == 1.35 and first["wheelchair"]
    # Unknown codes and 0,0 positions become None, never a guess.
    assert second["load"] is None and second["type"] is None
    assert second["latitude"] is None and second["longitude"] is None
    assert services[1]["buses"] == []


@pytest.mark.parametrize("raw,expected", [(1, "normal"), (2, "disrupted"), (None, "unknown"), (7, "unknown")])
def test_train_status_is_never_assumed_normal(raw, expected):
    parsed = live.parse_train_alerts({"value": {"Status": raw, "AffectedSegments": [], "Message": []}})
    assert parsed["status"] == expected


def test_train_segments_are_split_into_station_codes():
    parsed = live.parse_train_alerts({"value": {
        "Status": 2,
        "AffectedSegments": [{"Line": "NEL", "Direction": "Punggol", "Stations": "NE3, NE4,NE5"}],
        "Message": [{"Content": "Delay", "CreatedDate": "2026-12-01 10:00:00"}],
    }})
    assert parsed["segments"][0]["stations"] == ["NE3", "NE4", "NE5"]
    assert parsed["messages"][0]["content"] == "Delay"


def test_unexpected_alert_payload_is_unavailable():
    with pytest.raises(live.LiveDataUnavailable):
        live.parse_train_alerts({"value": []})


def test_stop_search_and_neighbours(monkeypatch):
    monkeypatch.setattr(live, "_stored_stops", lambda: STOPS)

    assert [s["code"] for s in live.search_stops("tampines")] == ["75009", "76059"]
    assert live.search_stops("760")[0]["code"] == "76059"
    here, nearby = live.stop_with_neighbours("75009")
    assert here["name"] == "Tampines Int"
    assert [s["code"] for s in nearby] == ["76059"]  # the far stop is excluded
    assert live.stop_with_neighbours("00000") == (None, [])


def test_bus_endpoint_caches_and_validates(monkeypatch, client):
    calls = []
    monkeypatch.setattr(live, "_request", lambda path, params=None: calls.append(path) or BUS_PAYLOAD)
    monkeypatch.setattr(live, "_stored_stops", lambda: STOPS)

    first = client.get("/api/mobility/transit/live/bus-arrivals", params={"stop": "75009"})
    again = client.get("/api/mobility/transit/live/bus-arrivals", params={"stop": "75009"})

    assert first.status_code == 200 and again.status_code == 200
    assert first.json()["stop"]["name"] == "Tampines Int"
    assert calls == ["v3/BusArrival"]
    assert client.get("/api/mobility/transit/live/bus-arrivals", params={"stop": "abc"}).status_code == 422
    assert client.get("/api/mobility/transit/live/crowd", params={"line": "XYZ"}).status_code == 400


def test_upstream_failure_is_503_without_the_key_and_is_not_cached(monkeypatch, client):
    def boom(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(live.httpx, "get", boom)
    response = client.get("/api/mobility/transit/live/train-alerts")
    assert response.status_code == 503
    assert "test-key" not in response.text

    monkeypatch.setattr(live, "_request", lambda path, params=None: {"value": {"Status": 1}})
    assert client.get("/api/mobility/transit/live/train-alerts").json()["status"] == "normal"


def test_offline_mode_makes_no_request(monkeypatch, client):
    monkeypatch.setenv("URBANOS_API_OFFLINE", "1")
    monkeypatch.setattr(live.httpx, "get", lambda *a, **k: pytest.fail("network used"))
    assert client.get("/api/mobility/transit/live/lifts").status_code == 503


def test_east_west_line_includes_the_airport_branch(monkeypatch):
    def fake(path, params=None):
        code = "EW1" if params["TrainLine"] == "EWL" else "CG1"
        return {"value": [{"Station": code, "CrowdLevel": "l",
                           "StartTime": "2026-12-01T22:00:00+08:00", "EndTime": "2026-12-01T22:10:00+08:00"}]}

    monkeypatch.setattr(live, "_request", fake)
    assert set(live.station_crowd("EWL")["stations"]) == {"EW1", "CG1"}


def test_failed_branch_is_reported_not_hidden(monkeypatch):
    def fake(path, params=None):
        if params["TrainLine"] == "CGL":
            raise live.LiveDataUnavailable("no")
        return {"value": [{"Station": "EW1", "CrowdLevel": "m"}]}

    monkeypatch.setattr(live, "_request", fake)
    result = live.station_crowd("EWL")
    assert result["stations"] == {"EW1": "m"} and result["warnings"]


# ---------------------------------------------------------------- stops in a map box

def test_store_finds_only_stops_inside_the_box(tmp_path):
    from pathlib import Path
    from backend.app.mobility.transit.data import StoredBusStop, TransitDataStore

    store = TransitDataStore(db_path=Path(tmp_path) / "t.db")
    def stop(code, lat, lon):
        return StoredBusStop(bus_stop_code=code, road_name="Road", description=f"Stop {code}",
                             latitude=lat, longitude=lon, source="t", fetched_at="x", created_at="x")
    store.upsert_bus_stops([stop("00001", 1.35, 103.94), stop("00002", 1.36, 103.95), stop("00003", 1.20, 103.70)])

    inside = store.get_bus_stops_in_box(1.34, 1.37, 103.93, 103.96)
    assert [s.bus_stop_code for s in inside] == ["00001", "00002"]
    assert [s.bus_stop_code for s in store.get_bus_stops_in_box(1.34, 1.37, 103.93, 103.96, limit=1)] == ["00001"]
    assert store.get_bus_stops_in_box(1.0, 1.1, 103.0, 103.1) == []


def test_stops_in_view_endpoint(monkeypatch, client):
    seen = {}

    class FakeStore:
        def get_bus_stops_in_box(self, south, north, west, east, limit):
            seen["box"], seen["limit"] = (south, north, west, east), limit
            return [_stop(f"{i:05d}", "Stop", "Rd", 1.35, 103.94) for i in range(limit)]

    monkeypatch.setattr(live, "TransitDataStore", FakeStore)
    reply = client.get("/api/mobility/transit/live/stops-in-view",
                       params={"west": 103.93, "south": 1.34, "east": 103.96, "north": 1.36})
    body = reply.json()
    assert reply.status_code == 200
    assert seen["box"] == (1.34, 1.36, 103.93, 103.96)
    assert body["truncated"] is True and len(body["stops"]) == live.MAX_STOPS_IN_VIEW
    assert set(body["stops"][0]) == {"code", "name", "road", "latitude", "longitude"}


def test_stops_in_view_rejects_bad_boxes(client):
    base = {"west": 103.93, "south": 1.34, "east": 103.96, "north": 1.36}
    url = "/api/mobility/transit/live/stops-in-view"
    assert client.get(url, params={**base, "east": 103.90}).status_code == 400   # backwards
    assert client.get(url, params={**base, "north": 9.0}).status_code == 422     # outside Singapore
    assert client.get(url, params={"west": 103.93}).status_code == 422           # missing sides


def test_stops_in_view_reports_an_unreadable_list(monkeypatch, client):
    class Broken:
        def get_bus_stops_in_box(self, *args, **kwargs):
            raise RuntimeError("disk")

    monkeypatch.setattr(live, "TransitDataStore", Broken)
    reply = client.get("/api/mobility/transit/live/stops-in-view",
                       params={"west": 103.93, "south": 1.34, "east": 103.96, "north": 1.36})
    assert reply.status_code == 503 and "disk" not in reply.text
