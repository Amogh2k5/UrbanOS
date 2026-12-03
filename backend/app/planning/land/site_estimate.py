"""Price estimate for one residential (non-landed) site: ridge regression.

The model predicts how a site's price per GFA differs from the median of the
latest completed award year. Its inputs are known before a tender closes:
market momentum, how nearby earlier sites sold, position, distance to an
MRT/LRT station, plot size, plot ratio and whether it is a condominium site.
The in-progress year is not used.

It is fitted on request (about 200 rows). The typical error returned with each
estimate is measured by refitting for each past year on earlier years only. In
that kind of test it has performed about the same as a simple nearby-sales
rule, not clearly better. Station distance uses today's network, which flatters
the results for older sales.
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler

from backend.app.planning.land.processing import (
    PRICE_FORECAST_DEVELOPMENT_CODE, _finite_positive,
)

STATIONS_FILE = Path(__file__).resolve().parents[2] / "plancheck/data/rail_stations.json"
NEIGHBOURS = 8
MIN_EARLIER_YEARS = 3
MIN_TRAINING_SITES = 20
FIRST_TEST_YEAR = 2010
FAR_COMPARABLE_KM = 3.0


class EstimateUnavailable(ValueError):
    """There is not enough sales history to estimate anything."""


def _stations() -> np.ndarray:
    data = json.loads(STATIONS_FILE.read_text(encoding="utf-8"))
    return np.array([s["at"] for s in data["stations"]])


def _eligible(records: List[Dict[str, Any]], current_year: int) -> List[Dict[str, Any]]:
    sites = []
    for rec in records:
        year = rec.get("award_year")
        if (
            str(rec.get("devt_code") or "").strip() != PRICE_FORECAST_DEVELOPMENT_CODE
            or not isinstance(year, int)
            or not 0 < year < current_year
            or not _finite_positive(rec.get("successful_price"))
            or not _finite_positive(rec.get("gfa_sqm"))
        ):
            continue
        gfa = rec["gfa_sqm"]
        gpr = rec.get("gpr")
        if not _finite_positive(gpr):
            if not _finite_positive(rec.get("site_area_sqm")):
                continue
            gpr = gfa / rec["site_area_sqm"]
        sites.append({
            **rec,
            "price": rec["successful_price"] / gfa,
            "gpr": gpr,
            "is_condo": int("condo" in str(rec.get("devt_allowed") or "").lower()),
        })
    medians = {
        year: statistics.median(s["price"] for s in sites if s["award_year"] == year)
        for year in {s["award_year"] for s in sites}
    }
    for site in sites:
        site["premium"] = math.log(site["price"] / medians[site["award_year"]])
    return sites


def _distance_km(lat: float, lon: float, site: Dict[str, Any]) -> float:
    return math.hypot((site["centroid_lon"] - lon) * 111.3, (site["centroid_lat"] - lat) * 110.6)


def _nearest(history: List[Dict[str, Any]], lat: float, lon: float) -> List[Dict[str, Any]]:
    return sorted(history, key=lambda s: _distance_km(lat, lon, s))[:NEIGHBOURS]


def _level(history: List[Dict[str, Any]], years: int) -> float:
    latest = sorted({s["award_year"] for s in history})[-years:]
    return statistics.median(s["price"] for s in history if s["award_year"] in latest)


def _features(history, stations, lat, lon, gfa, gpr, is_condo) -> List[float]:
    """Everything here comes from `history`, never from the site's own sale."""
    east = (stations[:, 0] - lon) * 111.3
    north = (stations[:, 1] - lat) * 110.6
    return [
        math.log(_level(history, 1) / _level(history, 3)),
        statistics.median(s["premium"] for s in _nearest(history, lat, lon)),
        lon,
        lat,
        math.log(float(np.hypot(east, north).min()) + 0.05),
        math.log(gfa / gpr),  # site area, derived the same way for past and new sites
        math.log(gfa),
        gpr,
        is_condo,
    ]


def _training_rows(sites: List[Dict[str, Any]], stations: np.ndarray) -> List[Dict[str, Any]]:
    rows = []
    for site in sites:
        history = [s for s in sites if s["award_year"] < site["award_year"]]
        if len({s["award_year"] for s in history}) < MIN_EARLIER_YEARS:
            continue
        level = _level(history, 1)
        rows.append({
            "year": site["award_year"],
            "price": site["price"],
            "level": level,
            "x": _features(history, stations, site["centroid_lat"], site["centroid_lon"],
                           site["gfa_sqm"], site["gpr"], site["is_condo"]),
            "y": math.log(site["price"] / level),
        })
    return rows


def _fit(rows: List[Dict[str, Any]]):
    x = np.array([r["x"] for r in rows])
    scaler = StandardScaler().fit(x)
    model = RidgeCV(alphas=np.logspace(-2, 2, 25)).fit(
        scaler.transform(x), [r["y"] for r in rows])
    return lambda new: model.predict(scaler.transform(np.array(new)))


def _past_accuracy(rows: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    errors: List[float] = []
    years: List[int] = []
    for year in sorted({r["year"] for r in rows if r["year"] >= FIRST_TEST_YEAR}):
        train = [r for r in rows if r["year"] < year]
        test = [r for r in rows if r["year"] == year]
        if len(train) < MIN_TRAINING_SITES:
            continue
        for row, ratio in zip(test, _fit(train)([r["x"] for r in test])):
            predicted = row["level"] * math.exp(ratio)
            errors.append(abs(predicted - row["price"]) / row["price"] * 100)
            years.append(year)
    if not errors:
        return None
    return {
        "median_error_pct": round(statistics.median(errors), 1),
        "mean_error_pct": round(statistics.mean(errors), 1),
        "sites_tested": len(errors),
        "first_year": min(years),
        "last_year": max(years),
    }


def estimate_site(
    records: List[Dict[str, Any]],
    lat: float,
    lon: float,
    current_year: int,
    gfa: float,
    gpr: float,
    is_condo: bool,
) -> Dict[str, Any]:
    sites = _eligible(records, current_year)
    stations = _stations()
    rows = _training_rows(sites, stations)
    if len(rows) < MIN_TRAINING_SITES:
        raise EstimateUnavailable("Not enough past sales to fit the price model.")

    level = _level(sites, 1)
    features = _features(sites, stations, lat, lon, gfa, gpr, int(is_condo))
    price = level * math.exp(float(_fit(rows)([features])[0]))

    comparables = [
        {
            "location": s.get("location"),
            "planning_area": s.get("planning_area"),
            "award_year": s["award_year"],
            "distance_km": round(_distance_km(lat, lon, s), 2),
            "price_per_gfa": round(s["price"], 2),
            "vs_market_pct": round((math.exp(s["premium"]) - 1) * 100, 1),
        }
        for s in _nearest(sites, lat, lon)
    ]
    warnings = []
    farthest = max(c["distance_km"] for c in comparables)
    if farthest > FAR_COMPARABLE_KM:
        warnings.append(
            f"Some nearby sales are {farthest:.1f} km away, so this estimate is weaker here."
        )
    for label, value, key in (("floor area", gfa, "gfa_sqm"), ("plot ratio", gpr, "gpr")):
        seen = [s[key] for s in sites]
        if not min(seen) <= value <= max(seen):
            warnings.append(
                f"This {label} is outside the range of past sales, so the estimate is unreliable."
            )
    return {
        "development_code": PRICE_FORECAST_DEVELOPMENT_CODE,
        "method": "ridge_regression",
        "price_per_gfa": round(price, 2),
        "gfa": gfa,
        "total_price": round(price * gfa, 0),
        "market_year": max(s["award_year"] for s in sites),
        "market_median_per_gfa": round(level, 2),
        "training_sites": len(rows),
        "accuracy": _past_accuracy(rows),
        "comparables": comparables,
        "warnings": warnings,
    }
