"""Plan Check routes. The check takes strict JSON and returns a deterministic report.

Two optional AI routes sit beside it: reading a typed plan into the form fields,
and summarising a report this server produced.
"""
from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.app.plancheck import assist, geo
from backend.app.plancheck.areas import PLANNING_AREAS, display_name
from backend.app.plancheck.graph import run_plan_check
from backend.app.plancheck.models import SG, EventPlan

router = APIRouter(prefix="/api/plan-check", tags=["plan-check"])

# Recent reports, so the summary only ever explains results this server produced.
_MAX_REPORTS = 50
_reports: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_reports_lock = threading.Lock()


class PlanText(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=3, max_length=assist.MAX_TEXT)
    #: The plan being changed, for a follow-up such as "what about 8 pm instead?".
    previous: Optional[EventPlan] = None


def _remember(report: Dict[str, Any]) -> str:
    report_id = uuid.uuid4().hex
    with _reports_lock:
        _reports[report_id] = report
        while len(_reports) > _MAX_REPORTS:
            _reports.popitem(last=False)
    return report_id


@router.get("/areas")
def get_areas() -> Dict[str, Any]:
    return {"areas": [display_name(a) for a in PLANNING_AREAS]}


@router.get("/area-at")
def get_area_at(lat: float, lon: float) -> Dict[str, Any]:
    area = geo.area_at(lon, lat)
    return {"area": display_name(area) if area else None}


# A plain ``def`` so FastAPI runs it in a worker thread: the checks call other services.
@router.post("/check")
def check_plan(plan: EventPlan) -> Dict[str, Any]:
    report = run_plan_check(plan)
    if report["outcome"] == "past":
        raise HTTPException(status_code=422, detail=report["message"])
    if report["outcome"] == "checked":
        return {**report, "report_id": _remember(report)}
    return report


@router.post("/read")
async def read_typed_plan(body: PlanText) -> Dict[str, Any]:
    return await assist.read_plan(body.text, datetime.now(SG), body.previous)


@router.get("/summary/{report_id}")
async def get_summary(report_id: str) -> Dict[str, str]:
    with _reports_lock:
        report = _reports.get(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="That report is no longer held. Run the check again.")
    return await assist.summarise(report)
