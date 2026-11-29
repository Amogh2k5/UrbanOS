"""What the chatbot retrieves: topics, reading times and cold-start answers."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from backend.app.ai.copilot import (
    build_copilot_context, detect_domains, grounded_fallback,
    is_overview_question, validate_copilot_answer,
)
from backend.app.intelligence.contracts import CitySituationReport
from backend.app.intelligence.normalize import normalize_domain_report
from backend.app.overview import api

SG = timezone(timedelta(hours=8))


def _pm25(age_hours):
    measured = (datetime.now(SG) - timedelta(hours=age_hours)).isoformat()
    return {
        "snapshot_at": datetime.now(SG).isoformat(),
        "regions": {
            name: {"value": value, "observed_at": measured}
            for name, value in (("north", 17.0), ("south", 9.0))
        },
    }, measured


def _report(**domains):
    return CitySituationReport(
        generated_at=datetime.now(SG).isoformat(),
        overall_city_status="UNKNOWN", overall_risk_level="UNKNOWN",
        confidence="low",
        domain_status={d: normalize_domain_report(d, data) for d, data in domains.items()},
    )


def test_pm25_is_dated_by_measurement_and_lists_regions():
    data, measured = _pm25(age_hours=14)
    finding = normalize_domain_report("pm25", data).findings[0]
    assert finding.observed_at == measured  # not the time it was fetched
    assert "not a current reading" in finding.answer
    assert "North 17" in finding.answer and finding.freshness == "stale"


def test_recent_pm25_is_called_current():
    finding = normalize_domain_report("pm25", _pm25(age_hours=0)[0]).findings[0]
    assert finding.answer.startswith("Current PM2.5")
    assert "not a current reading" not in finding.answer


def test_measured_temperature_wins_over_forecast_midpoint():
    finding = normalize_domain_report("weather", {
        "general": {"temperature_c": 28.5},
        "current_temperature": {"value_c": 27.1},
    }).findings[0]
    assert "27.1" in finding.answer and finding.data_kind == "live"


def test_forecast_midpoint_is_not_called_current():
    finding = normalize_domain_report(
        "weather", {"general": {"temperature_c": 28.5}}).findings[0]
    assert finding.answer.startswith("Forecast temperature")
    assert finding.data_kind == "forecast"


def test_energy_figures_reach_the_chatbot():
    findings = normalize_domain_report("energy", {
        "status": "OK",
        "key_metrics": {"latest_peak_demand_mw": 8000.0,
                        "latest_peak_demand_period": "2025-12"},
    }).findings
    assert "8000 MW" in findings[0].answer
    assert findings[0].data_kind == "historical"


def test_hdb_prices_and_towns_reach_the_chatbot():
    data = {
        "status": "AVAILABLE",
        "resale_trend": [{"period": "2026-Q2", "mean_of_town_flat_medians": 640000}],
        "resale_by_flat_type": [{"flat_type": "4-room", "median_price_across_towns": 612000}],
        "town_prices": [{"town": "TAMPINES", "4-room": 655000},
                        {"town": "YISHUN", "4-room": 540000}],
    }
    ctx = build_copilot_context(
        _report(housing=data), "What are HDB resale prices in Tampines?")
    answers = " ".join(f["answer"] for f in ctx.findings)
    assert "S$640,000" in answers and "TAMPINES" in answers
    assert "YISHUN" not in answers
    # The backup answer must include the town asked about.
    assert "S$655,000" in grounded_fallback(ctx)


def test_executive_flat_type_is_not_read_as_an_action():
    ctx = build_copilot_context(_report(pm25=_pm25(0)[0]), "air quality?")
    verdict = validate_copilot_answer("Executive flats are listed separately.", ctx)
    assert not any("unsupported action" in r for r in verdict.reasons)
    refused = validate_copilot_answer("I am executing the road closure now.", ctx)
    assert any("unsupported action" in r for r in refused.reasons)


def test_backup_answer_covers_each_topic_without_inventing_a_city_status():
    report = _report(pm25=_pm25(0)[0],
                     weather={"general": {"temperature_c": 28.5}})
    text = grounded_fallback(build_copilot_context(
        report, "What is the air quality and temperature?"))
    assert "Air Quality:" in text and "Weather:" in text
    assert "UNKNOWN" not in text


def test_phrases_do_not_leak_into_other_topics():
    assert detect_domains("How many road works are active?") == ["roads"]
    assert detect_domains("How are HDB resale prices?") == ["housing"]
    assert detect_domains("Is rain affecting traffic?") == ["flood", "traffic", "weather"]
    assert detect_domains("Who won the cricket match?") == []
    assert is_overview_question("What is happening in the city right now?")


def test_city_question_uses_live_topics_not_periodic_statistics():
    report = _report(
        pm25=_pm25(0)[0],
        weather={"general": {"temperature_c": 28.5}},
        construction={"status": "OK", "greenmark_buildings": [{}]},
    )
    ctx = build_copilot_context(report, "What is happening in the city right now?")
    assert ctx.selected_domains == ["weather", "pm25"]


def _ask_domains(question):
    fetch = AsyncMock(return_value={"error": "x"})
    with patch.object(api, "_module_fetcher_map",
                      return_value={d: fetch for d in api._CHAT_MODULE_IDS}):
        api._OVERVIEW_SUMMARY_CACHE.clear()
        report = asyncio.run(
            api._topic_report_for_question(question, None, SimpleNamespace()))
    return sorted(report.domain_status)


def test_cold_cache_reads_every_topic_asked_about():
    assert _ask_domains("Is rain affecting traffic?") == ["flood", "traffic", "weather"]
    assert _ask_domains("What is happening in the city?") == [
        "flood", "pm25", "traffic", "transit", "weather"]


def test_topic_missing_from_cached_assessment_is_fetched_without_changing_it():
    cached = _report(housing={"error": "deadline"})
    fresh = normalize_domain_report("pm25", _pm25(0)[0])
    with patch.object(api, "_chat_domain_status", AsyncMock(return_value=fresh)):
        merged = asyncio.run(api._fill_missing_domains(
            cached, "How is the air quality?", None))
    assert merged.domain_status["pm25"].available
    assert "pm25" not in cached.domain_status


def test_a_source_with_no_figures_is_reported_as_unavailable():
    report = _report(roads={"road_works": None})
    assert "unavailable" in api._chat_cannot_answer(report)


def test_slow_data_asks_the_user_to_retry():
    report = _report(housing={"error": api._CHAT_STILL_LOADING})
    assert "ask again" in api._chat_cannot_answer(report)
