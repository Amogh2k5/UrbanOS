"""On-demand data refresh: off in tests, single-flight, cooled down, reported."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta

import pandas as pd

from backend.app import data_refresh
from backend.app.data_refresh import Refresher


def test_refresh_is_off_in_the_test_session():
    calls = []
    refresher = Refresher("x", lambda: calls.append(1))
    refresher.run()
    assert refresher.start() is False
    assert calls == []


def test_run_waits_out_the_cooldown(monkeypatch):
    monkeypatch.setattr(data_refresh, "refresh_enabled", lambda: True)
    calls = []
    refresher = Refresher("x", lambda: calls.append(1), cooldown_s=600)
    refresher.run()
    refresher.run()
    assert calls == [1]


def test_failure_is_reported_without_upstream_details(monkeypatch):
    monkeypatch.setattr(data_refresh, "refresh_enabled", lambda: True)

    def fail():
        raise TimeoutError("https://example.invalid/?key=secret")

    refresher = Refresher("Bus reference data", fail)
    refresher.run()
    assert refresher.error == "Bus reference data fetch failed (TimeoutError)."
    assert refresher.running is False


def test_only_one_background_run_at_a_time(monkeypatch):
    monkeypatch.setattr(data_refresh, "refresh_enabled", lambda: True)
    release, started, calls = threading.Event(), threading.Event(), []

    def job():
        calls.append(1)
        started.set()
        release.wait(timeout=5)

    refresher = Refresher("x", job)
    assert refresher.start() is True
    assert started.wait(timeout=5)
    assert refresher.start() is True
    release.set()
    assert calls == [1]


def test_history_counts_distinct_recent_hours():
    now = datetime(2026, 11, 29, 12, 0, tzinfo=data_refresh.SG)
    stamps = [now - timedelta(hours=h) for h in (0, 1, 2, 100)]

    class Store:
        def to_long_dataframe(self, _regions):
            # Two regions per hour must count once.
            return pd.DataFrame({"observed_at": pd.to_datetime(stamps * 2)})

    assert data_refresh.pm25_history_hours(Store(), now=now) == 3
