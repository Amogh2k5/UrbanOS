"""Routes for the gen AI helpers. All read-only: nothing is sent or changed."""
from __future__ import annotations

import os
from typing import Any, Dict, List, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from backend.app.assistant import agent, alerts

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=500)
    history: List[Turn] = Field(default_factory=list, max_length=12)


class AlertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert: alerts.Alert


class DraftRequest(AlertRequest):
    style: Literal["notice", "sms"] = "notice"


@router.post("/chat")
async def chat(body: Question) -> Dict[str, Any]:
    # Set URBANOS_LIVE_ASSISTANT=0 to go back to the original chatbot only.
    if os.getenv("URBANOS_LIVE_ASSISTANT", "1") == "0":
        return {"ok": False, "answer": "", "checked": []}
    history = [{"role": t.role, "text": t.text[:600]} for t in body.history[-6:]]
    return await agent.ask(body.message.strip(), history)


@router.post("/why")
async def why(body: AlertRequest) -> Dict[str, Any]:
    return await alerts.explain(body.alert)


@router.post("/draft")
async def draft(body: DraftRequest) -> Dict[str, str]:
    return await alerts.draft(body.alert, body.style)
