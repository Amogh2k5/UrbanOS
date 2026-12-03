"""The Plan Check workflow, as a LangGraph graph.

    check_window --ok--> gather_data -> evaluate -> END
         |
         +--(past or too far ahead)--> decline -> END

The branch is real: a plan that cannot be checked never touches a data source.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from backend.app.plancheck import rules, sources
from backend.app.plancheck.models import SG, EventPlan


class PlanCheckState(TypedDict, total=False):
    plan: EventPlan
    now: datetime
    outcome: str
    message: str
    data: Dict[str, Dict[str, Any]]
    report: Dict[str, Any]


def check_window(state: PlanCheckState) -> Dict[str, Any]:
    outcome, message = rules.window_outcome(state["plan"], state["now"])
    return {"outcome": outcome, "message": message}


def _after_window(state: PlanCheckState) -> str:
    return "gather_data" if state["outcome"] == "ok" else "decline"


def gather_data(state: PlanCheckState) -> Dict[str, Any]:
    # The sources are independent, so fetch them at the same time. Looked up by
    # name each call so a test can replace a source.
    plan = state["plan"]
    area = plan.area
    sources.preload()
    fetchers = {
        "weather": sources.fetch_weather, "air": sources.fetch_air_quality,
        "flood": sources.fetch_flood_alerts, "trains": sources.fetch_train_status,
        "traffic": sources.fetch_traffic_incidents,
        "transit": lambda: sources.fetch_nearby_transit(area),
    }
    if plan.lat is not None:
        fetchers["spot"] = lambda: sources.fetch_spot(plan.lat, plan.lon)
    with ThreadPoolExecutor(max_workers=len(fetchers)) as pool:
        futures = {name: pool.submit(call) for name, call in fetchers.items()}
        return {"data": {name: future.result() for name, future in futures.items()}}


def evaluate(state: PlanCheckState) -> Dict[str, Any]:
    return {"report": rules.build_report(state["plan"], state["now"], state["data"])}


def decline(state: PlanCheckState) -> Dict[str, Any]:
    plan = state["plan"]
    return {"report": {
        "outcome": state["outcome"],
        "message": state["message"],
        "generated_at": state["now"].isoformat(),
        "plan": {"area": plan.area.title(), "date": plan.date.isoformat(),
                 "start": plan.start.strftime("%H:%M"), "end": plan.end.strftime("%H:%M")},
        "checks": [],
        "not_checked": [],
    }}


def build_plan_check_graph():
    graph = StateGraph(PlanCheckState)
    graph.add_node("check_window", check_window)
    graph.add_node("gather_data", gather_data)
    graph.add_node("evaluate", evaluate)
    graph.add_node("decline", decline)
    graph.add_edge(START, "check_window")
    graph.add_conditional_edges("check_window", _after_window, {"gather_data": "gather_data", "decline": "decline"})
    graph.add_edge("gather_data", "evaluate")
    graph.add_edge("evaluate", END)
    graph.add_edge("decline", END)
    return graph.compile()


_GRAPH = None


def get_plan_check_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_plan_check_graph()
    return _GRAPH


def run_plan_check(plan: EventPlan, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Run the workflow and return the report. ``now`` is only for tests."""
    state = get_plan_check_graph().invoke({"plan": plan, "now": now or datetime.now(SG)})
    return state["report"]
