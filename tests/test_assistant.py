"""The gen AI helpers: grounding checks, the lookup loop and alert helpers. No network."""
import asyncio
import json

import pytest

from backend.app.assistant import agent, alerts, grounding, tools


class FakeAI:
    def __init__(self, turns=(), texts=()):
        self.turns, self.texts = list(turns), list(texts)

    def is_available(self):
        return True

    async def chat_tools(self, messages, schemas):
        return self.turns.pop(0) if self.turns else None

    async def _generate(self, prompt, **kwargs):
        return self.texts.pop(0) if self.texts else None


def call(name, **arguments):
    return {"content": "", "tool_calls": [{"id": "c1", "type": "function",
                                           "function": {"name": name, "arguments": json.dumps(arguments)}}]}


def use(monkeypatch, module, ai):
    monkeypatch.setattr(module, "get_ai_service", lambda: ai)


def stub_lookups(monkeypatch, result):
    monkeypatch.setattr(tools, "run_tool", lambda name, arguments: result)


@pytest.mark.parametrize("answer", [
    "The next bus is in 9 minutes.",
    "It is safe to run.",
    "Woodlands has rain.",
])
def test_grounding_rejects_what_was_not_looked_up(answer):
    assert grounding.problem(answer, '{"area": "Bedok", "minutes_away": [4]}', 50)


def test_grounding_accepts_looked_up_facts_and_12_hour_times():
    assert grounding.problem("Bedok: rain from 6 pm, bus in 4 minutes.", "Bedok 18:00 rain 4", 50) is None


def test_agent_looks_up_then_answers(monkeypatch):
    use(monkeypatch, agent, FakeAI(turns=[call("next_buses", stop="83139"), {"content": "Bus 15 arrives in 4 minutes."}]))
    stub_lookups(monkeypatch, {"ok": True, "services": [{"service": "15", "minutes_away": [4]}]})
    reply = asyncio.run(agent.ask("next bus at 83139?", []))
    assert reply == {"ok": True, "answer": "Bus 15 arrives in 4 minutes.", "checked": ["Bus arrivals: 83139"]}


def test_agent_gives_way_when_nothing_was_looked_up(monkeypatch):
    use(monkeypatch, agent, FakeAI(turns=[{"content": "The city is calm."}]))
    assert asyncio.run(agent.ask("how is the city?", []))["ok"] is False


def test_agent_retries_once_then_gives_way(monkeypatch):
    ai = FakeAI(turns=[call("train_status"), {"content": "99 trains delayed."}, {"content": "88 trains delayed."},
                       {"content": "never reached"}])
    use(monkeypatch, agent, ai)
    stub_lookups(monkeypatch, {"ok": True, "status": "normal"})
    assert asyncio.run(agent.ask("trains?", []))["ok"] is False
    assert len(ai.turns) == 1


def test_agent_stops_when_the_model_keeps_asking(monkeypatch):
    use(monkeypatch, agent, FakeAI(turns=[call("train_status") for _ in range(10)]))
    stub_lookups(monkeypatch, {"ok": True, "status": "normal"})
    assert asyncio.run(agent.ask("trains?", []))["ok"] is False


def test_unknown_lookup_and_bad_area_fail_plainly():
    assert tools.run_tool("delete_everything", {})["ok"] is False
    assert tools.run_tool("traffic_incidents", {"area": "Atlantis"}) == {"ok": False, "error": "Unknown planning area."}


FLOOD = alerts.Alert(domain="flood", title="Flash Flood", description="Flash flood at Bedok North Road",
                     timestamp="2026-12-03T15:15:00+08:00")


def test_why_keeps_only_reasons_that_cite_a_real_lookup(monkeypatch):
    reply = json.dumps({"reasons": [{"text": "Possibly heavy rain.", "evidence": ["E1"]},
                                    {"text": "Possibly a burst pipe.", "evidence": ["E9"]}]})
    use(monkeypatch, alerts, FakeAI(texts=[reply]))
    stub_lookups(monkeypatch, {"ok": True, "count": 0})
    result = asyncio.run(alerts.explain(FLOOD))
    assert [r["text"] for r in result["reasons"]] == ["Possibly heavy rain."]


def test_why_says_unavailable_when_the_ai_reply_is_unreadable(monkeypatch):
    use(monkeypatch, alerts, FakeAI(texts=["no idea"]))
    stub_lookups(monkeypatch, {"ok": True, "count": 0})
    assert asyncio.run(alerts.explain(FLOOD))["source"] == "unavailable"


def test_draft_may_use_the_alert_time_but_nothing_invented(monkeypatch):
    use(monkeypatch, alerts, FakeAI(texts=["Flash flood at Bedok North Road, 3:15 PM. Avoid the area."]))
    assert asyncio.run(alerts.draft(FLOOD, "notice"))["source"] == "ai"
    use(monkeypatch, alerts, FakeAI(texts=["Roads closed for 2 hours.", "Roads closed for 2 hours."]))
    result = asyncio.run(alerts.draft(FLOOD, "notice"))
    assert result["source"] == "template" and "2 hours" not in result["text"]
