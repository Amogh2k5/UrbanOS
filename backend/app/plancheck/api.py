"""Plan Check route. Strict JSON in, a deterministic report out."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException

from backend.app.plancheck.areas import PLANNING_AREAS, display_name
from backend.app.plancheck.graph import run_plan_check
from backend.app.plancheck.models import EventPlan

router = APIRouter(prefix="/api/plan-check", tags=["plan-check"])


@router.get("/areas")
def get_areas() -> Dict[str, Any]:
    return {"areas": [display_name(a) for a in PLANNING_AREAS]}


# A plain ``def`` so FastAPI runs it in a worker thread: the checks call other services.
@router.post("/check")
def check_plan(plan: EventPlan) -> Dict[str, Any]:
    report = run_plan_check(plan)
    if report["outcome"] == "past":
        raise HTTPException(status_code=422, detail=report["message"])
    return report
