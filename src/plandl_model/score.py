"""Scores an answer, against a brief or against the plan a picture was drawn from.

match() follows the weights published in https://plandl.org/blog/vision-models/ (furniture 25, room overlap 20, doors
20, sizes 10, windows 10, room types 10, neighbours 5). It is a new implementation written from that description, so
its numbers are close in spirit and not interchangeable with the ones in the post.
"""

from __future__ import annotations

import re
from itertools import combinations
from math import hypot

from .judge import Judge

WEIGHTS = {"furniture": 25, "overlap": 20, "doors": 20, "sizes": 10, "windows": 10, "types": 10, "neighbours": 5}
MISPLACED = {"FURNITURE_OVERLAP", "FURNITURE_IN_DOOR_SWING", "SLIDING_DOOR_BLOCKED"}
MISPLACED_CAP = 80

_FENCE = re.compile(r"```[a-zA-Z]*\n(.*?)(?:```|\Z)", re.DOTALL)


def extract(answer: str) -> str:
    """The plan in a model's answer: after any thinking, inside a code fence if there is one, from VERSION on."""
    answer = answer.rsplit("</think>", 1)[-1]
    fenced = _FENCE.search(answer)
    text = fenced.group(1) if fenced else answer
    start = text.find("VERSION ")
    return text[start:].strip() + "\n" if start >= 0 else text.strip() + "\n"


def brief_score(model: dict, brief: dict) -> dict:
    """How well a valid plan does what its brief says; each part is 0 to 1, or None where the brief is silent."""
    counts: dict[str, int] = {}
    for room in model["rooms"]:
        counts[room["type"]] = counts.get(room["type"], 0) + 1
    wanted = brief["rooms"]
    hit = sum(min(counts.get(kind, 0), count) for kind, count in wanted.items())
    extra = sum(max(0, counts.get(kind, 0) - count) for kind, count in wanted.items())
    extra += sum(count for kind, count in counts.items() if kind not in wanted and kind not in (None, "CIRCULATION"))
    rooms = hit / (sum(wanted.values()) + extra) if wanted else None

    areas = None
    if brief["areas"]:
        close = 0
        for kind in {kind for kind, _ in brief["areas"].values()}:
            want = sorted((area for other, area in brief["areas"].values() if other == kind), reverse=True)
            have = sorted((room["area"] / 1e6 for room in model["rooms"] if room["type"] == kind), reverse=True)
            close += sum(abs(a - b) <= 0.1 * a for a, b in zip(want, have))
        areas = close / len(brief["areas"])
    total = model["netArea"] / 1e6
    from .briefs import facts  # the same reading of a plan that wrote the brief

    have = facts(model, brief["furnished"])
    return {
        "rooms": rooms,
        "areas": areas,
        "total": float(abs(total - brief["total"]) <= 0.1 * brief["total"]) if brief["total"] else None,
        "entrance": float(have["entrance"] == brief["entrance"]) if brief["entrance"] else None,
        "open_kitchen": float(have["open_kitchen"]) if brief["open_kitchen"] else None,
        "terrace": float(have["terrace"]) if brief["terrace"] else None,
        "furnished": float(bool(model["furniture"]) == brief["furnished"]),
    }


# Matching a plan with the plan it should be


def _box(space: dict, origin: tuple[float, float]) -> tuple[float, float, float, float]:
    b = space["bounds"]
    return b["minX"] - origin[0], b["minY"] - origin[1], b["maxX"] - origin[0], b["maxY"] - origin[1]


def _area(box: tuple[float, float, float, float]) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _common(a: tuple, b: tuple) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def _spaces(model: dict) -> dict[str, dict]:
    """Every room and terrace by name, with its box measured from the house's bottom-left grid corner."""
    everything = model["rooms"] + model["terraces"] + model["stairs"]
    house = model["rooms"] or everything
    origin = (min(s["bounds"]["minX"] for s in house), min(s["bounds"]["minY"] for s in house))
    return {space["name"]: {**space, "box": _box(space, origin)} for space in everything}


def _f1(hits: float, have: int, want: int) -> float:
    return 1.0 if not have and not want else 2 * hits / (have + want)


def _neighbours(spaces: dict[str, dict]) -> set[frozenset[str]]:
    pairs = set()
    for a, b in combinations(spaces.values(), 2):
        (ax, ay, aX, aY), (bx, by, bX, bY) = a["box"], b["box"]
        across = min(aY, bY) - max(ay, by) if aX == bx or bX == ax else 0
        along = min(aX, bX) - max(ax, bx) if aY == by or bY == ay else 0
        if max(across, along) > 300:
            pairs.add(frozenset((a["name"], b["name"])))
    return pairs


def match(answer: dict, truth: dict, warnings: list[dict]) -> dict:
    """0 to 100 for how well an answer's model is the true one, and its parts. Rooms match by where they lie."""
    have, want = _spaces(answer), _spaces(truth)
    pairs = sorted(((_common(a["box"], b["box"]) / (_area(a["box"]) + _area(b["box"]) - _common(a["box"], b["box"])), n, m)
                    for n, a in have.items() for m, b in want.items()), reverse=True)
    to_truth: dict[str, str] = {}
    overlap: dict[str, float] = {}
    for share, name, true_name in pairs:
        if share >= 0.3 and name not in to_truth and true_name not in overlap:
            to_truth[name], overlap[true_name] = true_name, share
    matched = {true_name: have[name] for name, true_name in to_truth.items()}

    def named(name: str) -> str:
        return "OUTSIDE" if name == "OUTSIDE" else to_truth.get(name, f"?{name}")

    size = 0.0
    for name, space in matched.items():
        for low, high in ((0, 2), (1, 3)):
            got, real = space["box"][high] - space["box"][low], want[name]["box"][high] - want[name]["box"][low]
            size += max(0.0, 1 - abs(got - real) / real / 0.25) / 2
    weight = {name: _area(space["box"]) for name, space in want.items()}

    def doors(model: dict, rename) -> list[frozenset[str]]:
        return [frozenset(map(rename, c["rooms"])) for c in model["connections"]]

    def windows(model: dict, rename) -> list[tuple[str, str]]:
        return [(rename(o["room"]), o["side"]) for o in model["openings"] if o["type"] == "WINDOW"]

    def shared(a: list, b: list) -> float:
        left, hits = list(b), 0
        for item in a:
            if item in left:
                left.remove(item)
                hits += 1
        return _f1(hits, len(a), len(b))

    near = {frozenset(map(named, pair)) for pair in _neighbours(have)}
    parts = {
        "overlap": sum(overlap.get(name, 0) * weight[name] for name in want) / sum(weight.values()),
        "doors": shared(doors(answer, named), doors(truth, str)),
        "windows": shared(windows(answer, named), windows(truth, str)),
        "sizes": size / max(len(want), len(have)),
        "types": sum(matched[name]["type"] == want[name]["type"] for name in matched) / max(len(want), len(have)),
        "neighbours": _f1(len(near & _neighbours(want)), len(near), len(_neighbours(want))),
        "furniture": _furniture(answer, truth, named),
    }
    uncapped = sum(WEIGHTS[part] * value for part, value in parts.items())
    misplaced = any(warning["code"] in MISPLACED for warning in warnings)
    return {"score": min(uncapped, MISPLACED_CAP) if misplaced else uncapped, "uncapped": uncapped, "misplaced": misplaced,
            "parts": parts, "rooms_found": len(matched) / len(want)}


def _furniture(answer: dict, truth: dict, named) -> float:
    """Half for the right piece in the right room, half for its place: all of it within 30 cm, none from 1 m."""
    def pieces(model: dict, rename) -> list[tuple[str, str, float, float]]:
        house = model["rooms"]
        x0, y0 = min(r["bounds"]["minX"] for r in house), min(r["bounds"]["minY"] for r in house)
        return [(f["type"], rename(f["room"]), sum(p["x"] for p in f["footprint"]) / 4 - x0,
                 sum(p["y"] for p in f["footprint"]) / 4 - y0) for f in model["furniture"]]

    have, want = pieces(answer, named), pieces(truth, str)
    options = sorted((hypot(a[2] - b[2], a[3] - b[3]), i, j) for i, a in enumerate(have) for j, b in enumerate(want)
                     if a[:2] == b[:2])
    used_have, used_want, points = set(), set(), 0.0
    for distance, i, j in options:
        if i not in used_have and j not in used_want:
            used_have.add(i)
            used_want.add(j)
            points += 0.5 + 0.5 * min(1.0, max(0.0, (1000 - distance) / 700))
    return _f1(points, len(have), len(want))


def judge_answer(judge: Judge, answer: str) -> dict:
    """The plan in an answer, and what the checker says of it."""
    source = extract(answer)
    result = judge.model(source)
    return {"source": source, "valid": not result["errors"] and bool(result["model"] and result["model"]["rooms"]), **result}
