"""Current road speeds for ``/api/mobility/roads/speed-context``.

A full LTA speed-band snapshot is hundreds of paged requests (about 145s when
measured), so no request waits for it:

* if a recent live summary is cached, it is returned;
* otherwise the caller gets the best readings already available (an older live
  summary, else the saved CSV) and one background refresh is started;
* the response says how old the readings are and what the refresh is doing.

Nothing is fetched until a caller asks. ``get_speed_context`` reads the CSV on
first use, so async callers must run it in a worker thread.

No forecast is returned. In a backtest against later real readings (21 windows,
Aug-Sep 2026) the production XGBoost model's mean absolute error was
8.7-12.5 km/h, against 0.2-4.8 km/h for assuming no change.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import pandas as pd

from backend.app.mobility.traffic import data as traffic_data
from backend.app.mobility.traffic.api import TrafficSpeedBandsV2ApiClient
from backend.app.mobility.traffic.predictor import (
    FORECAST_WITHHELD_REASON,
    MAX_PLAUSIBLE_KMH,
)

log = logging.getLogger(__name__)

SG = timezone(timedelta(hours=8))

#: Readings older than this must not be presented as live.
LIVE_MAX_AGE = timedelta(minutes=15)
#: A live summary older than this triggers a refresh.
REFRESH_AFTER = timedelta(minutes=10)
#: Minimum wait before retrying a failed refresh.
RETRY_AFTER_S = 300.0
ROADS_RETURNED = 50
#: Roads with fewer speed readings than this are not ranked: one or two short
#: links say little about a road.
MIN_SEGMENTS_RANKED = 10

_state_lock = threading.Lock()
_saved_lock = threading.Lock()
_live: Optional[Dict[str, Any]] = None
_saved: Optional[Tuple[Tuple, Dict[str, Any]]] = None
_refreshing = False
_refresh_error: Optional[str] = None
_failed_at = 0.0


def _summarise(readings: pd.DataFrame, observed_at: str, source: str) -> Dict[str, Any]:
    """Average speed per road, slowest first.

    ``readings`` has one row per road link: ``road_name``, ``speed_midpoint``.
    """
    speeds = pd.to_numeric(readings["speed_midpoint"], errors="coerce")
    usable = speeds.between(0, MAX_PLAUSIBLE_KMH)
    named = readings["road_name"].fillna("").astype(str).str.strip()
    keep = usable & ~named.isin(["", "nan"])
    if not keep.any():
        raise ValueError("No usable speed readings")

    grouped = (
        pd.DataFrame({"road": named[keep], "speed": speeds[keep]})
        .groupby("road")["speed"]
        .agg(["mean", "count"])
        .reset_index()
    )
    grouped = grouped[grouped["count"] >= MIN_SEGMENTS_RANKED].sort_values(
        ["mean", "count", "road"], ascending=[True, False, True]
    )
    return {
        "observed_at": observed_at,
        "source": source,
        "roads": [
            {
                "road": row.road,
                "avg_current_speed": round(float(row.mean_speed), 1),
                "segment_count": int(row.segments),
            }
            for row in grouped.rename(columns={"mean": "mean_speed", "count": "segments"})
            .head(ROADS_RETURNED)
            .itertuples(index=False)
        ],
        "total_roads": int(len(grouped)),
        "min_segments": MIN_SEGMENTS_RANKED,
        "excluded_segments": int((~keep).sum()),
    }


def _fetch_live() -> Dict[str, Any]:
    snapshot = TrafficSpeedBandsV2ApiClient().fetch_all_pages()
    if not snapshot.is_live or not snapshot.segments:
        raise ValueError("LTA returned no live speed readings")
    readings = pd.DataFrame(
        [(s.road_name, s.speed_midpoint) for s in snapshot.segments],
        columns=["road_name", "speed_midpoint"],
    )
    return _summarise(readings, snapshot.snapshot_at, "live_lta")


def _file_version(path: Path) -> Tuple[str, int, int]:
    try:
        stat = path.stat()
    except OSError:
        return str(path), 0, 0
    return str(path), stat.st_mtime_ns, stat.st_size


def _load_saved() -> Dict[str, Any]:
    """Summary of the saved CSV, reused until the file changes."""
    global _saved
    with _saved_lock:
        path = traffic_data._DEFAULT_CSV_PATH
        key = _file_version(path)
        if _saved is None or _saved[0] != key:
            store = traffic_data.TrafficObservationCSVStore(path)
            observed_at, readings = store.get_latest_history_frame(limit_per_link=1)
            if observed_at is None:
                raise ValueError("No saved traffic readings")
            _saved = (key, _summarise(readings, observed_at, "saved_csv"))
        return _saved[1]


def _live_disabled_reason() -> Optional[str]:
    if os.getenv("URBANOS_API_OFFLINE", "0") == "1":
        return "Live fetching is off (offline mode)."
    if not os.getenv("LTA_API_KEY"):
        return "Live fetching is off: LTA_API_KEY is not configured."
    return None


def _refresh() -> None:
    global _live, _refreshing, _refresh_error, _failed_at
    try:
        result = _fetch_live()
    except Exception as exc:  # noqa: BLE001 - reported to callers below
        log.exception("Live road speed refresh failed")
        with _state_lock:
            # The type only: upstream messages can carry request details.
            _refresh_error = f"Live fetch failed ({type(exc).__name__})."
            _failed_at = time.monotonic()
            _refreshing = False
    else:
        with _state_lock:
            _live, _refresh_error, _refreshing = result, None, False


def _start_refresh() -> None:
    threading.Thread(target=_refresh, name="urbanos-road-speeds", daemon=True).start()


def _age(summary: Dict[str, Any]) -> timedelta:
    observed = datetime.fromisoformat(summary["observed_at"])
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=SG)
    return datetime.now(SG) - observed


def get_speed_context() -> Dict[str, Any]:
    """Return the best available speeds, refreshing in the background if old."""
    global _refreshing
    disabled = _live_disabled_reason()
    with _state_lock:
        live = _live
        should_start = (
            disabled is None
            and not _refreshing
            and (live is None or _age(live) > REFRESH_AFTER)
            and (_refresh_error is None or time.monotonic() - _failed_at >= RETRY_AFTER_S)
        )
        if should_start:
            _refreshing = True
    if should_start:
        _start_refresh()

    summary = live
    if summary is None:
        try:
            summary = _load_saved()
        except ValueError:
            log.warning("No saved traffic readings to show")

    with _state_lock:
        refreshing, error = _refreshing, disabled or _refresh_error
    if summary is None:
        summary = {
            "observed_at": None, "source": None, "roads": [],
            "total_roads": 0, "excluded_segments": 0,
            "min_segments": MIN_SEGMENTS_RANKED,
        }
    return {
        **summary,
        "timestamp": datetime.now(SG).isoformat(),
        "is_stale": summary["observed_at"] is None or _age(summary) > LIVE_MAX_AGE,
        "refreshing": refreshing,
        "refresh_error": error,
        "forecast_available": False,
        "forecast_unavailable_reason": FORECAST_WITHHELD_REASON,
    }


def reset_cache() -> None:
    """Test hook."""
    global _live, _saved, _refreshing, _refresh_error, _failed_at
    with _state_lock:
        _live, _refreshing, _refresh_error, _failed_at = None, False, None, 0.0
    with _saved_lock:
        _saved = None
