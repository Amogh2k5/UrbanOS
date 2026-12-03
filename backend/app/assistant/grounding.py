"""Checks that AI wording stays within what was looked up.

These catch invented numbers, new places and reassuring language. They cannot
tell whether the reasoning itself is right, and the screens say so.
"""
from __future__ import annotations

import re
from typing import Optional

from backend.app.plancheck.assist import areas_in

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_CLOCK = re.compile(r"(?<!\d)([01]\d|2[0-3]):([0-5]\d)(?!\d)")
_REASSURING = re.compile(
    r"\b(safe|safely|all clear|no risk|risk[- ]free|guarantee\w*|good to go|nothing to worry)\b", re.IGNORECASE)


def _numbers(text: str) -> set:
    found = {float(n) for n in _NUMBER.findall(text)}
    # "18:00" may be written as "6 pm".
    for hour, _minute in _CLOCK.findall(text):
        found.add(float(int(hour) % 12 or 12))
    return found


def problem(answer: str, evidence: str, max_words: int) -> Optional[str]:
    """Why an answer cannot be shown, or None when it passes."""
    if not answer.strip():
        return "empty"
    if len(answer.split()) > max_words:
        return "too long"
    reassuring = _REASSURING.search(answer)
    if reassuring:
        return f"reassuring wording: {reassuring.group(0)!r}"
    # List numbering ("1." at the start of a line) is not a claim.
    claims = re.sub(r"(?m)^\s*\d+[.)]\s", "", answer)
    known = _numbers(evidence)
    extra = [n for n in _NUMBER.findall(claims) if float(n) not in known]
    # "PM2.5" is a name, not a reading.
    if "PM2.5" in claims:
        extra = [n for n in extra if n != "2.5"]
    if extra:
        return f"numbers that were not looked up: {extra[:5]}"
    places = set(areas_in(answer)) - set(areas_in(evidence))
    if places:
        return f"places that were not looked up: {sorted(places)}"
    return None


def plain(text: str) -> str:
    """Drop markdown marks the screens would show as symbols."""
    text = re.sub(r"\*\*|__|`", "", text)
    return re.sub(r"(?m)^\s*#+\s*", "", text).strip()
