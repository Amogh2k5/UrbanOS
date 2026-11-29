"""Regression tests: risk_level evidence, weather forecast, reasoning setting."""
import asyncio
import json

import httpx

from backend.app.ai.copilot import build_copilot_context, validate_copilot_answer
from backend.app.ai.service import UrbanOSAIService
from backend.app.intelligence.contracts import CitySituationReport
from backend.app.intelligence.normalize import normalize_domain_report


def _context(domain, data, question):
    report = CitySituationReport(
        generated_at="2026-11-28T12:00:00+08:00",
        overall_city_status="UNKNOWN", overall_risk_level="UNKNOWN",
        confidence="low",
        domain_status={domain: normalize_domain_report(domain, data)},
    )
    return build_copilot_context(report, question, domain)


def test_flood_risk_level_counts_as_evidence():
    ctx = _context("flood", {"risk_level": "LOW"}, "Is there any flooding?")
    assert validate_copilot_answer("Current flood risk is LOW.", ctx).ok


def test_unreported_risk_word_is_still_rejected():
    ctx = _context("flood", {"risk_level": "LOW"}, "Is there any flooding?")
    assert not validate_copilot_answer("Current flood risk is CRITICAL.", ctx).ok


def test_weather_evidence_includes_forecast():
    data = {"general": {"temperature_c": 28.5, "forecast_text": "Cloudy"}}
    ctx = _context("weather", data, "What is the weather forecast?")
    assert any("Cloudy" in f["answer"] for f in ctx.findings)


def test_weather_without_forecast_does_not_invent_one():
    ctx = _context("weather", {"general": {"temperature_c": 28.5}}, "Forecast?")
    assert not any(f["title"] == "Weather forecast" for f in ctx.findings)


def _generate_with(handler):
    service = UrbanOSAIService(api_key="test-key", provider="openrouter")

    async def run():
        service._client = httpx.AsyncClient(
            base_url="https://openrouter.ai/api/v1",
            transport=httpx.MockTransport(handler))
        service._client_loop = asyncio.get_running_loop()
        try:
            return await service._generate("prompt", structured=False)
        finally:
            await service.aclose()

    return asyncio.run(run())


def _ok():
    return httpx.Response(200, json={"choices": [
        {"finish_reason": "stop", "message": {"content": "done"}}]})


def test_reasoning_is_disabled():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return _ok()

    assert _generate_with(handler) == "done"
    assert seen[0]["reasoning"] == {"enabled": False}


def test_model_with_mandatory_reasoning_is_retried_once():
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        if "reasoning" in body:
            return httpx.Response(400, text="Reasoning is mandatory")
        return _ok()

    assert _generate_with(handler) == "done"
    assert len(seen) == 2 and "reasoning" not in seen[1]
