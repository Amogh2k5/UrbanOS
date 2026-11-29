"""Fetch missing or old data when somebody asks for it.

Nothing runs at start-up. Each refresh is single-flight, waits before retrying,
reports why it did not succeed, and is switched off by
``URBANOS_BACKGROUND_SERVICES=0`` (the test session) or
``URBANOS_API_OFFLINE=1``.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

log = logging.getLogger(__name__)

SG = timezone(timedelta(hours=8))

#: Hourly PM2.5 history the forecast features look back over.
PM25_HISTORY_HOURS = 72
#: Hours of that window which must be present before a forecast is made.
PM25_MIN_HISTORY_HOURS = 66


def refresh_enabled() -> bool:
    return (os.getenv("URBANOS_BACKGROUND_SERVICES", "1") != "0"
            and os.getenv("URBANOS_API_OFFLINE", "0") != "1")


class Refresher:
    """Run ``job`` at most once at a time, and not again within ``cooldown_s``."""

    def __init__(self, name: str, job: Callable[..., None], cooldown_s: float = 600.0):
        self.name = name
        self.job = job
        self.cooldown_s = cooldown_s
        self.running = False
        self.error: Optional[str] = None
        self._lock = threading.Lock()
        self._guard = threading.Lock()
        self._last_attempt: Optional[float] = None

    def run(self, *args: Any) -> None:
        """Run now, waiting for any run already in progress."""
        if not refresh_enabled():
            return
        with self._lock:
            if (self._last_attempt is not None
                    and time.monotonic() - self._last_attempt < self.cooldown_s):
                return
            self.running = True
            try:
                self.job(*args)
                self.error = None
            except Exception as exc:  # noqa: BLE001 - reported to callers
                log.exception("%s refresh failed", self.name)
                self.error = f"{self.name} fetch failed ({type(exc).__name__})."
            finally:
                self._last_attempt = time.monotonic()
                self.running = False

    def start(self, *args: Any) -> bool:
        """Run in the background. True while a run is in progress or just began."""
        if not refresh_enabled():
            return False
        with self._guard:
            if self.running:
                return True
            if (self._last_attempt is not None
                    and time.monotonic() - self._last_attempt < self.cooldown_s):
                return False
            self.running = True
        threading.Thread(target=self.run, args=args, daemon=True,
                         name=f"urbanos-refresh-{self.name}").start()
        return True


# ------------------------------------------------------------------ PM2.5

def pm25_history_hours(store: Any, now: Optional[datetime] = None) -> int:
    """Distinct hours with readings in the window the forecast looks back over."""
    now = now or datetime.now(SG)
    since = now - timedelta(hours=PM25_HISTORY_HOURS)
    hours = set()
    frame = store.to_long_dataframe(["north", "south", "east", "west", "central"])
    for value in frame["observed_at"].unique() if not frame.empty else []:
        observed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        if hasattr(value, "to_pydatetime"):
            observed = value.to_pydatetime()
        if observed.tzinfo is None:
            observed = observed.replace(tzinfo=SG)
        if since < observed <= now:
            hours.add(observed.replace(minute=0, second=0, microsecond=0))
    return len(hours)


def _backfill_pm25(store: Any, days: int = 4) -> None:
    """Store every hourly reading NEA has for today and the previous ``days``."""
    from backend.app.environment.pm25.api import Pm25ApiClient
    from backend.app.environment.pm25.data import live_snapshot_to_observations

    client = Pm25ApiClient(offline=False, allow_fallback_fixture=False)
    today = datetime.now(SG).date()
    failures = []
    for back in range(days, -1, -1):
        day = (today - timedelta(days=back)).isoformat()
        try:
            payload, is_live = client._get_payload(day)
            observations = []
            for item in (payload.get("data") or {}).get("items") or []:
                snapshot = client._normalize({"data": {"items": [item]}}, is_live=is_live)
                observations.extend(live_snapshot_to_observations(
                    snapshot, created_at=datetime.now(SG).isoformat()))
            if observations:
                store.upsert_observations(observations)
        except Exception as exc:  # noqa: BLE001 - keep the other days
            log.warning("PM2.5 backfill for %s failed: %s", day, exc)
            failures.append(exc)
        time.sleep(1.5)  # data.gov.sg rate-limits bursts
    if failures:
        raise failures[-1]


def _collect_weather(collector: Any) -> None:
    """Store the latest forecast plus the previous two days' issues."""
    today = datetime.now(SG).date()
    errors = []
    for day in ((today - timedelta(days=2)).isoformat(),
                (today - timedelta(days=1)).isoformat(), None):
        errors = collector.collect_once(date=day).errors
        time.sleep(0.5)
    if errors:  # the latest forecast is the one that matters
        raise RuntimeError("; ".join(errors))


pm25_history = Refresher("PM2.5 history", _backfill_pm25)
weather_forecast = Refresher("Weather forecast", _collect_weather, cooldown_s=1800.0)


def _collect_bus_reference() -> None:
    from backend.app.mobility.transit.data import collect_transit_reference_once

    result = collect_transit_reference_once()
    if result.errors:
        raise RuntimeError("; ".join(result.errors))


bus_reference = Refresher("Bus reference data", _collect_bus_reference, cooldown_s=900.0)
