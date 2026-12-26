"""Drawing with the mouse: "draw a house with a red roof in Paint", "draw a cat here".

The task AI plans the picture as a few shapes on a grid, the large ones first. The program turns them into strokes, finds the white
sheet and the colours in the window in front, and draws with the real cursor. After each stroke it looks whether something is there:
without ink it takes the pencil and tries again, and what is missing at the end is drawn once more. It never says "drawn" unseen.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import inputs, modes, names, screen, taskbrain, winapi
from .inputs import Control, Interrupted
from .winapi import Rect

if TYPE_CHECKING:
    from typing import Any as _Base  # the agent, whose methods are used here
else:
    _Base = object

Point = tuple[float, float]
GRID = 100
LEAST = 160  # pixels: a smaller sheet is none
INK = 40  # how much a pixel has to change to count as drawn

_ASK = r"^(?:(?:please|now|okay|ok|so|then|hey|sky|can you|could you|i (?:want|need|would like)(?: you)? to|let'?s|use the (?:mouse|cursor) (?:to|and)|(?:open|go to|start) (?P<first>[\w. ]{4,20}?)(?: and| then|,)+)[\s,]+)*"
_PLACES = r"(?:ms |microsoft )?paint(?:\.net| 3d)?|krita|gimp|photoshop|whiteboard|excalidraw|tldraw|js ?paint|sketch ?(?:book|pad)|inkscape|canvas|drawing (?:app|board|page)|this (?:page|window|canvas|board|sheet)|here"
_WISH = re.compile(rf"{_ASK}(?:draw|sketch|paint|doodle)(?: me| us)? (?P<what>.+?)(?:,? (?:in|on|into|onto|with|using) (?:the |my |a |an )?(?P<place>{_PLACES})| (?P<here>here))?(?: (?:for me|please))?$", re.IGNORECASE)
_MORE = re.compile(rf"{_ASK}(?:also\s+)?(?:add|draw|put|give it)\s+(?P<what>.+?)(?:\s+(?:too|as well|to it|to the (?:drawing|picture)))?$", re.IGNORECASE)
_NOT = re.compile(r"\b(?:charts?|graphs?|plots?|diagrams?|flow ?charts?|tables?|maps?|conclusions?|attention|comparisons?|circuits?|schematics?|wireframes?|mock-?ups?|lots|names? from|winners?|up a|money|around|under(?:neath)?|over the|beside|next to the|arrows? (?:to|at|from))\b|^(?:it|this|that|them)\b", re.IGNORECASE)
_HERE = re.compile(r"canvas|drawing (?:app|board|page)|this |here", re.IGNORECASE)

# What buttons are called for one colour, the best first.
COLOURS: dict[str, tuple[tuple[int, int, int], tuple[str, ...]]] = {
    "black": ((0, 0, 0), ("black",)), "grey": ((127, 127, 127), ("grey", "gray", "gray 50", "grey 50", "dark gray", "dark grey", "light gray", "light grey")), "red": ((230, 40, 40), ("red", "dark red")),
    "orange": ((255, 130, 40), ("orange",)), "yellow": ((255, 235, 0), ("yellow", "gold", "light yellow")), "green": ((35, 170, 75), ("green", "dark green", "lime")), "blue": ((60, 90, 215), ("blue", "indigo", "dark blue")),
    "light blue": ((120, 200, 240), ("light blue", "turquoise", "light turquoise", "sky blue", "cyan", "aqua", "blue gray")), "purple": ((160, 70, 165), ("purple", "violet", "lavender")), "pink": ((255, 175, 200), ("pink", "rose")), "brown": ((160, 100, 60), ("brown",)), "white": ((255, 255, 255), ("white",)),
}  # fmt: skip
_PENS = ("brush", "brushes", "paintbrush", "pencil", "pen", "draw", "freehand", "free draw", "marker", "freeform")
_FILLS = ("fill", "fill with color", "fill with colour", "paint bucket", "bucket", "bucket fill", "bucket tool", "paint bucket tool", "flood fill", "fill tool")

_RULES = """You draw a picture with a pencil. A program moves the pencil exactly as you say.
The sheet is a grid: x goes from 0 (left) to 100 (right), y from 0 (top) to 100 (bottom). (50, 50) is the middle.
parts, drawn one after the other:
- shape: "line" (straight from point to point), "curve" (smooth through all its points), "circle" and "box" (points = two opposite corners of the space it fills, so a circle can also be an oval).
- closed "yes": a line or curve goes back to its first point. Needed for everything that is filled.
- One thing is one part: a wall is one box, a roof is one closed line around it, never one line for each side.
- fill: the colour inside, or "none". colour: the colour of its line.
Rules
- First say in "looks" how the thing is built and where each piece sits: what touches what, what is above, left, and in the middle.
- Large pieces first, then what lies on them, small things last. A filled piece is drawn whole before the next one; what is drawn over it stays on top.
- Pieces that belong together touch: the same numbers where they meet. What is symmetric has the same distance to its middle on both sides.
- Use the whole sheet, 5 to 95. As few parts as a good simple drawing needs, at most 24. No letters."""
EXAMPLE = {
    "looks": "A snowman: a large ball at the bottom, a smaller one on it, both around x = 50. A hat sits on the head, eyes and mouth are in the head.",
    "parts": [
        {"name": "body", "shape": "circle", "points": [[28, 48], [72, 92]], "closed": "yes", "fill": "none", "colour": "black"},
        {"name": "head", "shape": "circle", "points": [[36, 20], [64, 48]], "closed": "yes", "fill": "none", "colour": "black"},
        {"name": "hat", "shape": "line", "points": [[32, 22], [68, 22], [68, 18], [60, 18], [60, 6], [40, 6], [40, 18], [32, 18]], "closed": "yes", "fill": "black", "colour": "black"},
        {"name": "left eye", "shape": "circle", "points": [[43, 29], [46, 32]], "closed": "yes", "fill": "none", "colour": "black"},
        {"name": "right eye", "shape": "circle", "points": [[54, 29], [57, 32]], "closed": "yes", "fill": "none", "colour": "black"},
        {"name": "mouth", "shape": "curve", "points": [[43, 39], [50, 43], [57, 39]], "closed": "no", "fill": "none", "colour": "red"},
    ],
}
_FORM: dict[str, Any] = {
    "type": "object",
    "properties": {
        "looks": {"type": "string", "maxLength": 500},
        "parts": {
            "type": "array", "minItems": 1, "maxItems": 24, "example": '{"name": "head", "shape": "circle", "points": [[36, 20], [64, 48]], "closed": "yes", "fill": "none", "colour": "black"}',
            "items": {"type": "object", "properties": {
                "name": {"type": "string", "maxLength": 40}, "shape": {"type": "string", "enum": ["line", "curve", "circle", "box"]}, "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}, "minItems": 2, "maxItems": 30},
                "closed": {"type": "string", "enum": ["yes", "no"]}, "fill": {"type": "string", "enum": ["none", *COLOURS]}, "colour": {"type": "string", "enum": list(COLOURS)},
            }, "required": ["name", "shape", "points", "closed", "fill", "colour"]},
        },
    },
    "required": ["looks", "parts"],
}  # fmt: skip


_WHERE = "apart from what is there"
_MORE_FORM: dict[str, Any] = {  # for something that is added
    "type": "object",
    "properties": {"looks": _FORM["properties"]["looks"], "goes": {"type": "string", "enum": [_WHERE, "on or at what is there"]}, "parts": _FORM["properties"]["parts"]},
    "required": ["looks", "goes", "parts"],
}


@dataclass(frozen=True, slots=True)
class Wish:
    what: str
    place: str  # "" = where one can draw in front, else Paint
    more: bool = False  # to the drawing that is there


@dataclass(frozen=True, slots=True)
class Stroke:
    name: str
    points: tuple[Point, ...]
    colour: str = "black"
    fill: str = "none"
    closed: bool = False


@dataclass(slots=True)
class Drawing:
    """What was drawn, and where on the screen the grid lies."""

    window: int
    frame: Rect
    around: Rect  # the window at that time
    strokes: list[Stroke] = field(default_factory=list)
    sheet: Rect | None = None

    def range(self) -> tuple[float, float, float, float]:
        """The part of the grid that lies on the sheet: left, top, right, bottom."""
        f, s = self.frame, self.sheet or self.frame
        return ((s.left - f.left) / f.width * GRID, (s.top - f.top) / f.height * GRID, (s.right - f.left) / f.width * GRID, (s.bottom - f.top) / f.height * GRID)


def wish(text: str) -> Wish | None:
    t = " ".join(text.split()).strip(" .!?")
    if (m := _WISH.match(t)) is None or _NOT.search(m["what"]):
        return None
    first = " ".join((m["first"] or "").lower().split())
    place = (m["place"] or m["here"] or (first if re.fullmatch(_PLACES, first) else "")).lower()
    if first and not place:
        return None  # in a program that is no drawing program
    if re.match(r"paint\b", re.sub(_ASK, "", t, flags=re.IGNORECASE), re.IGNORECASE) and not place:
        return None  # "paint the wall red"
    if re.search(r"\b(?:in|into|on|with) (?:the |my |a )?(?:word|excel|powerpoint|blender|canva|figma|google|notepad|slide|document|cell)\b", t, re.IGNORECASE):
        return None
    return Wish(m["what"], "here" if place and _HERE.search(place) else place)


# ----------------------------------------------------------------- the strokes


def strokes_of(rows: Any) -> list[Stroke]:
    found = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        points = [(min(max(float(p[0]), 0), GRID), min(max(float(p[1]), 0), GRID)) for p in r.get("points") or [] if isinstance(p, list) and len(p) == 2 and all(isinstance(c, int | float) for c in p)]
        if len(points) < 2:
            continue
        shape, closed = str(r.get("shape")), str(r.get("closed")) == "yes" or str(r.get("fill") or "none") != "none"
        if shape in ("circle", "box"):
            (x1, y1), (x2, y2) = points[0], points[1]
            closed = True
            if shape == "circle" and min(abs(x2 - x1), abs(y2 - y1)) < 0.12 * max(abs(x2 - x1), abs(y2 - y1)):  # the two ends of its middle line, not two corners
                half, x, y = max(abs(x2 - x1), abs(y2 - y1)) / 2, (x1 + x2) / 2, (y1 + y2) / 2
                x1, y1, x2, y2 = x - half, y - half, x + half, y + half
            if shape == "box":
                points = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
            else:
                points = [((x1 + x2) / 2 + abs(x2 - x1) / 2 * math.sin(a * math.pi / 18), (y1 + y2) / 2 - abs(y2 - y1) / 2 * math.cos(a * math.pi / 18)) for a in range(36)]
        elif shape == "curve" and len(points) > 2:
            points = smooth(points, closed)
        if closed and points[0] != points[-1]:
            points.append(points[0])
        fill, colour = str(r.get("fill") or "none"), str(r.get("colour") or "black")
        found.append(Stroke(str(r.get("name") or "part")[:40], tuple(points), colour if colour in COLOURS else "black", fill if fill in COLOURS else "none", closed))
    return found


_COLOURED = re.compile(rf"\b(?:(?:dark|light|bright) )?(?P<colour>{'|'.join(sorted(COLOURS, key=len, reverse=True))}) (?P<thing>[a-z]{{3,}})\b", re.IGNORECASE)


def as_said(strokes: Sequence[Stroke], what: str) -> tuple[list[Stroke], list[str]]:
    """What the user gave a colour is filled with it. A thing that was planned as one line for each side becomes one shape. And what still does not fit."""
    out, wrong = list(strokes), []
    for m in _COLOURED.finditer(what):
        colour, thing = m["colour"].lower(), m["thing"].lower().rstrip("s")
        own = [s for s in out if thing in s.name.lower()]
        if any(s.fill == colour for s in own):
            continue
        whole = [s for s in own if s.closed and _area(s.points) > 1]
        if whole:
            new = max(whole, key=lambda s: _area(s.points))
            out[out.index(new)] = replace(new, fill=colour)
        elif own and (around := _joined([s.points for s in own])) and _area(around) > 1:
            out[out.index(own[0])] = Stroke(thing, (*around, around[0]), "black", colour, True)
            out = [s for s in out if s not in own]
        elif own:
            wrong.append(f"“{own[0].name}” has to be {colour}, so it has to be one closed shape with fill {colour}")
        else:
            wrong.append(f"there is no part “{thing}” that is {colour}")
    return out, wrong


def _area(points: Sequence[Point]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, (*points[1:], points[0]), strict=True))) / 2


def _joined(lines: Sequence[Sequence[Point]], near: float = 2.0) -> list[Point]:
    """Lines that meet at their ends, as one way around; [] if they do not hang together."""
    left = [list(line) for line in lines if len(line) > 1]
    way = left.pop(0) if left else []
    while left:
        for line in left:
            if math.dist(way[-1], line[-1]) <= near or math.dist(way[0], line[0]) <= near and math.dist(way[-1], line[0]) > near:
                line = line[::-1]
            if math.dist(way[-1], line[0]) <= near:
                way += line[1:]
            elif math.dist(way[0], line[-1]) <= near:
                way = line[:-1] + way
            else:
                continue
            left = [x for x in left if x not in (line, line[::-1])]
            break
        else:
            return []
    return way


def smooth(points: Sequence[Point], closed: bool, each: int = 8) -> list[Point]:
    """A smooth line through all the points (Catmull-Rom)."""
    p = list(points)
    if closed and p[0] == p[-1]:
        p.pop()
    n = len(p)
    at = (lambda i: p[i % n]) if closed else (lambda i: p[min(max(i, 0), n - 1)])
    out: list[Point] = []
    for i in range(n if closed else n - 1):
        a, b, c, d = at(i - 1), at(i), at(i + 1), at(i + 2)
        for k in range(each):
            t = k / each
            out.append(tuple(0.5 * (2 * b[j] + (c[j] - a[j]) * t + (2 * a[j] - 5 * b[j] + 4 * c[j] - d[j]) * t * t + (3 * b[j] - a[j] - 3 * c[j] + d[j]) * t**3) for j in (0, 1)))  # type: ignore[arg-type]
    if not closed:
        out.append(p[-1])
    return out


def on_screen(points: Sequence[Point], frame: Rect) -> list[tuple[int, int]]:
    return [(round(frame.left + x / GRID * frame.width), round(frame.top + y / GRID * frame.height)) for x, y in points]


# ------------------------------------------------------------------- the sheet


def sheet(image: Image.Image, within: tuple[int, int, int, int] | None = None, block: int = 8) -> tuple[int, int, int, int] | None:
    """The largest empty rectangle of one light colour in the picture; one of another colour if there is no light one."""
    whole = np.asarray(image.convert("RGB"), dtype=np.int16)
    left, top, right, bottom = within or (0, 0, image.width, image.height)
    pixels = whole[top:bottom, left:right]
    rows, columns = pixels.shape[0] // block, pixels.shape[1] // block
    if rows < 4 or columns < 4:
        return None
    tiles = pixels[: rows * block, : columns * block].reshape(rows, block, columns, block, 3)
    low, high = tiles.min(axis=(1, 3)), tiles.max(axis=(1, 3))
    even = (high - low).max(axis=2) <= 6
    best: tuple[float, tuple[int, int, int, int]] | None = None
    colours, counts = np.unique(low[even] // 8, axis=0, return_counts=True)
    for colour in colours[np.argsort(-counts)[:4]]:
        fits = even & (np.abs(low - (colour * 8 + 4)).max(axis=2) <= 8)
        heights = np.zeros(columns, dtype=int)
        for r in range(rows):
            heights = np.where(fits[r], heights + 1, 0)
            stack: list[int] = []
            for c in range(columns + 1):  # the largest rectangle below a skyline
                h = heights[c] if c < columns else 0
                while stack and heights[stack[-1]] >= h:
                    tall = int(heights[stack.pop()])
                    start = stack[-1] + 1 if stack else 0
                    wide = c - start
                    points = tall * wide * min(1.0, 2.5 * min(tall, wide) / max(tall, wide, 1)) * (4 if colour.min() >= 30 else 1)
                    if tall * block >= LEAST and wide * block >= LEAST and (best is None or points > best[0]):
                        best = points, (left + start * block, top + (r - tall + 1) * block, left + c * block, top + (r + 1) * block)
                stack.append(c)
    return best[1] if best else None


def swatch(image: Image.Image, colour: tuple[int, int, int], leave: tuple[int, int, int, int]) -> tuple[tuple[int, int], tuple[int, int, int]] | None:
    """The middle of a small square of this colour outside the sheet, and its exact colour: a palette whose colours have no names."""
    pixels = np.asarray(image.convert("RGB"), dtype=np.int32)
    far = np.sqrt(((pixels - np.array(colour)) ** 2).sum(axis=2))
    fits = far < 75
    fits[leave[1] : leave[3], leave[0] : leave[2]] = False
    side = 9
    summed = np.pad(fits.astype(np.int32).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    whole = summed[side:, side:] - summed[:-side, side:] - summed[side:, :-side] + summed[:-side, :-side] == side * side
    best: tuple[float, tuple[int, int], tuple[int, int, int]] | None = None
    for _ in range(60):
        if not whole.any():
            break
        y, x = (int(i) for i in np.unravel_index(whole.argmax(), whole.shape))
        cy, cx = y + side // 2, x + side // 2
        ends = []
        for line, at in ((fits[cy], cx), (fits[:, cx], cy)):
            a = b = at
            while a > 0 and line[a - 1]:
                a -= 1
            while b < len(line) - 1 and line[b + 1]:
                b += 1
            ends += [a, b]
        x1, x2, y1, y2 = ends
        whole[max(0, y1 - side) : y2 + 1, max(0, x1 - side) : x2 + 1] = False
        wide, tall = x2 - x1 + 1, y2 - y1 + 1
        piece = pixels[y1 : y2 + 1, x1 : x2 + 1]
        if side <= wide <= 60 and side <= tall <= 60 and max(wide, tall) < 2 * min(wide, tall):
            middle = np.median(piece.reshape(-1, 3), axis=0)
            distance = float(np.sqrt(((middle - np.array(colour)) ** 2).sum()))
            if best is None or distance < best[0] - 1:
                best = distance, ((x1 + x2) // 2, (y1 + y2) // 2), (int(middle[0]), int(middle[1]), int(middle[2]))
    return best[1:] if best else None


FILLS = 0.74  # this much of the sheet, along its tighter side


def frame_in(space: Rect, strokes: Sequence[Stroke]) -> Rect:
    """Where the grid lies, so that the picture is large, keeps its shape, and leaves room for what the user wants beside it later."""
    xs, ys = [p[0] for s in strokes for p in s.points], [p[1] for s in strokes for p in s.points]
    wide, tall = max(max(xs) - min(xs), 1), max(max(ys) - min(ys), 1)
    unit = min(space.width * FILLS / wide, space.height * FILLS / tall)
    left = space.left + space.width / 2 - (min(xs) + wide / 2) * unit
    top = space.top + space.height / 2 - (min(ys) + tall / 2) * unit
    return Rect(round(left), round(top), round(left + GRID * unit), round(top + GRID * unit))


def _free(old: Drawing) -> str:
    """Where nothing is drawn yet, in words."""
    left, top, right, bottom = old.range()
    xs, ys = [p[0] for s in old.strokes for p in s.points], [p[1] for s in old.strokes for p in s.points]
    places = [("on the left", left, min(xs), top, bottom), ("on the right", max(xs), right, top, bottom), ("above", left, right, top, min(ys)), ("below", left, right, max(ys), bottom)]
    said = [f"{name}: x {a + 2:.0f} to {b - 2:.0f}, y {c + 2:.0f} to {d - 2:.0f}" for name, a, b, c, d in places if b - a > 14 and d - c > 14]
    return "\nStill empty: " + "; ".join(said) + ". What is not a part of the things that are there, such as the sun, a tree or a cloud, goes into an empty place." if said else ""


def _bounds(s: Stroke) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in s.points], [p[1] for p in s.points]
    return min(xs), min(ys), max(xs), max(ys)


def _first(s: Stroke) -> str:
    return (names.plain(s.name.replace("_", " ")).split() or [""])[0]


def only_asked(new: Sequence[Stroke], old: Sequence[Stroke], what: str) -> list[Stroke]:
    """"Add a sun" is a sun. What is drawn in the same place already goes, and so does a tree that nobody asked for and that touches nothing of the sun."""
    there = [_bounds(s) for s in old]
    fresh = [s for s in new if not any(all(abs(a - b) <= 3 for a, b in zip(_bounds(s), t, strict=True)) for t in there)]
    wanted = {w.rstrip("s") for w in names.plain(what).split() if len(w) > 2}
    own = [s for s in fresh if wanted & {w.rstrip("s") for w in names.plain(s.name.replace("_", " ")).split()}]
    if not own:
        return fresh
    kept, grows = list(own), True
    while grows:
        grows = False
        for s in fresh:
            a = _bounds(s)
            if s not in kept and (_first(s) in {_first(k) for k in kept} or any(a[0] <= b[2] + 1 and b[0] <= a[2] + 1 and a[1] <= b[3] + 1 and b[1] <= a[3] + 1 for b in map(_bounds, kept))):  # it touches it, or is one more of the same: a ray
                kept.append(s)
                grows = True
    return [s for s in fresh if s in kept]


_PLACE = re.compile(r"\b(?:on|in|at|over|onto|into|across|through|under|behind|before|front|above|below|beside|next|between|around|inside|to|near)\b", re.IGNORECASE)


def _shared(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _across(new: Sequence[Stroke], old: Sequence[Stroke], what: str) -> bool:
    """Does one shape of it lie half over the wall and half over the roof? A door lies in one part and a chimney at one; what lies across two is in the way, unless the user named the place."""
    if _PLACE.search(what):
        return False
    size = {b: max((b[2] - b[0]) * (b[3] - b[1]), 1e-6) for b in map(_bounds, [*old, *new])}
    for shape in (_bounds(s) for s in new if s.closed):
        under = [b for b in map(_bounds, old) if _shared(shape, b) > 0.15 * size[shape]]
        if any(_shared(a, b) < 0.2 * min(size[a], size[b]) for i, a in enumerate(under) for b in under[i + 1 :]):
            return True
    return False


def _something_else(new: Sequence[Stroke], old: Sequence[Stroke], what: str) -> list[str]:
    """A small AI that is asked for a sun may plan the house once more. If no part is called after what was asked, and some are called like what is there, that is so."""
    own = {w.rstrip("s") for s in new for w in names.plain(s.name.replace("_", " ")).split()}
    there = {w.rstrip("s") for s in old for w in names.plain(s.name.replace("_", " ")).split() if len(w) > 2}
    asked = {w.rstrip("s") for w in names.plain(what).split() if len(w) > 2}
    return [f"these are the parts that are there already, and none of them is {what}; plan only {what}"] if own & there and not own & asked else []


def on_the_sheet(new: Sequence[Stroke], old: Sequence[Stroke], room: tuple[float, float, float, float], apart: bool = False) -> list[Stroke]:
    """What was planned beside the sheet is moved onto it, where the least is drawn, as near to its place as that goes. ``apart``: so is what covers something it does not belong to."""

    def bounds(strokes: Sequence[Stroke]) -> tuple[float, float, float, float]:
        xs, ys = [p[0] for s in strokes for p in s.points], [p[1] for s in strokes for p in s.points]
        return min(xs), min(ys), max(xs), max(ys)

    x1, y1, x2, y2 = bounds(new)
    left, top, right, bottom = room[0] + 2, room[1] + 2, room[2] - 2, room[3] - 2
    there = [bounds([s]) for s in old]
    covers = sum(max(0.0, min(x2, b[2]) - max(x1, b[0])) * max(0.0, min(y2, b[3]) - max(y1, b[1])) for b in there) > 0.05 * max(x2 - x1, 1) * max(y2 - y1, 1)
    if x1 >= left and y1 >= top and x2 <= right and y2 <= bottom and not (apart and covers):
        return list(new)
    best: tuple[float, float, float, float] | None = None
    for size in (1.0, 0.8, 0.6, 0.45, 0.3, 0.2, 0.14) if apart else (1.0, 0.8, 0.6, 0.45, 0.3):
        wide, tall = max(x2 - x1, 1) * size, max(y2 - y1, 1) * size
        if wide > right - left or tall > bottom - top:
            continue
        for i in range(13):
            for j in range(13):
                x, y = left + (right - left - wide) * i / 12, top + (bottom - top - tall) * j / 12
                over = sum(max(0.0, min(x + wide, b[2]) - max(x, b[0])) * max(0.0, min(y + tall, b[3]) - max(y, b[1])) for b in there) / (wide * tall)
                bad = (1500 if apart else 300) * over + math.dist((x + wide / 2, y + tall / 2), ((x1 + x2) / 2, (y1 + y2) / 2)) + 60 * (1 - size)
                if best is None or bad < best[0]:
                    best = (bad, x, y, size)
    if best is None:
        return list(new)
    _, x, y, size = best
    return [replace(s, points=tuple((x + (p[0] - x1) * size, y + (p[1] - y1) * size) for p in s.points)) for s in new]


def changed(before: Image.Image, after: Image.Image) -> np.ndarray[Any, Any]:
    return np.asarray(ImageChops.difference(before.convert("RGB"), after.convert("RGB"))).max(axis=2) > INK  # type: ignore[no-any-return]


def drawn(ink: np.ndarray[Any, Any], points: Sequence[tuple[int, int]], at: tuple[int, int], near: int = 5) -> float:
    """How much of a stroke is really there: the share of its places with ink close by."""
    hits = total = 0
    for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
        for i in range(n := max(1, round(max(abs(x2 - x1), abs(y2 - y1)) / 6))):
            x, y = round(x1 + (x2 - x1) * i / n) - at[0], round(y1 + (y2 - y1) * i / n) - at[1]
            if 0 <= y < ink.shape[0] and 0 <= x < ink.shape[1]:
                total += 1
                hits += bool(ink[max(0, y - near) : y + near + 1, max(0, x - near) : x + near + 1].any())
    return hits / total if total else 0.0


def inside(picture: Image.Image, points: Sequence[tuple[int, int]], at: tuple[int, int]) -> tuple[tuple[int, int], np.ndarray[Any, Any]] | None:
    """A place well inside a closed shape where nothing is drawn yet, and the space of the shape."""
    mask = Image.new("L", picture.size, 0)
    ImageDraw.Draw(mask).polygon([(x - at[0], y - at[1]) for x, y in points], fill=255)
    space, pixels = np.asarray(mask) > 0, np.asarray(picture.convert("RGB"), dtype=np.int16)
    if space.sum() < 60:
        return None
    colours, counts = np.unique(pixels[space] // 16, axis=0, return_counts=True)
    free = space & (np.abs(pixels - (colours[counts.argmax()] * 16 + 8)).max(axis=2) <= 16)
    ys, xs = np.nonzero(space)
    x0, y0 = int(xs.min()), int(ys.min())
    left = Image.fromarray((np.pad(free[y0 : ys.max() + 1, x0 : xs.max() + 1], 1) * 255).astype(np.uint8))  # with an edge around it, that counts as drawn
    while True:
        smaller = left.filter(ImageFilter.MinFilter(5))
        if smaller.getbbox() is None:
            break
        left = smaller
    ys, xs = np.nonzero(np.asarray(left))
    if not len(xs):
        return None
    middle = len(xs) // 2
    return (int(xs[middle]) + x0 - 1 + at[0], int(ys[middle]) + y0 - 1 + at[1]), space


# ------------------------------------------------------------------ the agent


class Sketching(_Base):
    """Mixed into the agent."""

    _drawing: Drawing | None = None

    def _sketch_wish(self, task: str) -> Wish | None:
        if self.mode != modes.DRIVE:
            return None
        if (d := self._drawing) and (m := _MORE.match(" ".join(task.split()).strip(" .!?"))) and not _NOT.search(m["what"]) and (self.host.target_window() or winapi.root_window(winapi.foreground_window())) == d.window:
            return Wish(m["what"], "here", True)
        return wish(task)

    def _sketch(self, w: Wish, control: Control, steps: list[str]) -> Any:
        from .agent import RunResult

        mind = self._task_brain()
        if mind is None:
            return RunResult(f"For drawing I need a capable AI. {taskbrain.about(self.settings)} See Settings, Tasks.", False, steps)
        now = self._to_a_sheet(w, control)
        old = self._drawing if w.more and self._drawing and self._drawing.around == now.window_rect else None
        self.host.status(f"{mind.title} plans the drawing…")
        there = "ALREADY DRAWN, do not draw it again. The new parts have to fit to it:\n" + "\n".join(f"{s.name}: x {min(p[0] for p in s.points):.0f} to {max(p[0] for p in s.points):.0f}, y {min(p[1] for p in s.points):.0f} to {max(p[1] for p in s.points):.0f}" for s in old.strokes) + "\nThe sheet goes from x {:.0f} to {:.0f} and y {:.0f} to {:.0f} now; nothing may lie outside.".format(*(old.range()[i] for i in (0, 2, 1, 3))) + _free(old) if old else ""
        asks = f"{there}\n\nDraw only this now: {w.what}. Every part belongs to it and is called after it." if old else f"Draw: {w.what}"
        form = _MORE_FORM if old else _FORM
        with control.thinking():
            answer = mind.decide([{"role": "system", "content": f"{_RULES}\n\nEXAMPLE, a snowman:\n{taskbrain.json.dumps(EXAMPLE)}"}, {"role": "user", "content": asks}], form, lambda: control.stopped, 2600, deep=mind.online)
            strokes, wrong = as_said(strokes_of(answer["parts"]), w.what)
            wrong += _something_else(strokes, old.strokes if old else (), w.what)
            if wrong and strokes:
                self.host.status(f"Checked the plan: {wrong[0]}. {mind.title} corrects it…")
                again = mind.decide([{"role": "system", "content": _RULES}, {"role": "user", "content": f"{asks}\n\nYou planned: {taskbrain.json.dumps(answer['parts'])}\n\nWRONG: {'; '.join(wrong)}. Plan it again, whole."}], form, lambda: control.stopped, 2600, deep=mind.online)
                better, still = as_said(strokes_of(again["parts"]), w.what)
                still += _something_else(better, old.strokes if old else (), w.what)
                if better and len(still) < len(wrong):
                    strokes, wrong, answer = better, still, again
        if other := _something_else(strokes, old.strokes if old else (), w.what):
            return RunResult(f"I drew nothing: {mind.title} planned what is there already, and not “{w.what}”. Please say it again in other words.", False, [*steps, *other])
        if old and strokes:
            strokes = only_asked(strokes, old.strokes, w.what)
        if old:  # a small AI plans the whole picture once more: what is there stays as it is
            there_already = {s.name.lower() for s in old.strokes}
            own = {n.split()[0] for x in there_already if (n := names.plain(x))}  # "roof left" belongs to the roof that is there
            strokes = [s for s in strokes if (s.name.lower() not in there_already and (names.plain(s.name).split() or [""])[0] not in own) or names.plain(s.name).split()[0] in names.plain(w.what).split()]
            strokes = on_the_sheet(strokes, old.strokes, old.range(), str(answer.get("goes")) == _WHERE or _across(strokes, old.strokes, w.what)) if strokes else strokes
        if not strokes:
            return RunResult("The task AI planned no drawing that I can use.", False, steps)
        self._expected = now.window.hwnd
        self._ensure_target()
        now, _ = self._until(lambda o: _button(o, _PENS), control, 4)  # a browser tells what is on a page only a few seconds after it is asked for the first time
        space = None
        if old:
            frame = old.frame
        else:
            space = self._sheet_of(now)
            if space is None:
                return RunResult(f"I see no empty sheet to draw on in “{now.window.title[:50]}”. Open a new one and say it again.", False, steps)
            frame = frame_in(space, strokes)
        drawing = old or Drawing(now.window.hwnd, frame, now.window_rect, sheet=space)
        missing, plain, unfilled = self._draw_all(strokes, frame, now, control)
        if missing is None:
            return RunResult(f"The mouse leaves no line in “{now.window.title[:50]}”, so nothing is drawn. Take a pencil or brush there and say it again.", False, steps)
        done = [s for s in strokes if s.name not in missing]
        drawing.strokes += done
        self._drawing = drawing
        steps.append(f"drew {len(done)} of {len(strokes)} parts")
        lines = [f"Drawn: {', '.join(dict.fromkeys(s.name for s in done))}." if done else "Nothing of it is on the sheet."]
        lines += [f"Not on the sheet, though I tried twice: {', '.join(missing)}."] if missing else []
        lines += [f"I found no {', '.join(plain)} here, so that has another colour."] if plain else []
        lines += [f"Not as you said: {'; '.join(wrong)}."] if wrong else []
        lines += [f"Not filled: {', '.join(unfilled)}."] if unfilled else []
        return RunResult(" ".join(lines), bool(done) and not missing, steps)

    def _to_a_sheet(self, w: Wish, control: Control) -> screen.Observation:
        """The window to draw in: the one in front if one can draw there, the one that was named, else Paint."""
        now = self._observe()
        if w.place == "here" or not w.place and _button(now, _PENS) is not None and self._sheet_of(now) is not None:
            self._expected = now.window.hwnd
            return now
        self._to_program(w.place or "Paint", control)
        control.sleep(0.6)
        return self._observe()

    def _sheet_of(self, now: screen.Observation) -> Rect | None:
        """Where it is empty, in pixels of the screen. A window that says where its canvas is, is believed."""
        area = now.window_rect
        told = max((e.rect for e in now.elements if re.search(r"canvas|drawing|sheet", f"{e.name} {e.automation_id} {e.class_name}", re.IGNORECASE) and e.rect.width > LEAST and e.rect.height > LEAST), key=lambda r: r.width * r.height, default=None)
        for within in (told, None) if told else (None,):
            box = (max(0, within.left - area.left), max(0, within.top - area.top), min(area.width, within.right - area.left), min(area.height, within.bottom - area.top)) if within else None
            if found := sheet(now.screenshot(), box):
                return Rect(found[0] + area.left, found[1] + area.top, found[2] + area.left, found[3] + area.top)
        return None

    def _draw_all(self, strokes: list[Stroke], frame: Rect, now: screen.Observation, control: Control) -> tuple[list[str] | None, list[str], list[str]]:
        """What is missing at the end (None: the mouse leaves no ink at all), colours without a button, and what was not filled."""
        area, at = now.window_rect, (now.window_rect.left, now.window_rect.top)
        clean = screen.grab(area)
        pen = next((e for e in now.elements if e.selected and _called(e, _PENS)), None) or _button(now, _PENS)
        bucket = _button(now, _FILLS)
        plain: list[str] = []
        unfilled: list[str] = []
        colour = ""

        shown: dict[str, tuple[int, int, int]] = {}  # colours that were found by looking, and how they look
        sheet_there = (max(0, frame.left - at[0]), max(0, frame.top - at[1]), max(0, frame.right - at[0]), max(0, frame.bottom - at[1]))

        def press(place: tuple[int, int]) -> None:
            self._ensure_target()
            self.host.point(*place)
            inputs.click(*place, control)
            control.sleep(0.12)

        def take(e: screen.Element | None) -> None:
            if e is not None:
                press(e.center)

        def paint(wanted: str) -> bool:
            nonlocal colour
            if wanted == colour:
                return True
            if (e := _button(now, COLOURS[wanted][1])) is not None:
                take(e)
            elif wanted == "black" and not colour:
                return False  # every program starts with it
            elif found := swatch(clean, COLOURS[wanted][0], sheet_there):
                press((found[0][0] + at[0], found[0][1] + at[1]))
                shown[wanted] = found[1]
            else:
                if wanted not in plain:
                    plain.append(wanted)
                return False
            colour = wanted
            return True

        def right_colour(wanted: str, new: np.ndarray[Any, Any], picture: Image.Image) -> None:
            """A colour that was only recognised by its look: did the program take it?"""
            if wanted in shown and wanted == colour and new.any():
                seen = np.median(np.asarray(picture.convert("RGB"), dtype=np.int32)[new], axis=0)
                if np.abs(seen - np.array(shown[wanted])).max() > 70 and wanted not in plain:
                    plain.append(wanted)

        def line(s: Stroke) -> bool:
            points = on_screen(s.points, frame)
            before = screen.grab(area)
            for _ in range(3):
                self._ensure_target()
                try:
                    inputs.draw(points, control)
                    break
                except Interrupted:  # the user moved the mouse in the middle of the line
                    self._ensure_target()
                    inputs.press("ctrl+z", control)
            control.sleep(0.06)
            after = screen.grab(area)
            new = changed(before, after)
            right_colour(s.colour, new, after)
            return drawn(new, points, at) > 0.5

        for i, s in enumerate(strokes):
            self.host.status(f"Drawing {s.name}…")
            paint(s.colour)
            if not line(s) and i == 0:
                take(pen)  # something else was in the hand
                if not line(s):
                    return None, plain, unfilled
            if s.fill != "none" and s.fill != "white":
                if bucket is None or not self._fill(s, frame, area, bucket, paint, take, right_colour, control):
                    unfilled.append(s.name)
                if bucket is not None:
                    take(pen)
        for again in (True, False):
            ink = changed(clean, screen.grab(area))
            missing = [s for s in strokes if s.colour != "white" and drawn(ink, on_screen(s.points, frame), at) < 0.6]
            if not missing or not again:
                break
            for s in missing:
                paint(s.colour)
                line(s)
        return [s.name for s in missing], plain, unfilled

    def _fill(self, s: Stroke, frame: Rect, area: Rect, bucket: screen.Element, paint: Any, take: Any, right_colour: Any, control: Control) -> bool:
        """Pour the colour in, and look where it went. If it ran out of the shape, it is taken back."""
        points, at = on_screen(s.points, frame), (area.left, area.top)
        before = screen.grab(area)
        found = inside(before, points, at)
        if found is None or not paint(s.fill):
            return False
        place, space = found
        take(bucket)
        self._ensure_target()
        inputs.click(*place, control)
        control.sleep(0.25)
        after = screen.grab(area)
        new = changed(before, after)
        right_colour(s.fill, new & space, after)
        around = np.asarray(Image.fromarray((space * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(15))) > 0
        canvas = np.zeros_like(space)
        canvas[max(0, frame.top - at[1]) : frame.bottom - at[1], max(0, frame.left - at[0]) : frame.right - at[0]] = True
        if (new & ~around & canvas).sum() > 0.3 * space.sum():
            inputs.press("ctrl+z", control)
            control.sleep(0.15)
            return False
        return bool((new & space).sum() > 0.05 * space.sum())


def _called(e: screen.Element, wanted: Sequence[str]) -> bool:
    said = re.sub(r"\b(?:tool|colou?r|select|use|the|stroke|shortcut|[a-z0-9])\b(?!\s*50)", " ", names.plain(e.name)).split()
    return " ".join(said) in wanted or names.plain(e.name) in wanted


def _button(now: screen.Observation, wanted: Sequence[str]) -> screen.Element | None:
    """The button with one of these names, the first name first."""
    found = [e for e in now.elements if not e.editable and e.kind.lower() not in ("text", "window", "group", "image", "pane", "document") and e.name and e.rect.width > 4 and e.rect.height > 4 and _called(e, wanted)]
    return min(found, key=lambda e: next((i for i, w in enumerate(wanted) if w in names.plain(e.name)), 99), default=None)
