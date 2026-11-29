"""Road speed context: history lookup, ranking, freshness and non-blocking routes."""
from __future__ import annotations

import asyncio
import inspect
import threading
from dataclasses import asdict
from datetime import datetime, timedelta
from unittest.mock import patch

import pandas as pd
import pytest

from backend.app.mobility.roads import api, speed_context
from backend.app.mobility.traffic.data import TrafficObservationCSVStore


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """No test reaches LTA or reads the real traffic CSV."""
    speed_context.reset_cache()
    monkeypatch.setenv("LTA_API_KEY", "test-key")
    monkeypatch.delenv("URBANOS_API_OFFLINE", raising=False)
    monkeypatch.setattr(speed_context.traffic_data, "_DEFAULT_CSV_PATH", tmp_path / "saved.csv")
    yield
    speed_context.reset_cache()


@pytest.fixture
def refreshes():
    """Record refresh starts without running them."""
    with patch.object(speed_context, "_start_refresh") as start:
        yield start


def _readings(*rows):
    return pd.DataFrame(rows, columns=["road_name", "speed_midpoint"])


def _live(minutes_old: float = 0.0):
    observed = datetime.now(speed_context.SG) - timedelta(minutes=minutes_old)
    rows = [("A ROAD", 30.0)] * speed_context.MIN_SEGMENTS_RANKED
    return speed_context._summarise(_readings(*rows), observed.isoformat(), "live_lta")


def _write_csv(path):
    """Three links with uneven history; one is missing from the latest snapshot."""
    rows = []
    for link, steps in (("20", range(9)), ("100", range(4, 9)), ("3", range(5))):
        for step in steps:
            rows.append({
                "observed_at": f"2026-09-24T03:{step * 5:02d}:00+08:00",
                "link_id": link,
                "road_name": None if link == "100" else f"ROAD {link}",
                "road_category": 2,
                "speed_band": 3,
                "minimum_speed": None if step % 2 else 20,
                "maximum_speed": 29,
                "speed_midpoint": 20 + step,
                "start_latitude": 1.3, "start_longitude": 103.8,
                "end_latitude": 1.31, "end_longitude": None if step % 3 == 0 else 103.81,
                "zone_id": None if link == "100" else "Z1",
                "zone_name": None if link == "100" else "Zone 1",
            })
    pd.DataFrame(rows).to_csv(path, index=False)


def test_history_frame_matches_the_object_based_lookup(tmp_path):
    path = tmp_path / "obs.csv"
    _write_csv(path)
    store = TrafficObservationCSVStore(path)

    snapshot = store.get_latest_snapshot(limit=1000)
    history = store.get_link_history([o.link_id for o in snapshot], limit_per_link=7)
    expected = pd.DataFrame([asdict(o) for o in history]).drop(columns="created_at")

    latest_ts, frame = store.get_latest_history_frame(limit_per_link=7)

    assert latest_ts == snapshot[0].observed_at
    assert set(frame["link_id"]) == {"20", "100"}
    pd.testing.assert_frame_equal(frame[expected.columns], expected)


def test_history_frame_with_no_data(tmp_path):
    store = TrafficObservationCSVStore(tmp_path / "missing.csv")
    latest_ts, frame = store.get_latest_history_frame()
    assert latest_ts is None and frame.empty


def test_roads_are_ranked_slowest_first_and_open_ended_bands_are_left_out(monkeypatch):
    monkeypatch.setattr(speed_context, "MIN_SEGMENTS_RANKED", 1)
    summary = speed_context._summarise(_readings(
        ("FAST", 80.0), ("SLOW", 10.0), ("SLOW", 20.0), ("SLOW", 534.5),
        ("MIDDLE", 40.0), (None, 5.0), ("EMPTY", None),
    ), "2026-09-24T03:28:23+08:00", "saved_csv")

    assert [r["road"] for r in summary["roads"]] == ["SLOW", "MIDDLE", "FAST"]
    assert summary["roads"][0] == {"road": "SLOW", "avg_current_speed": 15.0, "segment_count": 2}
    assert summary["total_roads"] == 3
    assert summary["excluded_segments"] == 3


def test_short_roads_are_not_ranked_and_ties_favour_more_readings():
    rows = [("SHORT", 1.0)] * 9 + [("TIE SMALL", 20.0)] * 10 + [("TIE LARGE", 20.0)] * 12
    summary = speed_context._summarise(_readings(*rows), "2026-09-24T03:28:23+08:00", "saved_csv")
    assert [r["road"] for r in summary["roads"]] == ["TIE LARGE", "TIE SMALL"]


def test_ranking_happens_before_the_list_is_cut(monkeypatch):
    monkeypatch.setattr(speed_context, "MIN_SEGMENTS_RANKED", 1)
    rows = [(f"ROAD {i:03d}", 100.0 - i) for i in range(80)]
    summary = speed_context._summarise(_readings(*rows), "2026-09-24T03:28:23+08:00", "saved_csv")
    assert len(summary["roads"]) == speed_context.ROADS_RETURNED
    assert summary["roads"][0]["road"] == "ROAD 079"


def test_first_request_serves_saved_readings_and_starts_one_refresh(refreshes, monkeypatch):
    monkeypatch.setattr(speed_context, "MIN_SEGMENTS_RANKED", 1)
    _write_csv(speed_context.traffic_data._DEFAULT_CSV_PATH)

    first = speed_context.get_speed_context()
    second = speed_context.get_speed_context()

    assert first["source"] == "saved_csv" and first["is_stale"] is True
    assert first["refreshing"] is True and second["refreshing"] is True
    assert first["forecast_available"] is False
    assert "avg_predicted_speed" not in first["roads"][0]
    refreshes.assert_called_once()


def test_successful_refresh_is_served_as_live(refreshes):
    speed_context.get_speed_context()
    with patch.object(speed_context, "_fetch_live", return_value=_live()):
        speed_context._refresh()

    result = speed_context.get_speed_context()
    assert (result["source"], result["is_stale"], result["refreshing"]) == ("live_lta", False, False)
    refreshes.assert_called_once()


def test_old_live_readings_are_flagged_and_refreshed(refreshes):
    speed_context.get_speed_context()
    with patch.object(speed_context, "_fetch_live", return_value=_live(minutes_old=30)):
        speed_context._refresh()

    result = speed_context.get_speed_context()
    assert result["is_stale"] is True and result["refreshing"] is True
    assert refreshes.call_count == 2


def test_failed_refresh_is_reported_and_not_retried_at_once(refreshes):
    _write_csv(speed_context.traffic_data._DEFAULT_CSV_PATH)
    speed_context.get_speed_context()
    with patch.object(speed_context, "_fetch_live", side_effect=TimeoutError("secret url")):
        speed_context._refresh()

    result = speed_context.get_speed_context()
    assert result["refresh_error"] == "Live fetch failed (TimeoutError)."
    assert result["source"] == "saved_csv" and result["refreshing"] is False
    refreshes.assert_called_once()

    with patch.object(speed_context, "RETRY_AFTER_S", 0.0):
        assert speed_context.get_speed_context()["refreshing"] is True


@pytest.mark.parametrize("name, value", [("URBANOS_API_OFFLINE", "1"), ("LTA_API_KEY", "")])
def test_disabled_live_fetch_is_explained(monkeypatch, refreshes, name, value):
    monkeypatch.setenv(name, value)
    result = speed_context.get_speed_context()
    assert result["refresh_error"].startswith("Live fetching is off")
    assert result["roads"] == [] and result["is_stale"] is True
    refreshes.assert_not_called()


@pytest.mark.parametrize("handler", [
    api.get_road_works, api.get_road_work, api.get_road_openings, api.get_road_opening,
    api.get_taxi_stands, api.get_taxi_stand, api.get_road_events, api.get_map_data,
])
def test_handlers_with_blocking_clients_are_not_coroutines(handler):
    # FastAPI runs plain functions in a thread pool.
    assert not inspect.iscoroutinefunction(handler)


@pytest.mark.asyncio
async def test_speed_context_route_does_not_block_the_event_loop():
    release = threading.Event()

    def blocked():
        # Only the event loop sets this; a blocking route would time out here.
        assert release.wait(timeout=5), "event loop was blocked"
        return {"ok": True}

    with patch.object(speed_context, "get_speed_context", side_effect=blocked):
        task = asyncio.create_task(api.get_road_speed_context())
        await asyncio.sleep(0.05)
        release.set()
        assert await task == {"ok": True}
