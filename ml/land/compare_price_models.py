"""Can a model price a GLS residential (non-landed) site better than a baseline?

Target: successful tender price per GFA unit of one awarded site.
For each test year, every method sees only sites awarded in earlier years.
Features are limited to what is known before a tender closes (no bid count,
no tenderer). Settings are fixed up front and never tuned on the test years.

Run from the repo root:  python ml/land/compare_price_models.py
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.planning.land.sources import GLS_ID, parse_gls_site_feature  # noqa: E402

DATA = ROOT / "backend/app/planning/land/data/raw" / f"{GLS_ID}.geojson"
STATIONS = ROOT / "backend/app/plancheck/data/rail_stations.json"
# URA private residential price index (data.gov.sg d_97f8a2e995022d311c6c68cfda6d034c).
PPI = ROOT / "ml/datasets/raw/property_price_index/private_residential_ppi.csv"
# A quarter's index is published after it ends, so use the one two quarters back.
PPI_LAG_QUARTERS = 2
FIRST_TEST_YEAR = 2010
NEIGHBOURS = 8


def load_sites() -> pd.DataFrame:
    features = json.loads(DATA.read_text(encoding="utf-8"))["features"]
    rows = [r for r in map(parse_gls_site_feature, features) if r]
    df = pd.DataFrame(
        r for r in rows
        if r["devt_code"] == "Residential (Non-Landed)"
        and r["award_year"]
        and (r["successful_price"] or 0) > 0
        and (r["gfa_sqm"] or 0) > 0
    )
    df["price"] = df["successful_price"] / df["gfa_sqm"]
    return df.sort_values("award_date").reset_index(drop=True)


def market_level(df: pd.DataFrame, year: int, window: int) -> float:
    """Median price of all sites in the last `window` observed years before `year`."""
    years = sorted(df.loc[df.award_year < year, "award_year"].unique())[-window:]
    return float(df.loc[df.award_year.isin(years), "price"].median())


def neighbour_premium(history: pd.DataFrame, site: pd.Series) -> float:
    """How far nearby earlier sites sold above or below their own year's market."""
    east = (history.centroid_lon - site.centroid_lon) * 111.3
    north = (history.centroid_lat - site.centroid_lat) * 110.6
    nearest = np.argsort(np.hypot(east, north).to_numpy())[:NEIGHBOURS]
    return float(np.median(history.premium.to_numpy()[nearest]))


def station_distance_km(lon: float, lat: float) -> float:
    """Distance to the nearest MRT/LRT station open today. Opening dates are not
    in the file, so older sales can see stations built after them."""
    stations = np.array([s["at"] for s in json.loads(STATIONS.read_text(encoding="utf-8"))["stations"]])
    east = (stations[:, 0] - lon) * 111.3
    north = (stations[:, 1] - lat) * 110.6
    return float(np.hypot(east, north).min())


def known_index(award_dates: pd.Series) -> np.ndarray:
    """Non-landed price index already published when each site was awarded."""
    table = pd.read_csv(PPI)
    table = table[table.property_type == "Non-Landed"]
    index = pd.Series(table["index"].to_numpy(dtype=float),
                      index=pd.PeriodIndex(table.quarter.str.replace("-", ""), freq="Q"))
    quarters = pd.to_datetime(award_dates, format="%Y%m%d").dt.to_period("Q")
    return index.loc[quarters - PPI_LAG_QUARTERS].to_numpy()


def prepare(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    yearly = df.groupby("award_year").price.median()
    df["premium"] = np.log(df.price / df.award_year.map(yearly))
    df["ppi"] = known_index(df.award_date)
    rows = []
    for _, site in df.iterrows():
        history = df[df.award_year < site.award_year]
        if history.award_year.nunique() < 3:
            continue
        level1 = market_level(df, site.award_year, 1)
        level3 = market_level(df, site.award_year, 3)
        previous_year = history.award_year.max()
        index_move = site.ppi / history.ppi[history.award_year == previous_year].mean()
        rows.append({
            "index_move": np.log(index_move),
            "year": int(site.award_year),
            "price": site.price,
            "level1": level1,
            "level3": level3,
            "momentum": np.log(level1 / level3),
            "nearby": neighbour_premium(history, site),
            "log_mrt": np.log(station_distance_km(site.centroid_lon, site.centroid_lat) + 0.05),
            "lon": site.centroid_lon,
            "lat": site.centroid_lat,
            "log_area": np.log(site.site_area_sqm),
            "log_gfa": np.log(site.gfa_sqm),
            "gpr": site.gpr if pd.notna(site.gpr) else site.gfa_sqm / site.site_area_sqm,
            "is_condo": int("condo" in (site.devt_allowed or "").lower()),
            "is_ec": int("executive" in (site.devt_allowed or "").lower()),
        })
    return pd.DataFrame(rows)


FEATURES = ["momentum", "nearby", "lon", "lat", "log_area", "log_gfa", "gpr",
            "is_condo", "is_ec", "log_mrt", "index_move"]

MODELS = {
    "ridge": lambda: RidgeCV(alphas=np.logspace(-2, 2, 25)),
    "random_forest": lambda: RandomForestRegressor(
        n_estimators=500, min_samples_leaf=3, max_features=0.5, random_state=0),
    "xgboost": lambda: XGBRegressor(
        n_estimators=200, max_depth=2, learning_rate=0.03, subsample=0.8,
        min_child_weight=3, random_state=0, objective="reg:absoluteerror"),
    "lightgbm": lambda: LGBMRegressor(
        n_estimators=200, num_leaves=4, learning_rate=0.03, min_child_samples=8,
        objective="mae", random_state=0, verbose=-1),
}

BASELINES = ["last_year_median", "three_year_median", "nearby_comparables",
             "nearby_with_index"]


def walk_forward(data: pd.DataFrame) -> pd.DataFrame:
    out = []
    for year in sorted(data.year[data.year >= FIRST_TEST_YEAR].unique()):
        train, test = data[data.year < year], data[data.year == year]
        result = test[["year", "price"]].copy()
        result["last_year_median"] = test.level1
        result["three_year_median"] = test.level3
        result["nearby_comparables"] = test.level1 * np.exp(test.nearby)
        result["nearby_with_index"] = result.nearby_comparables * np.exp(test.index_move)
        # Models learn the ratio to last year's market, so they can follow a
        # rising market even though trees cannot extrapolate prices directly.
        target = np.log(train.price / train.level1)
        scaler = StandardScaler().fit(train[FEATURES])
        for name, make in MODELS.items():
            x_train, x_test = train[FEATURES], test[FEATURES]
            if name == "ridge":
                x_train, x_test = scaler.transform(x_train), scaler.transform(x_test)
            model = make().fit(x_train, target)
            result[name] = test.level1 * np.exp(model.predict(x_test))
        out.append(result)
    return pd.concat(out, ignore_index=True)


def report(results: pd.DataFrame, label: str) -> None:
    print(f"\n{label}: {len(results)} sites, "
          f"{results.year.min()}-{results.year.max()}")
    print(f"{'method':<20}{'median %err':>12}{'mean %err':>11}{'MAE':>8}")
    for name in BASELINES + list(MODELS):
        error = (results[name] - results.price).abs()
        pct = error / results.price * 100
        print(f"{name:<20}{pct.median():>12.1f}{pct.mean():>11.1f}{error.mean():>8.0f}")


def uncertainty(results: pd.DataFrame, model: str, baseline: str) -> None:
    """Resample whole years: sites sold in the same year are not independent."""
    gain = ((results[baseline] - results.price).abs()
            - (results[model] - results.price).abs()) / results.price * 100
    groups = [g.to_numpy() for _, g in gain.groupby(results.year)]
    rng = np.random.default_rng(0)
    means = [
        np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))]).mean()
        for _ in range(5000)
    ]
    low, high = np.percentile(means, [2.5, 97.5])
    better = sum(statistics.mean(g) > 0 for g in groups)
    print(f"{model} vs {baseline}: mean %error lower by {gain.mean():.1f} points "
          f"(95% range {low:.1f} to {high:.1f}); better in {better}/{len(groups)} years")


def main() -> None:
    data = prepare(load_sites())
    results = walk_forward(data)
    report(results, "All test years")
    report(results[results.year >= 2018], "Recent years only")
    print()
    uncertainty(results, "nearby_with_index", "nearby_comparables")
    for model in MODELS:
        for baseline in ("nearby_comparables", "nearby_with_index"):
            uncertainty(results, model, baseline)


if __name__ == "__main__":
    main()
