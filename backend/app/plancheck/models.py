"""Strict input for Plan Check. Free text never reaches a check: only these fields do."""
from __future__ import annotations

from datetime import date as Date, datetime, time as Time, timedelta, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from backend.app.plancheck import geo
from backend.app.plancheck.areas import PLANNING_AREAS, normalise_area

SG = timezone(timedelta(hours=8))  # Asia/Singapore, no daylight saving


class EventPlan(BaseModel):
    """An outdoor event on one day, in Singapore time."""

    model_config = ConfigDict(extra="forbid")

    area: str
    date: Date
    start: Time
    end: Time
    setting: Literal["outdoor"] = "outdoor"
    #: The exact venue, when the user picked it on the map. Both or neither.
    lat: Optional[float] = None
    lon: Optional[float] = None

    @field_validator("area")
    @classmethod
    def _known_area(cls, value: str) -> str:
        area = normalise_area(value)
        if area is None:
            raise ValueError("Unknown area. Use one of the planning areas the check supports.")
        return area

    @field_validator("start", "end")
    @classmethod
    def _no_timezone(cls, value: Time) -> Time:
        if value.tzinfo is not None:
            raise ValueError("Give times as local Singapore time, without a time zone.")
        return value

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> "EventPlan":
        if self.end <= self.start:
            raise ValueError("The end time must be after the start time. Overnight events are not supported yet.")
        return self

    @model_validator(mode="after")
    def _spot_is_inside_the_area(self) -> "EventPlan":
        if (self.lat is None) != (self.lon is None):
            raise ValueError("Give both lat and lon for a spot, or neither.")
        if self.lat is not None and not geo.contains(self.area, self.lon, self.lat):
            raise ValueError("The spot you picked is not inside the chosen area.")
        return self

    @property
    def starts_at(self) -> datetime:
        return datetime.combine(self.date, self.start, tzinfo=SG)

    @property
    def ends_at(self) -> datetime:
        return datetime.combine(self.date, self.end, tzinfo=SG)


__all__ = ["EventPlan", "PLANNING_AREAS", "SG"]
