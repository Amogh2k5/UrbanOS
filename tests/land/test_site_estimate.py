"""Ridge-regression site price estimate."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.planning.land import api as land_api
from backend.app.planning.land.site_estimate import EstimateUnavailable, estimate_site


def site(year, per_gfa, lat=1.30, lon=103.80, **extra):
    return {
        "devt_code": "Residential (Non-Landed)", "devt_allowed": "Condominium",
        "award_year": year, "gfa_sqm": 1000.0, "gpr": 2.0, "site_area_sqm": 500.0,
        "successful_price": per_gfa * 1000.0, "centroid_lat": lat, "centroid_lon": lon,
        "location": f"Site {year}", **extra,
    }


# One area always sells 20% above the year's median, another 20% below.
RECORDS = [
    s
    for year, market in zip(range(2012, 2024), range(1000, 13000, 1000))
    for s in (
        *[site(year, market * 1.2) for _ in range(2)],
        site(year, market, lat=1.35),
        *[site(year, market * 0.8, lat=1.44, lon=103.95) for _ in range(2)],
    )
]


def estimate(lat=1.30, lon=103.80, year=2024, records=RECORDS, gfa=1000.0, gpr=2.0):
    return estimate_site(records, lat, lon, year, gfa, gpr, True)


def test_model_learns_that_location_matters():
    dear, cheap = estimate(), estimate(1.44, 103.95)
    assert dear["method"] == "ridge_regression"
    assert dear["price_per_gfa"] > cheap["price_per_gfa"] * 1.2
    assert dear["total_price"] == pytest.approx(dear["price_per_gfa"] * 1000, abs=10)
    assert dear["market_year"] == 2023 and len(dear["comparables"]) == 8
    assert dear["accuracy"]["sites_tested"] > 0 and not dear["warnings"]


def test_in_progress_year_and_other_uses_are_ignored():
    noise = [site(2024, 99999), site(2023, 99999, devt_code="Industrial")]
    assert estimate(records=RECORDS + noise) == estimate()


def test_unusual_inputs_are_flagged():
    assert estimate(1.20, 103.62)["warnings"]
    assert any("plot ratio" in w for w in estimate(gpr=9.0)["warnings"])


def test_refuses_thin_history():
    with pytest.raises(EstimateUnavailable):
        estimate(year=2016)


def test_endpoint(monkeypatch):
    monkeypatch.setattr(land_api, "get_gls_records", lambda: RECORDS)
    app = FastAPI()
    app.include_router(land_api.router)
    client = TestClient(app)
    url, ok_params = "/api/planning/land/site-estimate", {"lat": 1.30, "lon": 103.80, "gfa": 1000, "gpr": 2}
    assert client.get(url, params=ok_params).status_code == 200
    assert client.get(url, params={**ok_params, "lat": 3.1}).status_code == 422
    assert client.get(url, params={"lat": 1.30, "lon": 103.80}).status_code == 422
