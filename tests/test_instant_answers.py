"""Saved public rules and plain "why is there traffic" answers."""
from __future__ import annotations

from datetime import datetime

import pytest

from backend.app.overview import instant
from backend.app.plancheck import sources
from backend.app.plancheck.models import SG

RUSH = datetime(2026, 12, 4, 8, 0, tzinfo=SG)   # Friday morning
NIGHT = datetime(2026, 12, 4, 2, 0, tzinfo=SG)


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(sources, "preload", lambda: None)
    monkeypatch.setattr(sources, "fetch_traffic_incidents", lambda: {"ok": True, "data": {"incidents": []}})
    monkeypatch.setattr(sources, "fetch_weather", lambda: {"ok": False, "error": "down"})


def test_why_in_rush_hour_says_probably(quiet):
    text = instant.answer("why does downtown have traffic", now=RUSH)
    assert "Downtown Core" in text and "probably" in text and "rush hour" in text
    assert "Source" not in text


def test_why_outside_rush_hour_does_not_blame_it(quiet):
    text = instant.answer("why is there traffic in Bedok", now=NIGHT)
    assert "can't see a clear reason" in text and "morning rush" not in text


def test_failed_incident_check_is_said(quiet, monkeypatch):
    monkeypatch.setattr(sources, "fetch_traffic_incidents", lambda: {"ok": False, "error": "down"})
    text = instant.answer("why is there a jam", now=RUSH)
    assert "couldn't check" in text and "no accident" not in text


@pytest.mark.parametrize("question,expected", [
    ("do I need a permit to fly a drone?", "250 g"),
    ("can I ride an e-scooter on the footpath", "cycling paths"),
    ("what is the fine for littering", "$300"),
    ("is smoking allowed at a bus stop", "banned"),
])
def test_rules_come_with_their_source(question, expected):
    text = instant.answer(question)
    assert expected in text and "Source:" in text and "https://" in text


def test_unknown_rule_is_not_read_as_no_rule():
    assert "does not mean none applies" in instant.answer("what are the rules for keeping chickens")


@pytest.mark.parametrize("question", [
    "value of land in downtown core", "what is the weather forecast", "is the weather fine today",
    "are there any train disruptions", "next bus at 01012", "flat prices in Bedok",
    "can I get to Bedok by MRT", "and the price of 3 bedroom house there?",
])
def test_other_questions_are_left_alone(question):
    assert instant.answer(question) is None
