"""Writes the text a person might have asked for a plan with, from the plan's own facts.

Every number in a brief is measured on the plan by the checker, so brief and plan always agree. The same facts are kept
beside the text as a `brief` record, which is what an answer is scored against.

Record: {"rooms": {"BEDROOM": 2, ...}, "areas": {"Living": ["LIVING", 24.3], ...}, "total": 71.2,
         "entrance": "BOTTOM" | None, "open_kitchen": bool, "terrace": bool, "furnished": bool}
"""

from __future__ import annotations

import random

WORDS = {
    "LIVING": ("living room", "lounge", "living room"), "KITCHEN": ("kitchen",), "DINING": ("dining room",),
    "BEDROOM": ("bedroom",), "BATHROOM": ("bathroom",), "WC": ("separate toilet", "WC", "guest toilet"),
    "STORAGE": ("storage room", "store room", "storage"), "UTILITY": ("utility room", "laundry"),
    "OFFICE": ("study", "home office", "office"), "CIRCULATION": ("hall", "hallway", "entrance hall"),
}
ORDER = ("LIVING", "KITCHEN", "DINING", "BEDROOM", "OFFICE", "BATHROOM", "WC", "UTILITY", "STORAGE", "CIRCULATION")
NUMBERS = ("zero", "one", "two", "three", "four", "five", "six")
FACING = {
    "TOP": ("at the top", "on the top side"), "BOTTOM": ("at the bottom", "on the bottom side"),
    "LEFT": ("on the left", "from the left side"), "RIGHT": ("on the right", "from the right side"),
}


def facts(model: dict, furnished: bool) -> dict:
    """The checkable record of a plan, from the judge's model of it."""
    rooms: dict[str, int] = {}
    areas = {}
    for room in model["rooms"]:
        if room["type"]:
            rooms[room["type"]] = rooms.get(room["type"], 0) + 1
            areas[room["name"]] = [room["type"], round(room["area"] / 1e6, 1)]
    compound = {room["type"]: room["compound"] for room in model["rooms"]}
    joined = any(c["type"] == "OPENING" and set(c["rooms"]) == {"Kitchen", "Living"} for c in model["connections"])
    return {
        "rooms": rooms, "areas": areas, "total": round(model["netArea"] / 1e6, 1), "entrance": _entrance(model),
        "open_kitchen": joined or ("KITCHEN" in compound and compound["KITCHEN"] == compound.get("LIVING")),
        "terrace": bool(model["terraces"]), "furnished": furnished,
    }


def _entrance(model: dict) -> str | None:
    """The side of the drawing the front door is on."""
    outside = [c for c in model["connections"] if c["type"] == "DOOR" and "OUTSIDE" in c["rooms"]]
    if not outside:
        return None
    room = next(name for name in outside[0]["rooms"] if name != "OUTSIDE")
    doors = [o for o in model["openings"] if o["type"] == "DOOR" and o["room"] == room and o["thickness"] >= 300]
    return doors[0]["side"] if doors else None


def _plural(count: int, word: str) -> str:
    return word if count == 1 else (word[:-1] + "ies" if word.endswith("ry") else word + "s")


def _list(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _size(rng: random.Random, area: float) -> str:
    unit = rng.choice(("m²", "sqm", "m2", "square metres"))
    return f"{round(area)} {unit}"


def write(record: dict, seed: int | str) -> str:
    """A brief in one of three styles: a short request, a paragraph, or a list of rooms with sizes."""
    rng = random.Random(f"brief/{seed}")
    counts = record["rooms"]
    word = {kind: rng.choice(words) for kind, words in WORDS.items()}
    home = rng.choice(("house", "home", "single-storey house", "bungalow") if record["terrace"] or counts.get("BEDROOM", 0) > 2
                      else ("flat", "apartment", "home"))
    total = _size(rng, record["total"])
    style = rng.choice(("short", "prose", "list", "list"))
    others = [kind for kind in ORDER if kind in counts and kind not in ("BEDROOM", "CIRCULATION")]

    def counted(kind: str) -> str:
        count = counts[kind]
        if count == 1:
            return f"{'an' if word[kind][0] in 'aeio' else 'a'} {word[kind]}"
        return f"{NUMBERS[count]} {_plural(count, word[kind])}"

    if style == "short":
        bedrooms = counts.get("BEDROOM", 0)
        lead = rng.choice((f"{bedrooms}-bedroom {home}", f"{home} with {NUMBERS[bedrooms]} {_plural(bedrooms, 'bedroom')}"))
        text = rng.choice((f"{lead}, about {total}", f"Design a {lead} of roughly {total}", f"I need a {lead}, {total} or so"))
        extra = [counted(kind) for kind in others if kind not in ("LIVING", "KITCHEN")]
        text += f", with {_list(extra)}." if extra else "."
    elif style == "prose":
        areas = [(kind, area) for kind, area in record["areas"].values() if kind in ("LIVING", "KITCHEN", "BEDROOM")]
        text = rng.choice(("Please draw", "Plan", "I would like")) + f" a {home} of about {total}. It should have "
        text += _list([counted(kind) for kind in ORDER if kind in counts and kind != "CIRCULATION"]) + "."
        for kind in ("LIVING", "KITCHEN"):
            area = next((area for other, area in areas if other == kind), None)
            if area and rng.random() < 0.7:
                text += f" The {word[kind]} is about {_size(rng, area)}."
        beds = sorted((area for kind, area in areas if kind == "BEDROOM"), reverse=True)
        if beds and rng.random() < 0.7:
            text += f" The {'largest ' if len(beds) > 1 else ''}bedroom is about {_size(rng, beds[0])}."
    else:
        text = rng.choice((f"{home.capitalize()}, {total}:", f"Rooms for a {home} of {total}:", f"A {home}, {total} in total:"))
        for kind in ORDER:
            sizes = sorted((area for other, area in record["areas"].values() if other == kind), reverse=True)
            for number, area in enumerate(sizes, 1):
                text += f"\n- {word[kind]}{f' {number}' if len(sizes) > 1 else ''}, {area} m²"
        text += "\n"
    tail = []
    if record["open_kitchen"]:
        tail.append(rng.choice(("The kitchen is open to the living room.", "Open-plan kitchen and living room.")))
    if record["entrance"] and (style == "list" or rng.random() < 0.6):
        tail.append(f"The entrance is {rng.choice(FACING[record['entrance']])}.")
    if record["terrace"]:
        tail.append(rng.choice(("There is a terrace off the living room.", "Add a terrace by the living room.")))
    tail.append("Furnish it." if record["furnished"] else "Leave it unfurnished.")
    return (text + ("" if text.endswith("\n") else " ") + " ".join(tail)).strip()


def stated(record: dict, text: str) -> dict:
    """The record with only what its text says: an answer is not marked down for something it was never told."""
    said = dict(record)
    if "entrance is" not in text:
        said["entrance"] = None
    if "\n- " not in text:
        said["areas"] = {}
        said["rooms"] = {kind: count for kind, count in record["rooms"].items() if kind != "CIRCULATION"}
    return said
