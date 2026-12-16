"""Makes varied, valid floor plans by code.

A layout is cut into rectangles, its doors are chosen from the walls rooms share, and then every door, window and piece
of furniture is placed by asking the PlanDL checker which of many random positions is clean. Nothing here knows
PlanDL's clearance rules. A finished plan is kept only if `plandl check` would pass it with no warnings.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .judge import Judge

SIDES = ("TOP", "BOTTOM", "LEFT", "RIGHT")
PASSAGES = ("CIRCULATION", "LIVING", "DINING")
WALL = 100  # an inner wall, and how much narrower a room is inside than its grid span

# Widths of a room along its band, mm: the layout picks from these, and the band's depth gives the other side.
SPANS = {
    "LIVING": (4200, 6600), "KITCHEN": (2600, 4000), "DINING": (2800, 3800), "BEDROOM": (2900, 4400),
    "BATHROOM": (1900, 2900), "WC": (1200, 1600), "STORAGE": (1300, 2200), "UTILITY": (1900, 2600),
    "OFFICE": (2300, 3300),
}
NAMES = {
    "LIVING": "Living", "KITCHEN": "Kitchen", "DINING": "Dining", "BEDROOM": "Bedroom", "BATHROOM": "Bathroom",
    "WC": "WC", "STORAGE": "Storage", "UTILITY": "Utility", "OFFICE": "Office", "CIRCULATION": "Hall",
}


@dataclass
class Space:
    name: str
    type: str | None  # None for a terrace
    x: tuple[int, int]
    y: tuple[int, int]
    merge: list[str] = field(default_factory=list)

    @property
    def terrace(self) -> bool:
        return self.type is None

    def span(self, side: str) -> int:
        """The clear length of a wall, for an uncut side with the default wall thicknesses."""
        low, high = self.x if side in ("TOP", "BOTTOM") else self.y
        return high - low - WALL


@dataclass
class Plan:
    source: str
    family: str
    target: str
    furnished: bool


def _snap(value: float, step: int = 100) -> int:
    return int(round(value / step) * step)


def _program(rng: random.Random) -> list[str]:
    """Which rooms the home has, without its hall, living room and kitchen."""
    bedrooms = rng.choices((1, 2, 3, 4), (3, 5, 4, 1))[0]
    rooms = ["BEDROOM"] * bedrooms + ["BATHROOM"]
    if bedrooms >= 3 and rng.random() < 0.5:
        rooms.append("BATHROOM")
    for kind, chance in (("WC", 0.1 + 0.12 * bedrooms), ("STORAGE", 0.35), ("UTILITY", 0.1 + 0.1 * bedrooms),
                         ("OFFICE", 0.05 + 0.07 * bedrooms)):
        if rng.random() < chance:
            rooms.append(kind)
    rng.shuffle(rooms)
    return rooms


class _Namer:
    def __init__(self, rooms: list[str]) -> None:
        self._total = {kind: rooms.count(kind) for kind in rooms}
        self._used: dict[str, int] = {}

    def __call__(self, kind: str) -> str:
        self._used[kind] = self._used.get(kind, 0) + 1
        return f"{NAMES[kind]}{self._used[kind]}" if self._total.get(kind, 1) > 1 else NAMES[kind]


def _widths(rng: random.Random, kinds: list[str]) -> list[int]:
    return [_snap(rng.uniform(*SPANS[kind])) for kind in kinds]


def _row(kinds: list[str], widths: list[int], start: int, y: tuple[int, int], name: _Namer) -> list[Space]:
    spaces = []
    for kind, width in zip(kinds, widths):
        spaces.append(Space(name(kind), kind, (start, start + width), y))
        start += width
    return spaces


def _corridor(rng: random.Random) -> tuple[list[Space], str]:
    """Two rows of rooms along a corridor; the living room may close off its far end."""
    rooms = _program(rng)
    name = _Namer(rooms)
    low, hall, high = (_snap(rng.uniform(*r)) for r in ((2900, 4300), (1200, 1800), (2900, 4300)))
    total = low + hall + high
    capped = rng.random() < 0.6
    rows: tuple[list[str], list[str]] = ([], [])
    if not capped:
        rows[0].append("LIVING")
        rows[rng.random() < 0.3].append("KITCHEN")
    lengths = [sum(sum(SPANS[kind]) / 2 for kind in row) for row in rows]
    for kind in sorted(rooms, key=lambda kind: -sum(SPANS[kind])):
        shorter = lengths[1] < lengths[0]
        rows[shorter].append(kind)
        lengths[shorter] += sum(SPANS[kind]) / 2
    for row in rows:
        head = [kind for kind in row if kind in ("LIVING", "KITCHEN")]
        rest = [kind for kind in row if kind not in ("LIVING", "KITCHEN")]
        rng.shuffle(rest)
        row[:] = rest + head[::-1]
    widths = [_widths(rng, row) for row in rows]
    if not all(widths):
        return [], "corridor"
    gap = sum(widths[0]) - sum(widths[1])
    stepped = abs(gap) >= 1500 and rng.random() < 0.5  # an L-shaped house
    if gap and not stepped:
        short = widths[1] if gap > 0 else widths[0]
        share = _snap(abs(gap) / len(short))
        for index in range(len(short)):
            short[index] += share
        short[-1] += abs(gap) - share * len(short)
    length = max(map(sum, widths))
    # Rows end together at the far side, where the living room is.
    spaces = _row(rows[0], widths[0], length - sum(widths[0]), (0, low), name)
    spaces += _row(rows[1], widths[1], length - sum(widths[1]), (low + hall, total), name)
    spaces.append(Space("Hall", "CIRCULATION", (0, length), (low, low + hall)))
    if capped:
        end = length + _snap(rng.uniform(3800, 5600))
        style = rng.choice(("merged", "split", "split", "beside"))
        if style == "beside":
            far = end + _snap(rng.uniform(2500, 3600))
            cut = rng.choice((total, low + hall))
            spaces.append(Space("Living", "LIVING", (length, end), (0, total)))
            spaces.append(Space("Kitchen", "KITCHEN", (end, far), (0, cut)))
        else:
            spaces.append(Space("Living", "LIVING", (length, end), (0, low + hall),
                                ["Kitchen"] if style == "merged" else []))
            spaces.append(Space("Kitchen", "KITCHEN", (length, end), (low + hall, total)))
    return spaces, "corridor"


def _compact(rng: random.Random) -> tuple[list[Space], str]:
    """A small home round a hall: two rows, the day rooms in one and the hall among the other's rooms."""
    bedrooms = rng.choice((1, 1, 2))
    wet = ["BATHROOM"]
    left, right = (["BEDROOM"], wet) if rng.random() < 0.6 else (wet, ["BEDROOM"])
    day = ["LIVING", "KITCHEN"]
    if bedrooms == 2:
        (left if rng.random() < 0.5 else right).insert(0 if rng.random() < 0.5 else 1, "BEDROOM")
    if rng.random() < 0.3:
        day.insert(1, "DINING")
    if rng.random() < 0.5:
        day.reverse()
    name = _Namer(["BEDROOM"] * bedrooms)
    low, high = _snap(rng.uniform(2800, 4000)), _snap(rng.uniform(3200, 4600))
    hall = _snap(rng.uniform(1300, 2200))
    widths = [_widths(rng, left), [hall], _widths(rng, right)]
    start = sum(widths[0])
    length = start + hall + sum(widths[2])
    spaces = _row(left, widths[0], 0, (0, low), name)
    spaces.append(Space("Hall", "CIRCULATION", (start, start + hall), (0, low)))
    spaces += _row(right, widths[2], start + hall, (0, low), name)
    parts = _widths(rng, day)
    parts = [_snap(part * length / sum(parts)) for part in parts]
    parts[-1] = length - sum(parts[:-1])
    if min(parts) < 2200:
        return [], "compact"
    top = _row(day, parts, 0, (low, low + high), name)
    if rng.random() < 0.3:
        next(s for s in top if s.type == "LIVING").merge = [s.name for s in top if s.type == "DINING"] or ["Kitchen"]
    return spaces + top, "compact"


def _add_terrace(rng: random.Random, spaces: list[Space]) -> None:
    living = next(space for space in spaces if space.type == "LIVING")
    depth = _snap(rng.uniform(1800, 3200))
    top = max(space.y[1] for space in spaces)
    right = max(space.x[1] for space in spaces)
    if living.y[1] == top:
        spaces.append(Space("Terrace", None, living.x, (top, top + depth)))
    elif living.x[1] == right:
        spaces.append(Space("Terrace", None, (right, right + depth), living.y))


def _turn(rng: random.Random, spaces: list[Space]) -> None:
    """One of the eight ways to turn and mirror the layout."""
    if rng.random() < 0.5:
        for space in spaces:
            space.x, space.y = space.y, space.x
    for axis in ("x", "y"):
        low = min(getattr(space, axis)[0] for space in spaces)
        high = max(getattr(space, axis)[1] for space in spaces)
        flip = rng.random() < 0.5
        for space in spaces:
            a, b = getattr(space, axis)
            setattr(space, axis, (high - b, high - a) if flip else (a - low, b - low))


def _shared(a: Space, b: Space) -> int:
    """The length of the wall two spaces share, mm."""
    for first, second in ((a, b), (b, a)):
        if first.x[1] == second.x[0]:
            return max(0, min(a.y[1], b.y[1]) - max(a.y[0], b.y[0]))
        if first.y[1] == second.y[0]:
            return max(0, min(a.x[1], b.x[1]) - max(a.x[0], b.x[0]))
    return 0


def _links(rng: random.Random, spaces: list[Space]) -> list[tuple[str, Space, Space]] | None:
    """Which spaces to join, hall first; None when a room has no wall to a passage."""
    hall = next(space for space in spaces if space.type == "CIRCULATION")
    living = next(space for space in spaces if space.type == "LIVING")
    merged = {name for space in spaces for name in space.merge}
    if _shared(hall, living) < 1100:
        return None
    links = [(rng.choice(("OPENING", "DOOR")), hall, living)]
    for space in spaces:
        if space in (hall, living) or space.name in merged:
            continue
        if space.terrace:
            links.append(("DOOR", living, space))
            continue
        near = [other for kind in PASSAGES for other in spaces if other.type == kind and _shared(space, other) >= 1000]
        if space.type in ("KITCHEN", "DINING"):
            near.sort(key=lambda other: other.type == "CIRCULATION")
        near = [other for other in near if other is not space]
        if not near:
            return None
        day = space.type in ("KITCHEN", "DINING") and near[0].type != "CIRCULATION"
        links.append(("OPENING" if day and rng.random() < 0.7 else "DOOR", near[0], space))
    return links


def _grid(values: list[int]) -> str:
    """Grid lines as the distance from the line before: a room's width is then written down, not worked out."""
    return "[" + ",".join(f"+{b - a}mm" for a, b in zip(values, values[1:])) + "]"


class _Writer:
    def __init__(self, rng: random.Random, judge: Judge, spaces: list[Space], target: str) -> None:
        self.rng, self.judge, self.target = rng, judge, target
        self.spaces = sorted(spaces, key=lambda space: (space.terrace, space.y[0], space.x[0]))
        xs = sorted({value for space in spaces for value in space.x})
        ys = sorted({value for space in spaces for value in space.y})
        self.lines = ["VERSION 1.0", f"GRID LINES_X={_grid(xs)} LINES_Y={_grid(ys)}"]
        for space in self.spaces:
            at = (f"X=[{xs.index(space.x[0])},{xs.index(space.x[1])}] Y=[{ys.index(space.y[0])},{ys.index(space.y[1])}]")
            merge = f" MERGE=[{','.join(space.merge)}]" if space.merge else ""
            kind = "TERRACE" if space.terrace else "ROOM"
            type_ = "" if space.terrace else f" TYPE={space.type}"
            self.lines.append(f"{kind} NAME={space.name}{type_} {at}{merge}")

    @property
    def source(self) -> str:
        return "\n".join(self.lines)

    def add(self, options: list[str]) -> bool:
        index = self.judge.pick(self.source, options) if options else None
        if index is None:
            return False
        self.lines.extend(options[index].splitlines())
        return True

    @property
    def extras(self) -> bool:
        return self.target == "full"

    # Doors and windows

    def entrance(self) -> bool:
        hall = next(space for space in self.spaces if space.type == "CIRCULATION")
        sides = self.rng.sample(SIDES, 4)
        width = self.rng.choice((900, 1000))
        return self.add([f"DOOR BETWEEN=[OUTSIDE,{hall.name}] WIDTH={width}mm SIDE={side} AT={at}"
                         for side in sides for at in ("CENTER", "START", "END")])

    def link(self, kind: str, a: Space, b: Space) -> bool:
        at = self.rng.sample(("START", "CENTER", "END"), 3)
        if kind == "OPENING":
            widths = sorted(self.rng.sample((1000, 1200, 1400, 1600, 900), 3), reverse=True) + [900]
        else:
            widths = [900, 800] if b.terrace or self.rng.random() < 0.3 else [800]
        options = [f"{kind} BETWEEN=[{a.name},{b.name}] WIDTH={width}mm AT={place}" for width in widths for place in at]
        if kind == "DOOR":
            options += [f"{option} HINGE={hinge}" for option in options for hinge in ("LEFT", "RIGHT")]
            if self.extras and self.rng.random() < 0.15:
                options = [f"{option} TYPE=SLIDING" for option in options[:3]] + options
        return self.add(options)

    def windows(self, space: Space) -> None:
        wanted = {"LIVING": 2, "BEDROOM": 1, "KITCHEN": 1, "DINING": 1, "OFFICE": 1}.get(space.type, 0)
        if space.type in ("BATHROOM", "UTILITY"):
            wanted = int(self.rng.random() < 0.6)
        small = space.type in ("BATHROOM", "UTILITY")
        for _ in range(wanted):
            options = []
            for side in self.rng.sample(SIDES, 4):
                length = space.span(side)
                widths = (600, 800) if small else (1200, 1400, 1600, 1800, 2000, 2400)
                for width in self.rng.sample(widths, min(3, len(widths))) + [widths[0]]:
                    if width > length - 400:
                        continue
                    middle = _snap((length - width) / 2, 50)
                    offsets = [middle] if self.rng.random() < 0.6 else []
                    offsets += [_snap(self.rng.uniform(200, length - width - 200), 50) for _ in range(2)]
                    options += [f"WINDOW WALL={space.name}_{side} OFFSET={offset}mm WIDTH={width}mm" for offset in offsets]
            if self.extras and space.type in ("BEDROOM", "LIVING") and self.rng.random() < 0.5:
                options = [f"{option} CURTAINS=TRUE" for option in options] + options
            self.add(options)

    # Furniture

    def place(self, space: Space, kind: str, widths: tuple[int, ...], extra: tuple[str, ...] = ("",),
              sides: tuple[str, ...] | None = None, corner: bool = False, padding: tuple[int, ...] = (0,),
              depth: int | None = None) -> str | None:
        """Puts a piece somewhere clean, trying its widths in order. Returns the side of the room it stands on."""
        for width in widths:
            options = []
            for side in self.rng.sample(sides or SIDES, len(sides or SIDES)):
                room = space.span(side) - width
                if room < 0:
                    continue
                offsets = {0, room}
                if not corner:
                    offsets |= {_snap(room / 2, 50)} | {_snap(self.rng.uniform(0, room), 50) for _ in range(6)}
                offsets = [offset for offset in offsets if 0 <= offset <= room]
                self.rng.shuffle(offsets)
                for offset in offsets:
                    for pad in padding:
                        for tail in extra:
                            parts = [kind, f"WALL={space.name}_{side}", f"OFFSET={offset}mm"]
                            parts += [f"PADDING={pad}mm"] if pad else []
                            parts += [f"WIDTH={width}mm"] + ([f"DEPTH={depth}mm"] if depth else []) + ([tail] if tail else [])
                            options.append(" ".join(parts))
            if self.add(options):
                return self.lines[-1].split("WALL=")[1].split()[0].rsplit("_", 1)[1]
        return None

    def kitchen(self, space: Space) -> bool:
        """The units in one run along a wall, or else piece by piece."""
        options = []
        for _ in range(40):
            side = self.rng.choice(SIDES)
            run = [("SINK", 800), ("CABINET", self.rng.choice((400, 600, 800))), ("OVEN", 600)]
            if self.rng.random() < 0.5:
                run.insert(1, ("DISHWASHER", 600))
            if self.rng.random() < 0.5:
                run.reverse()
            run.insert(self.rng.choice((0, len(run))), ("FRIDGE", 600))
            total = sum(width for _, width in run)
            room = space.span(side) - total
            if room < 0:
                continue
            offset = self.rng.choice((0, room))
            lines = []
            for kind, width in run:
                lines.append(f"{kind} WALL={space.name}_{side} OFFSET={offset}mm WIDTH={width}mm")
                offset += width
            options.append("\n".join(lines))
        if self.add(options):
            return True
        return all(self.place(space, kind, widths) for kind, widths in
                   (("SINK", (800, 600)), ("OVEN", (600,)), ("FRIDGE", (600,))))

    def living(self, space: Space) -> None:
        shapes = ("",) if not self.extras or self.rng.random() < 0.6 else ("CORNER=START", "CORNER=END", "CHAISE=END")
        side = self.place(space, "SOFA", self._order((2400, 2200, 2000, 1800)), shapes)
        opposite = {"TOP": "BOTTOM", "BOTTOM": "TOP", "LEFT": "RIGHT", "RIGHT": "LEFT"}
        self.place(space, "TV_STAND", (1600, 1400, 1200), sides=(opposite[side],) if side else None)
        if self.rng.random() < 0.4:
            self.place(space, "ARMCHAIR", (850,))

    def table(self, space: Space) -> bool:
        shape = ("SHAPE=ROUND",) if self.extras and self.rng.random() < 0.3 else ("",)
        if shape != ("",):
            return bool(self.place(space, "TABLE", (1200, 1000), shape, padding=(1100, 1200)))
        against = ("CHAIRS=[FRONT]", "CHAIRS=[FRONT,START]", "CHAIRS=[FRONT,END]")
        return bool(self.place(space, "TABLE", (1800, 1600, 1400), padding=(1100, 1200))
                    or self.place(space, "TABLE", (1400, 1200, 1000), against))

    def _order(self, widths: tuple[int, ...]) -> tuple[int, ...]:
        """Some widths, largest first, so not every room gets the largest piece that fits."""
        return widths[self.rng.randrange(len(widths)):] + widths[-1:]

    def furnish(self, space: Space) -> None:
        kind, rng = space.type, self.rng
        if kind == "KITCHEN":
            self.kitchen(space)
            if rng.random() < 0.3 and not any(other.type == "DINING" for other in self.spaces):
                self.table(space)
        elif kind == "LIVING":
            self.living(space)
            if not any(other.type == "DINING" for other in self.spaces) and rng.random() < 0.7:
                self.table(space)
        elif kind == "DINING":
            self.table(space)
        elif kind == "BEDROOM":
            stands = ("NIGHTSTANDS=BOTH",) if rng.random() < 0.6 else ("",)
            if not self.place(space, "BED", self._order((1800, 1600, 1400)), stands):
                self.place(space, "BED", (1400, 900))
            self.place(space, "WARDROBE", self._order((2400, 2000, 1600, 1200)), corner=rng.random() < 0.8)
            if rng.random() < 0.25:
                self.place(space, "DESK", (1200, 1000))
        elif kind == "BATHROOM":
            if rng.random() < 0.45:
                self.place(space, "BATHTUB", (1700, 1500), corner=True) or self.place(space, "SHOWER", (900, 800), corner=True)
            elif self.extras and rng.random() < 0.4:
                self.place(space, "SHOWER", (900,), ("QUADRANT=START", "QUADRANT=END"), corner=True)
            else:
                self.place(space, "SHOWER", self._order((1200, 900, 800)), corner=True)
            self.place(space, "SINK", self._order((800, 600)), depth=500)
            self.place(space, "TOILET", (400,))
            if rng.random() < 0.3:
                self.place(space, "WASHER", (600,))
        elif kind == "WC":
            self.place(space, "TOILET", (400,))
            self.place(space, "SINK", (500, 400), depth=400)
        elif kind == "UTILITY":
            self.place(space, "WASHER", (600,))
            self.place(space, "SINK", (600,))
        elif kind == "OFFICE":
            self.place(space, "DESK", self._order((1600, 1400, 1200)))
            self.place(space, "CABINET", (1200, 800))
        elif kind == "STORAGE" and rng.random() < 0.7:
            self.place(space, "CABINET", (1600, 1200, 800))
        elif kind == "CIRCULATION" and rng.random() < 0.5:
            self.place(space, "WARDROBE", (1400, 1200, 1000))


def make_plan(seed: int | str, judge: Judge, target: str = "main", furnished: bool = True) -> Plan | None:
    """One plan from a seed, or None when this seed's layout does not come out clean."""
    rng = random.Random(f"plandl-model/{seed}")
    spaces, family = rng.choice((_corridor, _corridor, _compact))(rng)
    if not spaces:
        return None
    if rng.random() < 0.3:
        _add_terrace(rng, spaces)
    _turn(rng, spaces)
    links = _links(rng, spaces)
    if links is None:
        return None
    writer = _Writer(rng, judge, spaces, target)
    if judge.check(writer.source)["errors"] or not writer.entrance():
        return None
    if not all(writer.link(*link) for link in links):
        return None
    for space in writer.spaces:
        if not space.terrace:
            writer.windows(space)
    if furnished:
        for space in writer.spaces:
            if not space.terrace:
                writer.furnish(space)
    result = judge.check(writer.source)
    ignored = set() if furnished else {"MISSING_FIXTURE"}
    if result["errors"] or any(warning["code"] not in ignored for warning in result["warnings"]):
        return None
    return Plan(writer.source + "\n", family, target, furnished)
