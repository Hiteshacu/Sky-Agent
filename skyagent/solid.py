"""Real objects out of simple shapes: a plan with named measurements becomes a solid, and what is wrong with it is computed.

A plan is a list of values ("wall" = 2 mm) and of parts (a box, a cylinder, letters ...) that are added or taken away one
after the other. The AI writes the plan, never program code: a wrong command is not possible, every size can be changed
later, and whether the thing holds together, fits and has its holes is measured here and not believed.
"""

from __future__ import annotations

import ast
import math
import operator
import os
import re
import struct
import zipfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image, ImageDraw

if TYPE_CHECKING:
    from manifold3d import Manifold

SHAPES = ("box", "cylinder", "cone", "ball", "ring", "outline", "turned", "text")
DOES = ("add", "cut", "holds")
Three = tuple[float, float, float]
MATERIALS = ("plastic", "metal", "glass", "wood", "rubber")
FINE = 96  # corners of a circle; a multiple of 4, so that its size is exact
# Everything is made facing up, then turned: (degrees, which sizes are its width, its height and its depth)
FACES: dict[str, tuple[Three, tuple[int, int, int]]] = {
    "up": ((0, 0, 0), (0, 1, 2)), "down": ((0, 180, 0), (0, 1, 2)), "front": ((90, 0, 0), (0, 2, 1)),
    "back": ((90, 0, 180), (0, 2, 1)), "right": ((90, 0, 90), (1, 2, 0)), "left": ((90, 0, -90), (1, 2, 0)),
}  # fmt: skip
THINNEST = 0.8  # mm; thinner walls break, and most printers cannot make them
BIGGEST = 20_000.0  # mm
MOST_COPIES = 400
TOUCH = 0.02  # mm
WAYS = {"right": (1, 0, 0), "left": (-1, 0, 0), "the back": (0, 1, 0), "the front": (0, -1, 0), "above": (0, 0, 1), "below": (0, 0, -1)}


@dataclass(frozen=True, slots=True)
class Value:
    """One measurement with a name. ``source``: "user", "page 2", "chosen" (the AI thought it fits) or "computed"."""

    name: str
    size: str  # a number in mm, or a formula with other names
    what: str = ""
    source: str = "chosen"


@dataclass(frozen=True, slots=True)
class Part:
    name: str
    does: str = "add"
    body: str = "body"  # pieces with another colour, or that come off, are bodies of their own
    shape: str = "box"
    size: tuple[str, str, str] = ("10", "10", "10")  # as it stands in the end: x, y, z
    at: tuple[str, str, str] = ("0", "0", "0")  # its middle in x and y, its lowest point in z
    faces: str = "up"  # the way the round face of a cylinder, the top of a cone or the front of letters looks
    round: str = "0"  # radius of the corners, seen from where it faces
    soft: str = "0"  # radius of all edges
    turn: tuple[str, str, str] = ("0", "0", "0")  # degrees around x, y, z
    copies: str = "1"
    step: tuple[str, str, str] = ("0", "0", "0")  # from one copy to the next
    around: bool = False  # the copies stand in a circle around the z axis
    top: str = "0"  # a cone: width of its upper end; a rest: how thick is what leans on it
    points: tuple[tuple[float, float], ...] = ()  # outline: corners; turned: (distance from the middle, height)
    words: str = ""
    colour: str = ""
    material: str = ""
    wish: int = 0  # number of the wish this part is there for
    on: str = ""  # the side of what is there that it is put on (blocks.py); its place along that side is ``at``
    wall: str = "2"  # hollow shapes and arms: how thick
    rooms: tuple[str, str] = ("1", "1")  # hollow boxes: how many next to each other, and one behind the other


@dataclass(slots=True)
class Plan:
    name: str
    values: dict[str, Value] = field(default_factory=dict)
    parts: list[Part] = field(default_factory=list)
    wishes: list[str] = field(default_factory=list)  # what must be on it: "opening for the camera"


@dataclass(slots=True)
class Step:
    """What one part did."""

    part: Part
    solid: Any
    body: str
    changed: float  # cubic mm that were added or taken away


@dataclass(slots=True)
class Built:
    plan: Plan
    numbers: dict[str, float]
    bodies: dict[str, Any] = field(default_factory=dict)
    held: dict[str, Any] = field(default_factory=dict)
    convex: dict[str, list[Any]] = field(default_factory=dict)  # the parts of what is held, one by one
    steps: list[Step] = field(default_factory=list)
    faults: list[str] = field(default_factory=list)
    letters: dict[str, Any] = field(default_factory=dict)  # what letters took out of a body
    raised: dict[str, Any] = field(default_factory=dict)  # and what they added to it
    notes: list[str] = field(default_factory=list)  # not wrong, but the user should know


# ------------------------------------------------------------------- numbers

_SIGNS: dict[type, Callable[..., float]] = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.USub: operator.neg, ast.UAdd: operator.pos}
_CALLS: dict[str, Callable[..., float]] = {"min": min, "max": max, "abs": abs, "sqrt": math.sqrt, "sin": lambda d: math.sin(math.radians(d)), "cos": lambda d: math.cos(math.radians(d)), "tan": lambda d: math.tan(math.radians(d))}


def number(text: str, names: Mapping[str, float]) -> float:
    """What a formula such as "phone_w + 2*wall" is. Only numbers, names, + - * / and a few functions."""
    plain = re.sub(r"(?<=[\d.])\s*(?:mm|millimet(?:er|re)s?|degrees?|°)", "", str(text)).strip() or "0"
    if len(plain) > 200:
        raise ValueError("the formula is too long")

    def value(node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return float(node.value)  # type: ignore[arg-type]
        if isinstance(node, ast.Name):
            if node.id in names:
                return names[node.id]
            raise ValueError(f"there is no value “{node.id}”")
        if isinstance(node, ast.BinOp | ast.UnaryOp) and type(node.op) in _SIGNS:
            return _SIGNS[type(node.op)](*((value(node.left), value(node.right)) if isinstance(node, ast.BinOp) else (value(node.operand),)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _CALLS and node.args and not node.keywords:
            return float(_CALLS[node.func.id](*(value(a) for a in node.args)))
        raise ValueError(f"“{plain[:60]}” is no measurement")

    try:
        found = value(ast.parse(plain, mode="eval").body)
    except (SyntaxError, ZeroDivisionError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError(f"“{plain[:60]}” is no measurement") from error
    if not math.isfinite(found) or abs(found) > BIGGEST:
        raise ValueError(f"“{plain[:60]}” is {found:g} mm, which is too large")
    return found


def numbers(values: Mapping[str, Value]) -> tuple[dict[str, float], list[str]]:
    """All values, whatever their order, and what is wrong with them."""
    known: dict[str, float] = {}
    left, faults = dict(values), []
    while left:
        done = []
        for name, v in left.items():
            try:
                known[name] = number(v.size, known)
                done.append(name)
            except ValueError as error:
                if not any(other in left for other in re.findall(r"[A-Za-z_]\w*", v.size) if other != name):
                    faults.append(f"value {name}: {error}")
                    done.append(name)
        if not done:
            faults.append(f"the values {', '.join(left)} need each other in a circle")
            break
        for name in done:
            del left[name]
    return known, faults


# -------------------------------------------------------------------- shapes


def _circle(n: int = FINE) -> np.ndarray[Any, Any]:
    a = np.arange(n) * 2 * math.pi / n
    return np.stack([np.cos(a), np.sin(a)], axis=1)


def _rounded(w: float, d: float, r: float) -> np.ndarray[Any, Any]:
    """The corners of a rectangle with round corners."""
    r = max(0.0, min(r, w / 2, d / 2))
    if r < 1e-6:
        return np.array([[-w / 2, -d / 2], [w / 2, -d / 2], [w / 2, d / 2], [-w / 2, d / 2]])
    c = _circle()
    return c * r + np.where(np.abs(c) < 1e-9, 0, np.sign(c)) * np.array([w / 2 - r, d / 2 - r])


def _box(size: Three, r: float, soft: float) -> Manifold:
    from manifold3d import CrossSection, Manifold

    w, d, h = size
    soft = max(0.0, min(soft, w / 2 - 1e-3, d / 2 - 1e-3, h / 2 - 1e-3))
    if soft < 1e-6:
        return Manifold.extrude(CrossSection([_rounded(w, d, r)]), h).translate((0, 0, -h / 2))
    r = max(r, soft)
    rings = []
    for a in np.linspace(0, math.pi / 2, 9):
        inset, z = soft * (1 - math.cos(a)), h / 2 - soft + soft * math.sin(a)
        edge = _rounded(w - 2 * inset, d - 2 * inset, r - inset)
        rings += [np.column_stack([edge, np.full(len(edge), side * z)]) for side in (1, -1)]
    return Manifold.hull_points(np.concatenate(rings))


def _letters(words: str) -> Any:
    """Words as a flat shape, out of a font of this PC."""
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.ttLib import TTFont
    from manifold3d import CrossSection

    x, contours = 0.0, []
    with TTFont(font_file(), fontNumber=0, lazy=True) as font:
        glyphs, names = font.getGlyphSet(), font.getBestCmap()
        for letter in words:
            name = names.get(ord(letter)) or names.get(ord("?"))
            if name is None:
                continue
            pen = DecomposingRecordingPen(glyphs)
            glyphs[name].draw(pen)
            line: list[tuple[float, float]] = []
            for what, at in pen.value:
                if what in ("moveTo", "lineTo"):
                    line = [at[0]] if what == "moveTo" else [*line, at[0]]
                elif what == "qCurveTo" and at[-1] is not None:
                    corners = [line[-1], *at]
                    for i in range(1, len(corners) - 1):
                        a, c = line[-1], corners[i]
                        b = corners[i + 1] if i == len(corners) - 2 else ((c[0] + corners[i + 1][0]) / 2, (c[1] + corners[i + 1][1]) / 2)
                        line += [((1 - t) ** 2 * a[0] + 2 * t * (1 - t) * c[0] + t * t * b[0], (1 - t) ** 2 * a[1] + 2 * t * (1 - t) * c[1] + t * t * b[1]) for t in (0.25, 0.5, 0.75, 1.0)]
                elif what == "curveTo":
                    a, (c, e, b) = line[-1], at
                    line += [tuple((1 - t) ** 3 * a[k] + 3 * t * (1 - t) ** 2 * c[k] + 3 * t * t * (1 - t) * e[k] + t**3 * b[k] for k in (0, 1)) for t in (0.17, 0.33, 0.5, 0.67, 0.83, 1.0)]  # type: ignore[misc]
                elif what in ("closePath", "endPath") and len(line) > 2:
                    contours.append(np.array([(p[0] + x, p[1]) for p in line], dtype=float))
            x += glyphs[name].width
    if not contours:
        raise ValueError("there are no letters to show")
    return CrossSection.non_zero(contours)


def font_file() -> str:
    for place in (os.path.expandvars(r"%WINDIR%\Fonts\arialbd.ttf"), os.path.expandvars(r"%WINDIR%\Fonts\arial.ttf"), "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if os.path.isfile(place):
            return place
    raise ValueError("there is no font for the letters")


def _fitted(solid: Manifold, size: Three) -> Manifold:
    """Scaled to its size, with its middle at 0."""
    x0, y0, z0, x1, y1, z1 = solid.bounding_box()
    solid = solid.translate((-(x0 + x1) / 2, -(y0 + y1) / 2, -(z0 + z1) / 2))
    return solid.scale(tuple(s / max(1e-9, b) for s, b in zip(size, (x1 - x0, y1 - y0, z1 - z0), strict=True)))


def shaped(part: Part, names: Mapping[str, float]) -> list[Manifold]:
    """The solids of one part, where they belong: one for each copy."""
    from manifold3d import CrossSection, Manifold

    def three(texts: Sequence[str], what: str) -> Three:
        found = []
        for axis, text in zip("xyz", texts, strict=True):
            try:
                found.append(number(text, names))
            except ValueError as error:
                raise ValueError(f"{what} {axis}: {error}") from error
        return found[0], found[1], found[2]

    size, at, turn, step = three(part.size, "size"), three(part.at, "at"), three(part.turn, "turn"), three(part.step, "step")
    r, soft, copies = number(part.round, names), number(part.soft, names), round(number(part.copies, names))
    if not 1 <= copies <= MOST_COPIES:
        raise ValueError(f"copies is {copies}")
    laid, (one, two, deep) = FACES.get(part.faces, FACES["up"])
    for i, s in enumerate(size):
        if s <= 0 and not (part.shape == "text" and i == one):
            raise ValueError(f"its size in {'xyz'[i]} is {s:g} mm; it must be more than 0")
    a, b, h = size[one], size[two], size[deep]
    if part.shape in ("outline", "turned") and not part.points:  # a small AI chooses the shape, but leaves its corners out
        part = replace(part, shape="cylinder" if part.shape == "turned" else "box")
    if part.shape == "box":
        solid = _box((a, b, h), r, soft)
    elif part.shape == "cylinder":
        solid = _box((1, 1, h), 0.5, 0).scale((a, b, 1)) if soft < 1e-6 or abs(a - b) > 1e-6 else _box((a, b, h), a / 2, soft)
    elif part.shape == "cone":
        top = max(0.0, number(part.top, names)) / max(a, b)
        solid = Manifold.extrude(CrossSection([_circle() * np.array([a / 2, b / 2])]), h, 0, 0.0, (top, top)).translate((0, 0, -h / 2))
        if top > 1:
            raise ValueError("a cone is widest at its foot; turn it by 180 degrees if it has to be the other way round")
    elif part.shape == "ball":
        solid = _fitted(Manifold.sphere(1.0, FINE), (a, b, h))
    elif part.shape == "ring":
        if h >= min(a, b) / 2:
            raise ValueError(f"a ring that is {min(a, b):g} mm wide cannot be {h:g} mm thick")
        solid = Manifold.revolve(CrossSection([_circle(48) * (h / 2) + np.array([a / 2 - h / 2, 0])]), FINE).scale((1, b / a, 1))
    elif part.shape in ("outline", "turned"):
        if len(part.points) < 3:
            raise ValueError("it needs at least 3 points")
        shape = CrossSection([np.array(part.points, dtype=float)])
        if shape.area() < 0:
            shape = CrossSection([np.array(part.points[::-1], dtype=float)])
        if part.shape == "turned" and min(p[0] for p in part.points) < 0:
            raise ValueError("the first number of a point is its distance from the middle; it cannot be less than 0")
        solid = Manifold.extrude(shape, 1.0) if part.shape == "outline" else Manifold.revolve(shape, FINE)
        solid = _fitted(solid, (a, b, h))
    elif part.shape == "text":
        flat_words = _letters(part.words.strip()[:60])
        x0, y0, x1, y1 = flat_words.bounds()
        if a > 0:
            b = min(b, a * (y1 - y0) / (x1 - x0))  # letters are never squeezed: they fit into the size
        solid = _fitted(Manifold.extrude(flat_words, 1.0), (b * (x1 - x0) / (y1 - y0), b, h))
    else:
        raise ValueError(f"there is no shape “{part.shape}”")
    if solid.is_empty() or solid.volume() <= 0:
        raise ValueError("nothing came out of its measurements")
    for angles in (laid, turn):
        if any(angles):
            solid = solid.rotate(angles)
    x0, y0, z0, x1, y1, _ = solid.bounding_box()
    solid = solid.translate((at[0] - (x0 + x1) / 2, at[1] - (y0 + y1) / 2, at[2] - z0))
    if part.around:
        return [solid.rotate((0, 0, 360 * i / copies)) for i in range(copies)]
    return [solid.translate((step[0] * i, step[1] * i, step[2] * i)) for i in range(copies)]


# ------------------------------------------------------------------ building


def build(plan: Plan) -> Built:
    """Put it together, and find what is wrong with it."""
    from manifold3d import Manifold, OpType

    from . import blocks

    known, faults = numbers(plan.values)
    built = Built(plan, known, faults=faults)
    if not any(p.does == "add" for p in plan.parts):
        built.faults.append("no part adds anything")
    parts, wrong = blocks.ordered(plan.parts, known)
    built.faults += wrong
    hollow = any(p.shape in blocks.HOLLOW for p in plan.parts)
    for part in parts:
        try:
            part, main = _facing(replace(part, on="") if part.shape == "rest" else part, known), None
            if part.on and built.bodies:
                main = max((s.solid for s in built.steps if s.changed > 0), key=lambda s: s.volume(), default=None)
                if main is not None:
                    part = _facing(blocks.on_a_plate(part, main, known), known)
            if part.shape == "handle" and built.bodies:
                part = blocks.upright(part, _all(built.bodies.values()), known)
            solids = blocks.shaped(part, known) if part.shape in blocks.OWN else shaped(part, known)
            if built.bodies and blocks.missed(part, solids, _all(built.bodies.values())):
                part = replace(part, on=part.faces)  # put_on brings them onto that side
                main = main or max((s.solid for s in built.steps if s.changed > 0), key=lambda s: s.volume(), default=None)
            if part.does != "holds" and (part.on in blocks.SIDES or part.shape in ("handle", "arm")) and built.bodies:
                solids = blocks.put_on(part, solids, _all(built.bodies.values()), known, main)
        except ValueError as error:
            built.faults.append(f"“{part.name}”: {error}")
            continue
        whole = Manifold.batch_boolean(solids, OpType.Add) if len(solids) > 1 else solids[0]
        if part.does == "holds":
            whole, solids, room = blocks.give_room(built, part.name, whole, solids, hollow)
            if room is not None:
                _cut(built, Part(f"room for {part.name}", "cut", part.body if part.body in built.bodies else "body", wish=part.wish), room)
            built.held[part.body if part.body != "body" else part.name] = built.held.get(part.body if part.body != "body" else part.name, Manifold()) + whole
            built.convex.setdefault(part.body if part.body != "body" else part.name, []).extend(s.hull() for s in solids)
        elif part.does == "cut":
            _cut(built, part, _through(built, part, whole))
        elif built.bodies and any(p.does == "holds" and _the_same(p, whole, known) for p in plan.parts):
            continue  # the thing itself was drawn as a piece of what holds it
        else:
            old = built.bodies.get(part.body)
            new = whole if old is None else old + whole
            changed = new.volume() - (old.volume() if old is not None else 0.0)
            if part.shape == "text" and old is not None:
                built.raised[part.body] = built.raised.get(part.body, Manifold()) + (whole - old)
            built.bodies[part.body] = new
            built.steps.append(Step(part, whole, part.body, changed))
            if changed < 1e-3 * whole.volume():
                built.faults.append(f"“{part.name}” cannot be seen: it lies inside {part.body}. It is at {_where(whole)}, {part.body} is at {_where(old)}")
    _open_up(built)
    _inlays(built)
    _check(built)
    built.faults = list(dict.fromkeys(built.faults))
    return built


def _facing(part: Part, known: Mapping[str, float]) -> Part:
    """What is put on a side looks the way that side does. A round hole is as wide as it is high, whatever the order its sizes were written in."""
    if not part.on or part.shape not in ("cylinder", "text", "cone"):
        return part
    part = replace(part, faces=part.on)
    one, two, deep = FACES.get(part.on, FACES["up"])[1]
    try:
        size = [number(t, known) for t in part.size]
    except ValueError:
        return part
    if part.shape == "cylinder" and abs(size[one] - size[two]) > 1e-6 and (same := next((k for k in (one, two) if abs(size[k] - size[deep]) < 1e-6), None)) is not None:
        long, texts = part.size[one if same == two else two], [part.size[same]] * 3
        texts[deep] = long
        part = replace(part, size=(texts[0], texts[1], texts[2]))
    elif part.shape == "text" and part.does == "add" and size[deep] > size[two] >= THINNEST / 2:  # the depth was written as the height
        texts = list(part.size)
        texts[two], texts[deep] = texts[deep], texts[two]
        part = replace(part, size=(texts[0], texts[1], texts[2]))
    return part


def _the_same(held: Part, whole: Manifold, known: Mapping[str, float]) -> bool:
    try:
        thing = _all(shaped(held, known))
    except ValueError:
        return False
    one, two = extent(whole), extent(thing)
    return all(abs(a - b) < 0.02 * b for a, b in zip(one, two, strict=True)) and bool((whole ^ thing).volume() > 0.5 * thing.volume())


def _through(built: Built, part: Part, whole: Manifold) -> Manifold:
    """An opening that would leave a skin thinner than any printer makes, goes through."""
    from manifold3d import Manifold

    body = _all(built.bodies[b] for b in ([part.body] if part.body in built.bodies else built.bodies))
    if body.is_empty() or whole.is_empty() or part.shape == "text" or not _OPENING.search(part.name.replace("_", " ")):
        return whole
    b, w = body.bounding_box(), whole.bounding_box()
    moved = [whole]
    for i in range(3):
        for side in (0, 3):
            skin = (w[i] - b[i]) if side == 0 else (b[i + 3] - w[i + 3])
            if 1e-6 < skin < THINNEST:
                moved.append(whole.translate(tuple((skin + 1) * (1 if side else -1) if k == i else 0.0 for k in range(3))))
    return Manifold.batch_hull(moved) if len(moved) > 1 and len(whole.decompose()) == 1 and whole.volume() > 0.95 * whole.hull().volume() else whole


def _cut(built: Built, part: Part, whole: Manifold) -> None:
    from manifold3d import Manifold

    into = [part.body] if part.body in built.bodies else list(built.bodies)
    took = 0.0
    for body in into:
        old = built.bodies[body]
        new = old - whole
        gone = old.volume() - new.volume()
        if gone > 1e-6:
            built.bodies[body] = new
            if part.shape == "text":
                built.letters[body] = built.letters.get(body, Manifold()) + (old ^ whole)
            built.steps.append(Step(part, whole, body, -gone))
            took += gone
        if new.is_empty():
            built.faults.append(f"“{part.name}” takes all of {body} away")
    if took < 1e-3 and (home := next((b for b in into if (whole ^ _all([s.solid for s in built.steps if s.changed > 0 and s.body == b])).volume() > 0.05 * whole.volume()), "")):
        built.steps.append(Step(part, whole, home, -1e-6))  # another cut took this already, which is no mistake; an opening is led out by _open_up
    elif took < 1e-3:
        there = "; ".join(f"{b} is at {_where(built.bodies[b])}" for b in into) or "nothing is there yet: parts are worked through one after the other"
        built.faults.append(f"“{part.name}” cuts nothing: it is at {_where(whole)}, but {there}")


_OPENING = re.compile(r"\b(?:openings?|cut-?outs?|cameras?|lens(?:es)?|sockets?|ports?|buttons?|windows?|slots?|vents?|jacks?|speakers?|holes?|cables?|volume(?! (?:for|of|inside|to)\b)|power|usb|switch(?:es)?|charg\w+)\b", re.IGNORECASE)


def _open_up(built: Built) -> None:
    """An opening for a camera or a cable that lies wholly in the room inside goes out through the nearest wall."""
    from manifold3d import Manifold, OpType

    from . import blocks

    cuts = [s for s in built.steps if s.changed < 0]
    for step in cuts:
        name = step.part.name.replace("_", " ")
        rooms = [s.solid for s in cuts if s is not step and s.body == step.body and s.solid.volume() > 2 * step.solid.volume() and not _OPENING.search(re.sub(r"\bfor\b.*", "", s.part.name.replace("_", " ")))]
        if step.part.on or step.part.shape == "text" or not _OPENING.search(name) or not rooms:
            continue
        whole = Manifold.batch_boolean([s.solid for s in built.steps if s.changed > 0 and s.body == step.body], OpType.Add)
        room = Manifold.batch_boolean(rooms, OpType.Add)
        for one in step.solid.decompose():
            if (more := blocks.opened_up(one, room, built.bodies[step.body], whole)) is not None:
                old = built.bodies[step.body]
                built.bodies[step.body] = old - more
                built.steps.append(Step(replace(step.part, name=f"{name}, through the wall"), more, step.body, built.bodies[step.body].volume() - old.volume()))


def _where(solid: Any) -> str:
    if solid is None or solid.is_empty():
        return "nowhere"
    b = solid.bounding_box()
    return ", ".join(f"{axis} {_mm(b[i])} to {_mm(b[i + 3])}" for i, axis in enumerate("xyz"))


def _mm(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".").replace("-0", "0") if abs(value) < 0.005 else f"{value:.2f}".rstrip("0").rstrip(".")


def extent(solid: Any) -> Three:
    b = solid.bounding_box()
    return b[3] - b[0], b[4] - b[1], b[5] - b[2]


def _inlays(built: Built) -> None:
    """A small piece of another colour that sits in a large one, such as letters: the large one gets the room for it."""
    from manifold3d import Manifold

    names = list(built.bodies)
    for i, one in enumerate(names):
        for two in names[i + 1 :]:
            a, b = built.bodies[one], built.bodies[two]
            shared = (a ^ b).volume()
            if shared < 1e-3 * min(a.volume(), b.volume()) or shared < 0.05:
                continue
            small, large = (two, one) if b.volume() <= a.volume() else (one, two)
            if built.bodies[small].volume() < 0.15 * built.bodies[large].volume():
                piece = built.bodies[small]
                built.letters[large] = built.letters.get(large, Manifold()) + (built.bodies[large] ^ piece)
                built.bodies[large] = built.bodies[large] - piece
                built.steps.append(Step(Part(f"room for {small}", "cut", large), piece, large, -shared))
            else:
                built.faults.append(f"{one} and {two} are in the same place, by {_mm(min(extent(a ^ b)))} mm, at {_where(a ^ b)}. Two pieces cannot be in one place")


def _check(built: Built) -> None:
    for name, body in built.bodies.items():
        if body.is_empty():
            continue
        if max(extent(body)) > BIGGEST or max(extent(body)) < 0.5:
            built.faults.append(f"{name} measures {' x '.join(_mm(s) for s in extent(body))} mm")
    _loose(built)
    for name, body in built.bodies.items():
        if all(p.shape == "text" for p in built.plan.parts if p.body == name and p.does == "add"):
            continue  # letters have thin strokes, and lie on something
        body = body + built.letters[name] if name in built.letters else body  # between two letters it is always narrow
        body = body - built.raised[name] if name in built.raised else body
        if (thin := thinnest(body)) and thin[0] < THINNEST:
            built.faults.append(f"{name} has a wall of only {_mm(thin[0])} mm near x {_mm(thin[1][0])}, y {_mm(thin[1][1])}, z {_mm(thin[1][2])}; at least {THINNEST} mm are needed")
    _room(built)
    built.faults += [f"nothing was made for wish {i}: {w}" for i, w in enumerate(built.plan.wishes, 1) if not any(p.wish == i or _means(p.name, w) or p.shape in ("hollow box", "hollow cylinder") and _INSIDE.search(w) or p.shape == "rest" and re.search(r"\b(?:lean\w*|back|rests?|support\w*|upright|slant\w*|lip|edge|foot|base|stands?|holds?)\b", w, re.IGNORECASE) for p in built.plan.parts)]
    _count(built)
    _blind(built)


_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8}


def _count(built: Built) -> None:
    """"4 compartments" are four rooms, not three because two of them run into each other."""
    from manifold3d import Manifold, OpType

    for i, wish in enumerate(built.plan.wishes, 1):
        said = re.match(r"\W*(?:\w+ )?(\d{1,2}|two|three|four|five|six|eight)\b(?!\s*(?:mm|cm|x|×|\.))", wish.lower())
        n = (_NUMBERS.get(said[1]) or int(said[1])) if said else 0
        cuts = [s for s in built.steps if s.changed < 0 and (s.part.wish == i and not _INSIDE.search(s.part.name) or _means(s.part.name, wish))]
        if n < 2 or not cuts or any(s.part.shape == "text" for s in cuts):
            continue
        apart = len([p for p in Manifold.batch_boolean([s.solid for s in cuts], OpType.Add).decompose() if p.volume() > 1e-3])
        if apart != n:
            rooms = "; ".join(dict.fromkeys(f"{s.part.name} at {_where(s.solid)}" for s in cuts))
            built.faults.append(f"wish {i} is “{wish}”, but there are {apart} separate ones" + (" because some run into each other" if len(cuts) >= n > apart else "") + f": {rooms}. Between two of them a wall has to stay")


_INSIDE = re.compile(r"\b(?:rooms?|insides?|hollow|compartments?|sections?|cells?|walls?|open(?:ing)? (?:for (?:the )?(?:liquid|drinks?|pens?|things)|at the top|top))\b", re.IGNORECASE)
_NO_PART = {"with", "that", "this", "from", "four", "three", "five", "hold", "part", "body", "main", "side", "into", "for", "the", "and", "two", "one", "its"}


def _means(name: str, wish: str) -> bool:
    """Is this part for that wish? "compartment_cut" is for "four separate compartments"."""
    a, b = ({w[:6] for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in _NO_PART} for text in (name.replace("_", " "), wish))
    return any(x.startswith(y) or y.startswith(x) for x in a for y in b)


def _blind(built: Built) -> None:
    """A hole for a screw or a ring that ends inside, or that nobody can reach."""
    from . import blocks

    for step in built.steps:
        part, body = step.part, built.bodies.get(step.body)
        if step.changed >= 0 or part.shape not in ("cylinder", "box") or body is None or body.is_empty() or not re.search(r"\bholes?\b|\bscrews?\b", part.name.replace("_", " "), re.IGNORECASE) or re.search(r"blind|pilot|recess|sink|head", part.name, re.IGNORECASE):
            continue
        one_way, other, axis = FACES.get(part.faces, FACES["up"])[1]
        whole = step.solid.decompose()[0].bounding_box()
        across = sorted((whole[one_way + 3] - whole[one_way], whole[other + 3] - whole[other]))
        if part.shape == "cylinder" and across[1] > 1.6 * across[0] and part.turn == ("0", "0", "0"):
            built.faults.append(f"“{part.name}” is not round: it is {_mm(across[0])} mm one way and {_mm(across[1])} mm the other way. It faces {part.faces}, so its two other sizes are both the width of the hole")
            continue
        if part.on and "screw" in part.name.lower():
            k, way = blocks.SIDES[part.on]
            for one in step.solid.decompose():
                b = one.bounding_box()
                free = one.translate(tuple(way * (b[i + 3] - b[i]) if i == k else 0.0 for i in range(3)))
                if (stops := _all([free, free.translate(tuple(way * 25.0 if i == k else 0.0 for i in range(3)))]).hull() ^ body).volume() > 0.02 * one.volume():
                    built.faults.append(f"no screwdriver reaches “{part.name}” at {_where(one)}: {step.body} is in front of it at {_where(stops)}. Move the hole or what stands in front of it")
                    break
        for one in step.solid.decompose():
            low, high = one.bounding_box()[axis], one.bounding_box()[axis + 3]
            past = [one.translate(tuple(way if i == axis else 0.0 for i in range(3))) ^ body for way in (-0.5, 0.5)]  # what is right behind its ends
            if stops := [p for p in past if p.volume() > 0.25 * one.volume() / (high - low)]:
                built.faults.append(f"“{part.name}” does not go through: it ends inside {step.body}, which goes on at {_where(stops[0])}. The hole has to begin before {step.body} and end behind it")
                break


def _loose(built: Built) -> None:
    """Pieces of one body that hang in the air."""
    pieces = [(name, piece) for name, body in built.bodies.items() for piece in body.decompose() if piece.volume() > 1e-3]
    group = list(range(len(pieces)))
    for i, (_, a) in enumerate(pieces):
        for j in range(i):
            if group[i] != group[j] and _near(a, pieces[j][1]):
                old, new = group[i], group[j]
                group = [new if g == old else g for g in group]
    for name in built.bodies:
        own = [i for i, (n, _) in enumerate(pieces) if n == name]
        parts = {group[i] for i in own}
        if len(parts) > 1:
            main = max(parts, key=lambda g: sum(pieces[i][1].volume() for i in own if group[i] == g))
            lost = [pieces[i][1] for i in own if group[i] != main]
            who = next((s.part.name for s in built.steps if s.body == name and s.part.does == "add" and (s.solid ^ lost[0]).volume() > 0.5 * lost[0].volume()), "a piece")
            built.faults.append(f"{name} falls into {len(parts)} pieces that do not touch: “{who}” at {_where(lost[0])} hangs in the air. The rest is at {_where(next(pieces[i][1] for i in own if group[i] == main))}")


def _near(a: Any, b: Any) -> bool:
    x, y = a.bounding_box(), b.bounding_box()
    if any(x[i] > y[i + 3] + TOUCH or y[i] > x[i + 3] + TOUCH for i in range(3)):
        return False
    return bool(a.min_gap(b, 2 * TOUCH) < TOUCH)


def _room(built: Built) -> None:
    """Does what it holds have its place in it, and can it be put in?"""
    for name, thing in built.held.items():
        if thing.is_empty() or not built.bodies:
            continue
        everything = _all(built.bodies.values())
        if everything.is_empty():
            continue
        shared = thing ^ everything
        if shared.volume() > max(0.05, 2e-4 * thing.volume()):
            who = next((s.part.name for s in reversed(built.steps) if s.part.does == "add" and (s.solid ^ shared).volume() > 0.5 * shared.volume()), "")
            built.faults.append(f"{name} has no room: it is at {_where(thing)}, and {f'“{who}”' if who else 'the object'} is in the same place at {_where(shared)}. Cut the room for {name} after everything that is added there")
            continue
        gap = thing.min_gap(everything, 50.0)
        if gap > 3:
            built.faults.append(f"{name} is not held: nothing is nearer to it than {_mm(gap)} mm. It is at {_where(thing)}, the object at {_where(everything)}")
        blocked = {}
        for way, along in WAYS.items():
            far = sum(abs(c) * (e + t) for c, e, t in zip(along, extent(everything), extent(thing), strict=True))
            sweep = _all((s + s.translate(tuple(c * far for c in along))).hull() for s in built.convex[name])
            blocked[way] = (sweep ^ everything).volume() / thing.volume()
        best = min(blocked, key=lambda w: blocked[w])
        if blocked[best] > 0.03:
            built.faults.append(f"{name} cannot be put in: it is closed in on all sides. Leave one side open")
        else:
            built.notes.append(f"{name} goes in from {best}" + (", over a small edge that holds it" if blocked[best] > 1e-4 else ""))


def _all(solids: Iterable[Any]) -> Any:
    from manifold3d import Manifold, OpType

    return Manifold.batch_boolean(list(solids), OpType.Add)


def corners(solid: Any) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    mesh = solid.to_mesh64()
    return np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts, dtype=np.int64)


def thinnest(solid: Any, samples: int = 500) -> tuple[float, Three] | None:
    """The thinnest place between two faces that lie opposite each other. Edges that run to a point do not count."""
    points, faces = corners(solid)
    if not len(faces):
        return None
    a, b, c = (points[faces[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    double = np.linalg.norm(normal, axis=1)
    keep = double > 1e-6
    a, b, c, normal, double = a[keep], b[keep], c[keep], normal[keep] / double[keep][:, None], double[keep]
    # Evenly over the surface, and the same places each time.
    chosen = np.searchsorted(np.cumsum(double), (np.arange(samples) + 0.5) / samples * double.sum())
    mix = np.random.default_rng(7).random((samples, 2))
    mix = np.where(mix.sum(axis=1, keepdims=True) > 1, 1 - mix, mix) * 0.96 + 0.013
    best: tuple[float, Three] | None = None
    reach = float(max(extent(solid))) * 2
    for i, face in enumerate(np.minimum(chosen, len(a) - 1)):
        start = a[face] + mix[i, 0] * (b[face] - a[face]) + mix[i, 1] * (c[face] - a[face])
        inward = -normal[face]
        for hit in solid.ray_cast(tuple(start + inward * 1e-4), tuple(start + inward * reach)):
            if np.dot(np.asarray(hit.normal), inward) > 0.95:
                wide = float(np.linalg.norm(np.asarray(hit.position) - start))
                if wide > 1e-3 and (best is None or wide < best[0]):
                    best = wide, (float(start[0]), float(start[1]), float(start[2]))
            break
    return best


# --------------------------------------------------------------- files, picture

_PAINT = ("#3b82f6", "#f97316", "#10b981", "#a855f7", "#eab308", "#64748b")


def colours(built: Built) -> dict[str, tuple[str, str]]:
    """(colour, material) of each body: the last one a part of it was given."""
    found = {}
    for i, body in enumerate(built.bodies):
        own = [p for p in built.plan.parts if p.body == body and p.does == "add"]
        colour = next((p.colour for p in reversed(own) if re.fullmatch(r"#[0-9a-fA-F]{6}", p.colour)), _PAINT[i % len(_PAINT)])
        found[body] = colour, next((p.material for p in reversed(own) if p.material in MATERIALS), "plastic")
    return found


def write_stl(solids: Iterable[Any], path: Path) -> None:
    rows = []
    for solid in solids:
        points, faces = corners(solid)
        t = points[faces].astype("<f4")
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        row = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        row["n"], row["v"] = n, t
        rows.append(row)
    whole = np.concatenate(rows)
    path.write_bytes(b"made by Sky Agent, sizes in mm".ljust(80, b" ") + struct.pack("<I", len(whole)) + whole.tobytes())


def write_3mf(built: Built, path: Path) -> None:
    """All bodies with their colours, as the programs for 3D printers read them."""
    from xml.sax.saxutils import quoteattr

    paint = colours(built)
    base = "".join(f"<base name={quoteattr(b)} displaycolor=\"{c.upper()}FF\"/>" for b, (c, _) in paint.items())
    objects, items = [], []
    for i, (name, body) in enumerate(built.bodies.items()):
        points, faces = corners(body)
        v = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in points)
        t = "".join(f'<triangle v1="{x}" v2="{y}" v3="{z}"/>' for x, y, z in faces)
        objects.append(f'<object id="{i + 2}" name={quoteattr(name)} type="model" pid="1" pindex="{i}"><mesh><vertices>{v}</vertices><triangles>{t}</triangles></mesh></object>')
        items.append(f'<item objectid="{i + 2}"/>')
    model = f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources><basematerials id="1">{base}</basematerials>{"".join(objects)}</resources><build>{"".join(items)}</build></model>'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)


VIEWS = {"from the front, above": (-35.0, 30.0), "from behind, below": (145.0, -30.0), "from above": (0.0, 90.0), "from the front": (0.0, 0.0)}


def picture(built: Built, views: Sequence[tuple[float, float]] = tuple(VIEWS.values()), each: int = 520) -> Image.Image:
    """What it looks like, drawn here, so that there is a picture without any other program."""
    paint, rows = colours(built), []
    whole = _all(built.bodies.values())
    x0, y0, z0, x1, y1, z1 = whole.bounding_box()
    middle, reach = np.array([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2]), math.dist((x0, y0, z0), (x1, y1, z1))
    for name, body in built.bodies.items():
        points, faces = corners(body.refine_to_length(max(reach / 25, 0.5)))
        rows.append((points[faces] - middle, np.array([int(paint[name][0][i : i + 2], 16) for i in (1, 3, 5)], dtype=float)))
    wide = 2 if len(views) > 1 else 1
    sheet = Image.new("RGB", (each * wide, each * math.ceil(len(views) / wide)), "#f4f5f7")
    for n, (around, up) in enumerate(views):
        a, e = math.radians(around), math.radians(up)
        right = np.array([math.cos(a), math.sin(a), 0])
        to_eye = np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])
        above = np.cross(to_eye, right)
        big = each * 2
        view = Image.new("RGB", (big, big), "#f4f5f7")
        pen, faces_seen = ImageDraw.Draw(view), []
        light = to_eye * 0.6 + above * 0.65 - right * 0.45
        light /= np.linalg.norm(light)
        for t, colour in rows:
            normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
            seen = normal @ to_eye > 1e-3
            flat = np.stack([t[seen] @ right, -(t[seen] @ above)], axis=2) * (big * 0.9 / reach) + big / 2
            shade = 0.45 + 0.55 * np.clip(normal[seen] @ light, 0, 1)
            faces_seen += list(zip((t[seen] @ to_eye).mean(axis=1), flat.reshape(len(flat), 6).tolist(), np.clip(shade[:, None] * colour, 0, 255).astype(int).tolist(), strict=True))
        for _, corner, colour in sorted(faces_seen, key=lambda f: f[0]):
            pen.polygon(corner, fill=tuple(colour), outline=tuple(colour))
        sheet.paste(view.resize((each, each), Image.Resampling.LANCZOS), (each * (n % wide), each * (n // wide)))
    return sheet


def renamed(plan: Plan, values: Iterable[Value] = (), parts: Sequence[tuple[Part, str]] = (), gone: Iterable[str] = ()) -> Plan:
    """The plan with some values and parts changed, new or taken out; everything else stays exactly as it is."""
    out = {g.strip().lower() for g in gone}
    new, left = {p.name.lower(): p for p, _ in parts}, []
    for p in plan.parts:
        if p.name.lower() in new:
            left.append(new.pop(p.name.lower()))
        elif p.name.lower() not in out:
            left.append(p)
    for p, before in parts:
        if p.name.lower() in new:
            at = next((i for i, x in enumerate(left) if x.name.lower() == before.strip().lower()), len(left))
            left.insert(at, new.pop(p.name.lower()))
    known = dict(plan.values)
    for v in values:
        known[v.name] = replace(v, what=v.what or known[v.name].what) if v.name in known else v
    return Plan(plan.name, known, left, list(plan.wishes))


def for_blender(built: Built, note: str, look: tuple[float, float] = (-35.0, 32.0)) -> dict[str, Any]:
    """The parts as plain numbers for blender/build.py."""
    paint, bodies = colours(built), []

    def flat(solid: Any) -> dict[str, Any]:
        points, faces = corners(solid)
        return {"corners": np.round(points, 5).tolist(), "faces": faces.tolist()}

    for name, body in built.bodies.items():
        steps = [{"name": s.part.name, "cut": s.changed < 0, **flat(s.solid)} for s in built.steps if s.body == name]
        bodies.append({"name": name, "colour": paint[name][0], "material": paint[name][1], "volume": body.volume(), "steps": steps, **flat(body)})
    low_high = _all(built.bodies.values()).bounding_box()
    return {"name": built.plan.name, "bodies": bodies, "held": [{"name": n, **flat(h)} for n, h in built.held.items()], "note": note, "low": low_high[:3], "high": low_high[3:], "look": look}
