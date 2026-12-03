"""Plan Check AI reader and summary, with a fake AI service. No network."""
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.plancheck import api as plan_api
from backend.app.plancheck import assist
from backend.app.plancheck.models import SG

NOW = datetime(2026, 12, 2, 20, 0, tzinfo=SG)

REPORT = {
    "outcome": "checked",
    "plan": {"area": "Bedok", "date": "2026-12-03", "start": "16:00", "end": "18:00"},
    "overall": {"level": "watch", "headline": "1 thing to watch: weather forecast"},
    "checks": [
        {"id": "weather", "title": "Weather forecast", "status": "watch", "scope": "forecast",
         "summary": "The forecast for the East region is thundery showers, which overlaps your event."},
        {"title": "Air quality right now", "status": "unavailable", "scope": "current", "summary": "No reading."},
    ],
    "not_checked": [{"item": "Other events and permits"}],
}


class FakeAI:
    def __init__(self, reply=None, available=True):
        self.reply, self.available, self.prompts = reply, available, []

    def is_available(self):
        return self.available

    async def _generate(self, prompt, **kwargs):
        self.prompts.append(prompt)
        return self.reply


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(plan_api.router)
    return TestClient(app)


def use(monkeypatch, fake):
    monkeypatch.setattr(assist, "get_ai_service", lambda: fake)
    return fake


def test_reader_fills_only_checked_fields(monkeypatch, client):
    fake = use(monkeypatch, FakeAI('```json\n{"area":"Bedok","date":"2026-12-03","start":"7:00","end":"09:00","x":1}\n```'))
    body = client.post("/api/plan-check/read", json={"text": "fun run in bedok tomorrow 7 to 9 am"}).json()
    assert body["fields"] == {"area": "Bedok", "date": "2026-12-03", "start": "07:00", "end": "09:00", "notes": []}
    assert "UNTRUSTED NOTE:" in fake.prompts[0]


def test_reader_never_takes_an_area_the_user_did_not_name():
    fields = assist.clean_fields("picnic at the beach", {"area": "Bedok", "start": "25:00", "date": "soon"})
    assert fields["area"] is None and fields["start"] is None and fields["date"] is None
    assert "suggested Bedok" in fields["notes"][0]


def test_area_matching_prefers_the_longer_name_and_flags_two():
    assert assist.areas_in("walk in Marina South") == ["MARINA SOUTH"]
    assert assist.clean_fields("from Bedok to Tampines", {})["area"] is None


@pytest.mark.parametrize("fake", [FakeAI(available=False), FakeAI(None), FakeAI("sorry")])
def test_reader_says_so_when_the_ai_fails(monkeypatch, client, fake):
    use(monkeypatch, fake)
    body = client.post("/api/plan-check/read", json={"text": "run in Bedok"}).json()
    assert body["ok"] is False and "form below" in body["message"]


def test_reader_refuses_very_long_text(client):
    assert client.post("/api/plan-check/read", json={"text": "a" * 301}).status_code == 422


def test_good_summary_is_shown(monkeypatch, client):
    use(monkeypatch, FakeAI("Thundery showers are forecast during your event, so plan shelter. Air quality could not be checked."))
    report_id = plan_api._remember(REPORT)
    assert client.get(f"/api/plan-check/summary/{report_id}").json()["source"] == "ai"


@pytest.mark.parametrize("reply", [
    None,
    "It should be safe to go ahead.",
    "Rain is unlikely.",
    "Bring 200 ponchos.",
    "Watch the roads in Tampines.",
    "- shelter\n- water",
    "word " * 61,
])
def test_bad_summary_is_not_shown(monkeypatch, client, reply):
    use(monkeypatch, FakeAI(reply))
    body = client.get(f"/api/plan-check/summary/{plan_api._remember(REPORT)}").json()
    assert body == {"source": "unavailable", "text": ""}


def test_nothing_flagged_means_no_summary_and_no_ai_call(monkeypatch, client):
    fake = use(monkeypatch, FakeAI("Anything."))
    quiet = {**REPORT, "checks": [{**c, "status": "ok"} for c in REPORT["checks"]]}
    assert client.get(f"/api/plan-check/summary/{plan_api._remember(quiet)}").json()["source"] == "none"
    assert fake.prompts == []


def test_unknown_report_is_not_summarised(client):
    assert client.get("/api/plan-check/summary/nope").status_code == 404


def test_summary_may_not_add_rain_the_rules_did_not_flag():
    assert assist.summary_problem("Prepare for possible rain.", "{}", rain_flagged=False)
    assert assist.summary_problem("No rain is forecast for your event.", "{}", rain_flagged=False) is None
    assert assist.summary_problem("Plan shelter for showers.", "{}", rain_flagged=True) is None
