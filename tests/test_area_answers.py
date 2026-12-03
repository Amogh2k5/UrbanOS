"""Overview chat questions that name a planning area."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.app.intelligence.normalize import CANONICAL_MODULES, DOMAIN_NAMES
from backend.app.overview import area_answers as aa
from backend.app.plancheck import sources
from backend.app.planning.land import api as land_api


def ask(question, module_id=None):
    areas = aa.find_areas(question)
    return aa.answer(question, areas, aa.topics_for(question, module_id, CANONICAL_MODULES), DOMAIN_NAMES)


def sale(year, area, price):
    return {"planning_area": area, "award_year": year, "award_date": f"{year}0101",
            "successful_price": price, "gfa_sqm": 1000.0, "location": f"Site {year}", "devt_code": "Office"}


def test_land_value_lists_that_areas_sales_newest_first(monkeypatch):
    monkeypatch.setattr(land_api, "get_gls_records", lambda: [
        sale(2010, "Downtown Core", 5_000_000), sale(2021, "Downtown Core", 9_000_000),
        sale(2024, "Bedok", 7_000_000)])
    text, unnarrowed = ask("value of land in downtown core")
    assert text.index("Site 2021") < text.index("Site 2010")
    assert "Site 2024" not in text and "not today's value" in text and not unnarrowed


def test_topic_without_area_data_is_named_not_answered():
    text, unnarrowed = ask("crime and water in Bedok")
    assert text == "" and set(unnarrowed) == {DOMAIN_NAMES["crime"], DOMAIN_NAMES["water"]}


@pytest.mark.parametrize("topic", CANONICAL_MODULES)
def test_every_topic_is_either_narrowed_or_declared(topic, monkeypatch):
    def down(*args, **kwargs):
        raise RuntimeError("source down")

    for name in ("fetch_weather", "fetch_air_quality", "fetch_flood_alerts", "fetch_traffic_incidents"):
        monkeypatch.setattr(sources, name, lambda: {"ok": False, "error": "down"})
    monkeypatch.setattr(land_api, "get_land_report", down)
    monkeypatch.setattr("backend.app.planning.housing.api.get_housing_report", down)
    text, unnarrowed = aa.answer("about Bedok", ["BEDOK"], [topic], DOMAIN_NAMES)
    assert bool(text) != bool(unnarrowed)


def test_area_names_do_not_pick_topics():
    assert aa.topics_for("crime in Western Water Catchment", None, CANONICAL_MODULES) == ["crime"]


@pytest.mark.asyncio
async def test_chat_uses_the_area_answer(monkeypatch):
    from backend.app.overview.api import ChatRequest, chat

    monkeypatch.setattr(land_api, "get_gls_records", lambda: [sale(2021, "Downtown Core", 9_000_000)])
    reply = await chat(SimpleNamespace(app=None), ChatRequest(message="value of land in downtown core"))
    assert "Site 2021" in reply.response


def test_follow_up_there_uses_the_earlier_area():
    history = [{"role": "user", "text": "value of land in downtown core"}, {"role": "assistant", "text": "Bedok"}]
    assert aa.find_areas("and the price of 3 bedroom house there?", history) == ["DOWNTOWN CORE"]
    assert aa.find_areas("and the price of a house?", history) == []
    assert "housing" in aa.topics_for("price of 3 bedroom house there?", None, CANONICAL_MODULES)


def test_three_bedrooms_means_a_four_room_flat(monkeypatch):
    report = SimpleNamespace(town_prices=[{"town": "BEDOK", "3-room": 400000, "4-room": 580000}],
                             resale_trend=[{"period": "2026-Q2"}])
    monkeypatch.setattr("backend.app.planning.housing.api.get_housing_report", lambda: report)
    text, _ = ask("price of 3 bedroom house in Bedok")
    assert "4-room: $580,000" in text and "3-room: $400,000" not in text and "HDB flats only" in text
