"""Draws plans in styles that are not PlanDL's own, so a model learns to read floor plans and not one renderer.

Everything is drawn from the checker's resolved geometry. Each picture keeps at least one thing that gives the scale
(a dimension or the rooms' areas): without one, no reader could recover the sizes.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .judge import ROOT

WORDS = {
    "en": {"LIVING": "Living room", "KITCHEN": "Kitchen", "DINING": "Dining", "BEDROOM": "Bedroom", "BATHROOM": "Bath",
           "WC": "WC", "STORAGE": "Storage", "UTILITY": "Utility", "OFFICE": "Study", "CIRCULATION": "Hall", None: "Terrace"},
    "de": {"LIVING": "Wohnen", "KITCHEN": "Küche", "DINING": "Essen", "BEDROOM": "Schlafen", "BATHROOM": "Bad",
           "WC": "WC", "STORAGE": "Abstellraum", "UTILITY": "HWR", "OFFICE": "Arbeiten", "CIRCULATION": "Flur", None: "Terrasse"},
    "fr": {"LIVING": "Séjour", "KITCHEN": "Cuisine", "DINING": "Salle à manger", "BEDROOM": "Chambre", "BATHROOM": "SdB",
           "WC": "WC", "STORAGE": "Cellier", "UTILITY": "Buanderie", "OFFICE": "Bureau", "CIRCULATION": "Entrée", None: "Terrasse"},
    "es": {"LIVING": "Salón", "KITCHEN": "Cocina", "DINING": "Comedor", "BEDROOM": "Dormitorio", "BATHROOM": "Baño",
           "WC": "Aseo", "STORAGE": "Trastero", "UTILITY": "Lavadero", "OFFICE": "Estudio", "CIRCULATION": "Pasillo", None: "Terraza"},
}


# Pillow's own font has only the plain Latin letters; Roboto comes with the PlanDL renderer (Apache-2.0).
ROBOTO = ROOT / "node_modules" / "@plandl" / "svg" / "fonts" / "Roboto-Regular.ttf"


def font_for(words: str, size: int, plain: bool) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size) if plain and words.isascii() else ImageFont.truetype(ROBOTO, size)


@dataclass
class Style:
    paper: tuple[int, int, int]
    ink: tuple[int, int, int]
    walls: str  # solid | hatch | outline
    wall_ink: tuple[int, int, int]
    floors: bool
    door: str  # arc | leaf; never a bare gap, which would not tell a door from an opening
    window: int  # how many lines
    line: float  # line width, as a share of the picture's width
    wobble: float  # how far a line strays, mm
    labels: str  # name | area | both
    dimensions: bool
    language: str
    feet: bool
    plain_font: bool


def random_style(rng: random.Random) -> Style:
    kind = rng.choice(("estate", "estate", "cad", "cad", "blueprint", "sketch"))
    paper, ink, wall = {
        "estate": ((255, 255, 255), (60, 60, 60), rng.choice(((0, 0, 0), (45, 45, 50), (90, 90, 95), (60, 70, 90)))),
        "cad": ((255, 255, 255), (20, 20, 20), (20, 20, 20)),
        "blueprint": (rng.choice(((24, 60, 120), (34, 74, 140), (20, 46, 92))), (225, 235, 250), (240, 245, 255)),
        "sketch": (rng.choice(((252, 250, 243), (247, 243, 230), (255, 255, 255))), (50, 50, 65), (40, 40, 60)),
    }[kind]
    labels = rng.choice(("name", "area", "both", "both"))
    return Style(
        paper, ink, {"estate": "solid", "cad": rng.choice(("hatch", "outline", "solid")), "blueprint": "outline",
                     "sketch": rng.choice(("solid", "hatch"))}[kind],
        wall, kind == "estate" and rng.random() < 0.5, rng.choice(("arc", "arc", "arc", "leaf")), rng.choice((1, 2, 3)),
        rng.uniform(0.0012, 0.0026), rng.uniform(8, 25) if kind == "sketch" else 0.0, labels,
        labels == "name" or rng.random() < 0.5, rng.choice(("en", "en", "en", "de", "fr", "es")), rng.random() < 0.15, rng.random() < 0.5,
    )


class _Sheet:
    def __init__(self, model: dict, style: Style, rng: random.Random, width: int) -> None:
        self.style, self.rng = style, rng
        boxes = [space["bounds"] for space in model["rooms"] + model["terraces"]]
        edge = 1900 if style.dimensions else 900
        self.left = min(box["minX"] for box in boxes) - edge
        self.high = max(box["maxY"] for box in boxes) + edge
        across = max(box["maxX"] for box in boxes) + edge - self.left
        self.scale = width / across
        self.size = (width, round((self.high - min(box["minY"] for box in boxes) + edge) * self.scale))
        self.line = max(1, round(style.line * width))
        self.image = Image.new("RGB", self.size, style.paper)
        self.draw = ImageDraw.Draw(self.image)

    def at(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.left) * self.scale, (self.high - y) * self.scale

    def box(self, x0: float, y0: float, x1: float, y1: float) -> tuple[float, float, float, float]:
        a, b = self.at(min(x0, x1), max(y0, y1)), self.at(max(x0, x1), min(y0, y1))
        return (*a, *b)

    def stroke(self, points: list[tuple[float, float]], closed: bool = False, width: int | None = None) -> None:
        """A line through points in mm, wobbling when the style is a sketch."""
        if closed:
            points = [*points, points[0]]
        if self.style.wobble:
            drawn = []
            for (x0, y0), (x1, y1) in zip(points, points[1:]):
                steps = max(2, int(math.hypot(x1 - x0, y1 - y0) / 350))
                for step in range(steps):
                    stray = self.style.wobble
                    drawn.append((x0 + (x1 - x0) * step / steps + self.rng.gauss(0, stray),
                                  y0 + (y1 - y0) * step / steps + self.rng.gauss(0, stray)))
            points = [*drawn, points[-1]]
        self.draw.line([self.at(*point) for point in points], fill=self.style.ink, width=width or self.line, joint="curve")

    def rectangle(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.stroke([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], closed=True)

    def ellipse(self, x0: float, y0: float, x1: float, y1: float) -> None:
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, abs(x1 - x0) / 2, abs(y1 - y0) / 2
        self.stroke([(cx + rx * math.cos(t * math.tau / 24), cy + ry * math.sin(t * math.tau / 24)) for t in range(24)], closed=True)

    def text(self, x: float, y: float, words: str, height: float, turn: bool = False) -> None:
        font = font_for(words, max(9, round(height * self.scale)), self.style.plain_font)
        box = self.draw.textbbox((0, 0), words, font=font)
        tile = Image.new("L", (round(box[2] - box[0]) + 4, round(box[3] - box[1]) + 4), 0)
        ImageDraw.Draw(tile).text((2 - box[0], 2 - box[1]), words, font=font, fill=255)
        if turn:
            tile = tile.rotate(90, expand=True)
        px, py = self.at(x, y)
        self.image.paste(self.style.ink, (round(px - tile.width / 2), round(py - tile.height / 2)), tile)


def _opening_box(opening: dict) -> tuple[float, float, float, float]:
    """The hole an opening makes in its wall, mm."""
    (x0, y0), (x1, y1) = ((opening[end]["x"], opening[end]["y"]) for end in ("start", "end"))
    inside, outside = opening["faces"]["inside"], opening["faces"]["outside"]
    return {"TOP": (x0, y0 - inside, x1, y1 + outside), "BOTTOM": (x0, y0 - outside, x1, y1 + inside),
            "LEFT": (x0 - outside, y0, x1 + inside, y1), "RIGHT": (x0 - inside, y0, x1 + outside, y1)}[opening["side"]]


def _walls(sheet: _Sheet, model: dict) -> None:
    """Paints the walls: the house's outline grown to its outer faces, less the rooms and the openings."""
    mask = Image.new("L", sheet.size, 0)
    draw = ImageDraw.Draw(mask)
    rooms = [(room["bounds"], room) for room in model["rooms"]]
    for b, _ in rooms:
        draw.rectangle(sheet.box(b["minX"] - 350, b["minY"] - 350, b["maxX"] + 350, b["maxY"] + 350), fill=255)
    for b, _ in rooms:
        draw.rectangle(sheet.box(b["minX"] + 50, b["minY"] + 50, b["maxX"] - 50, b["maxY"] - 50), fill=0)
    for i, (a, room) in enumerate(rooms):
        for b, other in rooms[i + 1:]:
            if room["compound"] != other["compound"]:
                continue
            x0, x1 = max(a["minX"], b["minX"]), min(a["maxX"], b["maxX"])
            y0, y1 = max(a["minY"], b["minY"]), min(a["maxY"], b["maxY"])
            if x0 == x1 and y1 > y0:
                draw.rectangle(sheet.box(x0 - 60, y0 + 50, x1 + 60, y1 - 50), fill=0)
            elif y0 == y1 and x1 > x0:
                draw.rectangle(sheet.box(x0 + 50, y0 - 60, x1 - 50, y1 + 60), fill=0)
    for opening in model["openings"]:
        draw.rectangle(sheet.box(*_opening_box(opening)), fill=0)
    style = sheet.style
    if style.walls == "solid":
        sheet.image.paste(style.wall_ink, (0, 0), mask)
        return
    thick = max(3, 2 * sheet.line + 1) | 1
    edge = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(thick)))
    if style.walls == "hatch":
        lines = Image.new("L", sheet.size, 0)
        pen = ImageDraw.Draw(lines)
        for x in range(-sheet.size[1], sheet.size[0], max(6, 5 * sheet.line)):
            pen.line([(x, sheet.size[1]), (x + sheet.size[1], 0)], fill=255, width=sheet.line)
        edge = ImageChops.lighter(edge, ImageChops.multiply(lines, mask))
    sheet.image.paste(style.wall_ink, (0, 0), edge)


def _opening(sheet: _Sheet, opening: dict) -> None:
    x0, y0, x1, y1 = _opening_box(opening)
    along_x = opening["side"] in ("TOP", "BOTTOM")
    if opening["type"] == "WINDOW":
        sheet.rectangle(x0, y0, x1, y1)
        for step in range(1, sheet.style.window):
            share = step / sheet.style.window
            if along_x:
                sheet.stroke([(x0, y0 + (y1 - y0) * share), (x1, y0 + (y1 - y0) * share)])
            else:
                sheet.stroke([(x0 + (x1 - x0) * share, y0), (x0 + (x1 - x0) * share, y1)])
    elif opening["type"] == "DOOR" and opening["leaf"]:
        hinge, closed, wide = ((opening["leaf"][key]["x"], opening["leaf"][key]["y"]) for key in ("hinge", "closed", "open"))
        sheet.stroke([hinge, wide], width=sheet.line * 2)
        if sheet.style.door == "arc":
            radius = math.dist(hinge, closed)
            a, b = (math.atan2(p[1] - hinge[1], p[0] - hinge[0]) for p in (closed, wide))
            turn = (b - a + math.pi) % math.tau - math.pi
            sheet.stroke([(hinge[0] + radius * math.cos(a + turn * t / 10), hinge[1] + radius * math.sin(a + turn * t / 10))
                          for t in range(11)])


def _piece(sheet: _Sheet, piece: dict) -> None:
    """A plain symbol for a piece of furniture, in its own frame: u along its wall, v out into the room, 0 to 1."""
    corner, along, far, out = ((p["x"], p["y"]) for p in (piece["footprint"][0], piece["footprint"][1],
                                                          piece["footprint"][2], piece["footprint"][3]))
    if math.isclose(math.dist(corner, along), piece["depth"]) and not math.isclose(piece["depth"], piece["width"]):
        along, out = out, along

    def at(u: float, v: float) -> tuple[float, float]:
        return (corner[0] + (along[0] - corner[0]) * u + (out[0] - corner[0]) * v,
                corner[1] + (along[1] - corner[1]) * u + (out[1] - corner[1]) * v)

    def box(u0: float, v0: float, u1: float, v1: float) -> None:
        sheet.stroke([at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)], closed=True)

    def ring(u0: float, v0: float, u1: float, v1: float) -> None:
        sheet.ellipse(*at(u0, v0), *at(u1, v1))

    kind = piece["type"]
    if kind == "TOILET":
        box(0, 0, 1, 0.28)
        ring(0.05, 0.28, 0.95, 1)
        return
    box(0, 0, 1, 1)
    if kind == "BED":
        box(0.08, 0.04, 0.46, 0.2)
        box(0.54, 0.04, 0.92, 0.2)
        sheet.stroke([at(0, 0.28), at(1, 0.28)])
        wide = 450 / piece["width"]
        for end in piece["nightstands"]:
            box(*((-wide, 0, 0, 0.2) if end == "START" else (1, 0, 1 + wide, 0.2)))
    elif kind in ("SOFA", "ARMCHAIR"):
        arm = 150 / piece["width"]
        box(arm, 0.25, 1 - arm, 1)
    elif kind in ("SINK", "BATHTUB"):
        ring(0.12, 0.12, 0.88, 0.88)
    elif kind == "SHOWER":
        sheet.stroke([at(0, 0), at(1, 1)])
        sheet.stroke([at(0, 1), at(1, 0)])
    elif kind in ("OVEN", "COOKTOP"):
        for u, v in ((0.08, 0.1), (0.55, 0.1), (0.08, 0.55), (0.55, 0.55)):
            ring(u, v, u + 0.36, v + 0.34)
    elif kind in ("WASHER", "DISHWASHER"):
        ring(0.15, 0.2, 0.85, 0.9) if kind == "WASHER" else sheet.stroke([at(0.1, 0.85), at(0.9, 0.85)])
    elif kind == "FRIDGE":
        sheet.stroke([at(0, 0.85), at(1, 0.85)])
        sheet.stroke([at(0.5, 0), at(0.5, 0.85)])
    elif kind == "WARDROBE":
        sheet.stroke([at(0, 0.5), at(1, 0.5)])
        count = max(3, int(piece["width"] / 200))
        for hanger in range(1, count):
            sheet.stroke([at(hanger / count, 0.2), at(hanger / count, 0.8)])
    elif kind in ("TABLE", "DESK"):
        seats = {"FRONT": 1, "BACK": 0}
        sides = piece["chairs"] if kind == "TABLE" else ["FRONT"]
        for side in sides:
            if side in seats:
                count = max(1, int(piece["width"] / 650)) if kind == "TABLE" else 1
                deep = 350 / piece["depth"]
                for chair in range(count):
                    u = (chair + 0.5) / count
                    half = 210 / piece["width"]
                    box(u - half, *((1, u + half, 1 + deep) if side == "FRONT" else (-deep, u + half, 0)))
            else:
                deep, half = 350 / piece["width"], 210 / piece["depth"]
                box(*((-deep, 0.5 - half, 0, 0.5 + half) if side == "START" else (1, 0.5 - half, 1 + deep, 0.5 + half)))


def _length(value: float, feet: bool) -> str:
    if not feet:
        return f"{value / 1000:.2f}"
    inches = round(value / 25.4)
    return f"{inches // 12}'{inches % 12}\""


def _dimensions(sheet: _Sheet, model: dict) -> None:
    """Chains of grid distances along the top and the left, with the overall size outside them."""
    xs, ys = model["grid"]["x"], model["grid"]["y"]
    top, left = max(ys) + 900, min(xs) - 900
    tick = 90
    for values, upright in ((xs, False), (ys, True)):
        for level, stops in ((0, values), (550, [min(values), max(values)])):
            if level and len(values) == 2:
                continue
            base = (left - level) if upright else (top + level)
            place = (lambda v, off=0.0, b=base: (b + off, v)) if upright else (lambda v, off=0.0, b=base: (v, b + off))
            sheet.stroke([place(stops[0]), place(stops[-1])])
            for stop in stops:
                sheet.stroke([place(stop, -tick), place(stop, tick)])
            for a, b in zip(stops, stops[1:]):
                if b - a >= 500:
                    sheet.text(*place((a + b) / 2, -200 if upright else 200), _length(b - a, sheet.style.feet), 210, turn=upright)


def _label(sheet: _Sheet, space: dict, pieces: list[dict]) -> None:
    style = sheet.style
    name = WORDS[style.language].get(space["type"], "Terrace")
    area = space["area"] / 1e6
    size = f"{area * 10.764:.0f} sq ft" if style.feet else f"{area:.1f} {'m2' if style.plain_font else 'm²'}"
    lines = {"name": [name], "area": [size], "both": [name, size]}[style.labels]
    b = space["bounds"]
    width, depth = b["maxX"] - b["minX"], b["maxY"] - b["minY"]
    height = min(260, width / (0.62 * max(map(len, lines))), depth / (2 * len(lines)))
    # The clearest of a few places in the room for the words.
    best, spot = None, None
    wide, tall = 0.6 * height * max(map(len, lines)), 1.4 * height * len(lines)
    for u in (0.5, 0.35, 0.65):
        for v in (0.5, 0.35, 0.65, 0.2, 0.8):
            x, y = b["minX"] + width * u, b["minY"] + depth * v
            covered = 0.0
            for piece in pieces:
                px, py = [p["x"] for p in piece["footprint"]], [p["y"] for p in piece["footprint"]]
                covered += (max(0, min(x + wide / 2, max(px)) - max(x - wide / 2, min(px)))
                            * max(0, min(y + tall / 2, max(py)) - max(y - tall / 2, min(py))))
            if best is None or covered < best:
                best, spot = covered, (x, y)
    for index, words in enumerate(lines):
        sheet.text(spot[0], spot[1] + ((len(lines) - 1) / 2 - index) * 1.4 * height, words, height)


def _wear(image: Image.Image, rng: random.Random, paper: tuple[int, int, int]) -> Image.Image:
    """Some pictures come from a scanner or a phone: a small turn, a slant, uneven light, blur and grain."""
    if rng.random() < 0.5:
        return image
    w, h = image.size
    if rng.random() < 0.5:
        image = image.rotate(rng.uniform(-2.5, 2.5), Image.Resampling.BICUBIC, fillcolor=paper)
    else:
        def stray(x: float, y: float) -> tuple[float, float]:
            return x + rng.uniform(-0.03, 0.03) * w, y + rng.uniform(-0.03, 0.03) * h
        corners = (*stray(0, 0), *stray(0, h), *stray(w, h), *stray(w, 0))
        image = image.transform(image.size, Image.Transform.QUAD, corners, Image.Resampling.BICUBIC, fillcolor=paper)
    if rng.random() < 0.6:
        light = Image.linear_gradient("L").rotate(rng.choice((0, 90, 180, 270))).resize(image.size)
        low = rng.randint(170, 225)
        shade = light.point([low + value * (255 - low) // 255 for value in range(256)])
        image = ImageChops.multiply(image, Image.merge("RGB", (shade,) * 3))
    if rng.random() < 0.5:
        image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 1.1)))
    if rng.random() < 0.5:
        state = random.Random(rng.random())
        grain = Image.frombytes("L", (w // 2, h // 2), state.randbytes((w // 2) * (h // 2))).resize(image.size)
        image = Image.blend(image, Image.merge("RGB", (grain,) * 3), rng.uniform(0.02, 0.07))
    return image


def draw(model: dict, seed: int | str, style: Style | None = None, longest: int | None = None, worn: bool = True) -> Image.Image:
    """The plan as a picture, at most `longest` pixels on its long side (768 to 1280 when not given)."""
    rng = random.Random(f"picture/{seed}")
    style = style or random_style(rng)
    longest = longest or rng.choice((768, 896, 1024, 1280))
    sheet = _Sheet(model, style, rng, 2000)
    if style.floors:
        tints = {"BATHROOM": (222, 236, 244), "WC": (222, 236, 244), "KITCHEN": (247, 240, 226), None: (232, 242, 226)}
        for space in model["rooms"]:
            b = space["bounds"]
            sheet.draw.rectangle(sheet.box(b["minX"], b["minY"], b["maxX"], b["maxY"]), fill=tints.get(space["type"], (250, 246, 240)))
    for space in model["terraces"]:
        b = space["bounds"]
        sheet.rectangle(b["minX"], b["minY"], b["maxX"], b["maxY"])
    _walls(sheet, model)
    for opening in model["openings"]:
        _opening(sheet, opening)
    for piece in model["furniture"]:
        _piece(sheet, piece)
    for space in model["rooms"] + model["terraces"]:
        _label(sheet, space, [piece for piece in model["furniture"] if piece["room"] == space["name"]])
    if style.dimensions:
        _dimensions(sheet, model)
    image = sheet.image
    image.thumbnail((longest, longest), Image.Resampling.LANCZOS)
    return _wear(image, rng, style.paper) if worn else image
