"""Planning areas and the NEA forecast regions they most likely fall in.

NEA's 24-hour forecast is given for five regions (west, east, central, south,
north), and the source data carries no boundary for them. This table is
UrbanOS's own approximate placement, not an official boundary. Where an area
sits near a border, the other region is listed too and the check uses both, so a
forecast is never silently taken from the wrong side.
"""
from __future__ import annotations

from typing import Dict, Tuple

REGIONS = ("west", "east", "central", "south", "north")

# area -> (main region, other regions it may also belong to)
_TABLE: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "ANG MO KIO": ("central", ("north",)),
    "BEDOK": ("east", ()),
    "BISHAN": ("central", ()),
    "BOON LAY": ("west", ()),
    "BUKIT BATOK": ("west", ()),
    "BUKIT MERAH": ("south", ("central",)),
    "BUKIT PANJANG": ("west", ("north",)),
    "BUKIT TIMAH": ("central", ("west",)),
    "CENTRAL WATER CATCHMENT": ("central", ("north",)),
    "CHANGI": ("east", ()),
    "CHANGI BAY": ("east", ()),
    "CHOA CHU KANG": ("west", ("north",)),
    "CLEMENTI": ("west", ("south",)),
    "DOWNTOWN CORE": ("south", ("central",)),
    "GEYLANG": ("east", ("central",)),
    "HOUGANG": ("east", ("north",)),
    "JURONG EAST": ("west", ()),
    "JURONG WEST": ("west", ()),
    "KALLANG": ("central", ("east",)),
    "LIM CHU KANG": ("north", ("west",)),
    "MANDAI": ("north", ("central",)),
    "MARINA EAST": ("east", ("south",)),
    "MARINA SOUTH": ("south", ()),
    "MARINE PARADE": ("east", ("south",)),
    "MUSEUM": ("central", ("south",)),
    "NEWTON": ("central", ()),
    "NORTH-EASTERN ISLANDS": ("east", ("north",)),
    "NOVENA": ("central", ()),
    "ORCHARD": ("central", ()),
    "OUTRAM": ("south", ("central",)),
    "PASIR RIS": ("east", ()),
    "PAYA LEBAR": ("east", ("central",)),
    "PIONEER": ("west", ()),
    "PUNGGOL": ("east", ("north",)),
    "QUEENSTOWN": ("south", ("central", "west")),
    "RIVER VALLEY": ("central", ("south",)),
    "ROCHOR": ("central", ("south",)),
    "SELETAR": ("north", ("east",)),
    "SEMBAWANG": ("north", ()),
    "SENGKANG": ("east", ("north",)),
    "SERANGOON": ("central", ("east",)),
    "SIMPANG": ("north", ()),
    "SINGAPORE RIVER": ("south", ("central",)),
    "SOUTHERN ISLANDS": ("south", ()),
    "STRAITS VIEW": ("south", ()),
    "SUNGEI KADUT": ("north", ("west",)),
    "TAMPINES": ("east", ()),
    "TANGLIN": ("central", ("south",)),
    "TENGAH": ("west", ()),
    "TOA PAYOH": ("central", ()),
    "TUAS": ("west", ()),
    "WESTERN ISLANDS": ("west", ("south",)),
    "WESTERN WATER CATCHMENT": ("west", ("north",)),
    "WOODLANDS": ("north", ()),
    "YISHUN": ("north", ()),
}

PLANNING_AREAS = tuple(sorted(_TABLE))


def normalise_area(name: str) -> str | None:
    """Match an area name ignoring case, spacing and hyphen style."""
    key = " ".join(name.replace("_", " ").split()).upper()
    if key in _TABLE:
        return key
    squashed = key.replace("-", " ")
    for candidate in _TABLE:
        if candidate.replace("-", " ") == squashed:
            return candidate
    return None


def regions_for(area: str) -> Tuple[str, ...]:
    """The main region first, then any other region the area may fall in."""
    main, others = _TABLE[area]
    return (main, *others)


def display_name(area: str) -> str:
    return area.title()
