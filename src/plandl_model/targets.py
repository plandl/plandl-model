"""The two parts of PlanDL a model can be trained to write.

PlanDL's specification is being split into a main part, which covers an ordinary home, and an add-on part. The split is
not published yet (checked against a draft on 2026-12-16), so the main part is listed here by hand: compare it with
`plandl spec` when the split is released.
"""

from __future__ import annotations

import re

_PLACED = {"WALL", "OFFSET", "PADDING", "WIDTH", "DEPTH"}
_FURNITURE = (
    "DESK CABINET SINK FRIDGE OVEN COOKTOP SOFA ARMCHAIR TV_STAND TOILET SHOWER BATHTUB WARDROBE WASHER DISHWASHER"
).split()

MAIN: dict[str, set[str]] = {
    "VERSION": set(),
    "GRID": {"LINES_X", "LINES_Y"},
    "ROOM": {"NAME", "LABEL", "TYPE", "X", "Y", "MERGE"},
    "TERRACE": {"NAME", "LABEL", "X", "Y", "MERGE"},
    "STOREY": {"NAME", "LABEL", "HEIGHT"},
    "STAIR": {"NAME", "LABEL", "X", "Y", "UP"},
    "DOOR": {"BETWEEN", "WIDTH", "SIDE", "AT", "HINGE", "WALL", "OFFSET", "OPENING"},
    "OPENING": {"BETWEEN", "WIDTH", "SIDE", "AT", "WALL", "OFFSET"},
    "WINDOW": {"WALL", "OFFSET", "WIDTH"},
    "BED": _PLACED | {"NIGHTSTANDS"},
    "TABLE": _PLACED | {"CHAIRS"},
    **{name: set(_PLACED) for name in _FURNITURE},
}

TARGETS = ("main", "full")

_KEY = re.compile(r"(?:^|\s)([A-Z][A-Z_]*)=")
_STRING = re.compile(r'"(?:\\.|[^"\\])*"')


def outside_main(source: str) -> list[str]:
    """Every command or COMMAND.KEY in a plan that the main specification does not have, sorted."""
    found: set[str] = set()
    for line in source.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        command = line.split(maxsplit=1)[0]
        if command not in MAIN:
            found.add(command)
            continue
        found.update(f"{command}.{key}" for key in _KEY.findall(_STRING.sub('""', line)) if key not in MAIN[command])
    return sorted(found)
