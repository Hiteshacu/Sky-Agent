"""Ready pieces for designs, and where they go. A small AI knows that a mug is hollow and has a handle at its side, but it is bad at
working out where in space that is. So it may say "a hollow cylinder", "a handle, on the right", and the numbers are computed here.

- "hollow box", "hollow cylinder": walls of one thickness, open on one side, with as many rooms as wished.
- "handle": half a ring that stands out of a side. "arm": a hook that stands out of a side, with its tip up.
- on: a part is put onto one side of what is there; a cut goes from that side through the wall.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from . import solid
from .solid import Built, Part, Three

if TYPE_CHECKING:
    from manifold3d import Manifold

HOLLOW = {"hollow box": "box", "hollow cylinder": "cylinder"}
SHAPES = (*HOLLOW, "handle", "arm")
SIDES: dict[str, tuple[int, int]] = {"right": (0, 1), "left": (0, -1), "back": (1, 1), "front": (1, -1), "up": (2, 1), "down": (2, -1)}  # axis, direction
STICKS = 0.6  # mm that a part goes into the one it is put on
OUT = 1.0  # mm that a cut begins before the surface
ONLY_IN = re.compile(r"blind|pilot|recess|sink|head|pocket|groove|engrav|dent", re.IGNORECASE)  # these need not go through


def ordered(parts: Sequence[Part], known: Mapping[str, float]) -> tuple[list[Part], list[str]]:
    """Hollow things as a full one and the rooms that are taken out. What is put on the outside comes before the rooms, so that it does not stand into them."""
    out: list[Part] = []
    rooms: list[Part] = []
    faults: list[str] = []
    for p in parts:
        if p.shape in HOLLOW and p.does == "add":
            out.append(replace(p, shape=HOLLOW[p.shape], faces=p.faces))
            try:
                rooms += _rooms(p, known)
            except ValueError as error:
                faults.append(f"“{p.name}”: {error}")
            continue
        if rooms and not (p.does == "add" and (p.on or p.shape in ("handle", "arm"))):
            out += rooms
            rooms = []
        out.append(p)
    return out + rooms, faults


def _rooms(p: Part, known: Mapping[str, float]) -> list[Part]:
    size, at = [solid.number(t, known) for t in p.size], [solid.number(t, known) for t in p.at]
    wall, r = solid.number(p.wall, known), solid.number(p.round, known)
    deep, way = SIDES.get(p.faces, SIDES["up"])
    across = [i for i in range(3) if i != deep]
    many = [max(1, round(solid.number(t, known))) for t in p.rooms]
    if p.shape == "hollow cylinder" and max(many) > 1:
        raise ValueError("only a hollow box can have several rooms; rooms is [1, 1] for a cylinder")
    if many[0] * many[1] > 200:
        raise ValueError(f"{many[0]} x {many[1]} rooms are too many")
    room = [0.0, 0.0, 0.0]
    for n, i in zip(many, across, strict=True):
        room[i] = (size[i] - (n + 1) * wall) / n
    room[deep] = size[deep] - wall + OUT
    if min(room) <= 0.5 or wall <= 0:
        raise ValueError(f"no room is left inside: it is {' x '.join(map(solid._mm, size))} mm and its walls are {solid._mm(wall)} mm")
    found = []
    for a in range(many[0]):
        for b in range(many[1]):
            place = list(at)
            for k, i, n in zip((a, b), across, many, strict=True):
                middle = (k - (n - 1) / 2) * (room[i] + wall)
                place[i] = at[i] + middle if i != 2 else at[2] + size[2] / 2 + middle - room[2] / 2
            if deep == 2:
                place[2] = at[2] + (wall if way > 0 else -OUT)
            else:
                place[deep] = at[deep] + way * (wall + OUT) / 2
            nr = a * many[1] + b + 1
            what = f"compartment {nr} in {p.name}" if many != [1, 1] else f"room inside {p.name}"
            found.append(Part(what, "cut", p.body, HOLLOW[p.shape], _texts(room), _texts(place), faces=p.faces, round=str(max(0.0, r - wall)), wish=p.wish))
    return found


def _texts(numbers: Sequence[float]) -> tuple[str, str, str]:
    return f"{numbers[0]:.6f}", f"{numbers[1]:.6f}", f"{numbers[2]:.6f}"


def shaped(part: Part, known: Mapping[str, float]) -> list[Manifold]:
    """The solid of a handle or an arm, standing at the side it is on, with its inner end at 0."""
    from manifold3d import CrossSection, Manifold

    axis, way = SIDES.get(part.on or ("right" if part.shape == "handle" else "front"), SIDES["front"])
    size: Three = tuple(solid.number(t, known) for t in part.size)  # type: ignore[assignment]
    if min(size) <= 0:
        raise ValueError("each of its sizes must be more than 0")
    if part.shape == "arm":
        if axis == 2:
            raise ValueError("an arm is on the front, the back, the left or the right")
        wall = min(solid.number(part.wall, known), size[2] / 2, size[axis] / 2)
        low = [size[0], size[1], wall]
        tip = list(size)
        tip[axis] = wall
        shift = [0.0, 0.0, 0.0]
        shift[axis] = way * (size[axis] - wall) / 2
        # A slanted foot under the arm carries the weight.
        foot = CrossSection([[(0, 0), (min(size[axis] * 0.5, 2.5 * wall), 0), (0, -min(size[2] * 0.5, 2.5 * wall))][::-1]])
        wide = size[1 - axis]
        gusset = Manifold.extrude(foot, wide).translate((0, 0, -wide / 2)).rotate((90, 0, 0))
        gusset = gusset.rotate((0, 0, {(0, 1): 0, (0, -1): 180, (1, 1): 90, (1, -1): -90}[axis, way])).translate(tuple(-way * size[axis] / 2 if i == axis else 0.0 for i in range(3)))
        return [Manifold.cube(low, True).translate((0, 0, wall / 2)) + Manifold.cube(tip, True).translate((shift[0], shift[1], size[2] / 2)) + gusset]
    others = sorted((i for i in range(3) if i != axis), key=lambda i: size[i])
    thick, long = size[others[0]], size[others[1]]
    thick = min(thick, 0.45 * long, 0.8 * size[axis])
    ring = Manifold.revolve(CrossSection([solid._circle(48) * (thick / 2) + (size[axis] - thick / 2, 0)]), solid.FINE).scale((1, (long / 2 - thick / 2) / (size[axis] - thick / 2), 1))  # lies flat: x is where it sticks out
    if others[1] == 2:
        ring = ring.rotate((90, 0, 0))
    if axis == 1:
        ring = ring.rotate((0, 0, 90))
    elif axis == 2:
        ring = ring.rotate((0, 90, 0)) if others[1] == 1 else ring.rotate((90, 0, 0)).rotate((0, 90, 0))
    return [ring]


def put_on(part: Part, solids: list[Manifold], there: Manifold, known: Mapping[str, float]) -> list[Manifold]:
    """Moved to its side of what is there. x, y and z along that side stay as they were said; a group of copies has its middle there."""
    from manifold3d import Manifold, OpType

    if part.does == "cut" and part.shape != "text" and len(solids) > 1:  # each hole goes through its own wall
        group = Manifold.batch_boolean(solids, OpType.Add).bounding_box()
        axis, at = SIDES[part.on][0], [solid.number(t, known) for t in part.at]
        off = [0.0 if i == axis else at[i] - (group[i] + group[i + 3]) / 2 if i < 2 else 0.0 for i in range(3)]
        if axis != 2 and abs(at[2]) < 1e-6:
            body = there.bounding_box()
            off[2] = (body[2] + body[5] - group[2] - group[5]) / 2
        found = []
        for s in solids:
            b = s.bounding_box()
            place = replace(part, at=_texts([(b[0] + b[3]) / 2 + off[0], (b[1] + b[4]) / 2 + off[1], b[2] + off[2] or 1e-5]))
            found += put_on(place, [s], there, known)
        return found
    axis, way = SIDES[part.on or ("right" if part.shape == "handle" else "front")]
    whole = Manifold.batch_boolean(solids, OpType.Add) if len(solids) > 1 else solids[0]
    box, body = whole.bounding_box(), there.bounding_box()
    at = [solid.number(t, known) for t in part.at]
    move = [0.0, 0.0, 0.0]
    for i in range(3):
        if i == axis:
            continue
        middle = (body[i] + body[i + 3]) / 2
        if i < 2:
            move[i] = at[i] - (box[i] + box[i + 3]) / 2
        elif abs(at[2]) < 1e-6 and (part.does == "cut" or part.shape in ("handle", "text", "arm")):
            move[i] = middle - (box[2] + box[5]) / 2  # nothing was said about its height
        else:
            move[i] = at[2] - box[2]
    spot = [box[i] + move[i % 3] for i in range(6)]
    face = _surface(there, spot, axis, way)
    if part.does == "cut" or part.shape == "text":
        depth = box[axis + 3] - box[axis]
        sag = min(_sag(there, spot, axis, way, face), 0.45 * (body[axis + 3] - body[axis]))
        if part.shape == "text":
            begin, end = (OUT, depth + sag) if part.does == "cut" else (depth, STICKS + sag)  # outside the surface, inside it
        else:
            begin, end = OUT, max(depth, 0.0 if ONLY_IN.search(part.name) else _through(there, spot, axis, way, face) + OUT)
        solids = [_stretched(s, axis, begin + end) for s in solids]
        middle = face + way * (begin - end) / 2
        move[axis] = middle - (box[axis] + box[axis + 3]) / 2
    elif part.shape == "handle":
        move[axis] = face - way * STICKS  # its middle is on the surface; the inner half goes into the body
    else:
        inner = box[axis] if way > 0 else box[axis + 3]
        move[axis] = face - way * (STICKS + min(_sag(there, spot, axis, way, face), 0.3 * (body[axis + 3] - body[axis]))) - inner
    return [s.translate(tuple(move)) for s in solids]


def _stretched(s: Manifold, axis: int, deep: float) -> Manifold:
    b = s.bounding_box()
    middle = [(b[i] + b[i + 3]) / 2 for i in range(3)]
    by = [deep / max(1e-6, b[axis + 3] - b[axis]) if i == axis else 1.0 for i in range(3)]
    return s.translate(tuple(-m for m in middle)).scale(tuple(by)).translate(tuple(middle))


def _probe(there: Manifold, axis: int, at: Sequence[float], wide: Sequence[float]) -> list[tuple[float, float]]:
    """From where to where there is material on a thin beam through the whole body, along one axis."""
    from manifold3d import Manifold

    body = there.bounding_box()
    size, middle = [0.0] * 3, [0.0] * 3
    k = 0
    for i in range(3):
        if i == axis:
            size[i], middle[i] = body[i + 3] - body[i] + 2, (body[i] + body[i + 3]) / 2
        else:
            size[i], middle[i] = max(0.1, wide[k]), at[k]
            k += 1
    hits = (Manifold.cube(size, True).translate(tuple(middle)) ^ there).decompose()
    return sorted((h.bounding_box()[axis], h.bounding_box()[axis + 3]) for h in hits if h.volume() > 1e-6)


def _surface(there: Manifold, spot: Sequence[float], axis: int, way: int) -> float:
    """Where the outer side is at this place. An arm that stands out somewhere else does not count."""
    across = [i for i in range(3) if i != axis]
    hits = _probe(there, axis, [(spot[i] + spot[i + 3]) / 2 for i in across], [0.96 * (spot[i + 3] - spot[i]) for i in across])
    if not hits:
        return float(there.bounding_box()[axis + (3 if way > 0 else 0)])
    return max(h[1] for h in hits) if way > 0 else min(h[0] for h in hits)


def _sag(there: Manifold, spot: Sequence[float], axis: int, way: int, face: float) -> float:
    """How far the surface lies back at the edges of the place, compared with its highest point: letters on a round mug."""
    across = [i for i in range(3) if i != axis]
    deep = 0.0
    for k, side in ((0, 0), (0, 1), (1, 0), (1, 1)):
        at = [(spot[i] + spot[i + 3]) / 2 for i in across]
        at[k] = spot[across[k] + 3] - 0.2 if side else spot[across[k]] + 0.2
        if hits := _probe(there, axis, at, (0.1, 0.1)):
            deep = max(deep, abs(face - (hits[-1][1] if way > 0 else hits[0][0])))
    return deep


def _through(there: Manifold, spot: Sequence[float], axis: int, way: int, face: float) -> float:
    """How deep a cut has to go to come out behind the first wall."""
    across = [i for i in range(3) if i != axis]
    hits = _probe(there, axis, [(spot[i] + spot[i + 3]) / 2 for i in across], [0.96 * (spot[i + 3] - spot[i]) for i in across])
    if not hits:
        return 0.0
    first = hits[-1] if way > 0 else hits[0]
    return abs(face - (first[0] if way > 0 else first[1]))


# ------------------------------------------------------------- what it holds


def give_room(built: Built, name: str, thing: Manifold, parts: list[Manifold], hollow: bool) -> tuple[Manifold, list[Manifold], Manifold | None]:
    """The thing where it fits: as it was said, else on the floor of the room inside. Else (the thing, its parts, the room that has to be cut for it)."""
    from manifold3d import Manifold

    body = solid._all(built.bodies.values())
    if body.is_empty() or (thing ^ body).volume() <= max(0.05, 2e-4 * thing.volume()):
        return thing, parts, None
    b, t = body.bounding_box(), thing.bounding_box()
    if hollow:
        move = [(b[i] + b[i + 3] - t[i] - t[i + 3]) / 2 for i in range(2)]
        for up in (x * 0.25 for x in range(4 * int(min(400.0, b[5] - b[2])) + 1)):
            by = (move[0], move[1], b[2] + up - t[2])
            if (thing.translate(by) ^ body).volume() < 1e-3:
                by = (by[0], by[1], by[2] + 0.2)
                return thing.translate(by), [p.translate(by) for p in parts], None
            left = thing.translate((by[0], by[1], by[2] + 0.2)) - body
            if up and len(left.decompose()) == 1 and left.volume() > 0.97 * thing.volume() and all(abs(a - c) < 1e-3 for a, c in zip(solid.extent(left), solid.extent(thing), strict=True)):  # only its corners do not fit
                built.notes.append(f"the corners of the room are round, those of {name} have to be at least as round, so look at them")
                return left, [left], None
        return thing, parts, None  # the room is too small for it, and that is said
    inside = all(t[i] >= b[i] + solid.THINNEST and t[i + 3] <= b[i + 3] - solid.THINNEST for i in range(2)) and t[2] >= b[2] + solid.THINNEST
    if not inside:
        return thing, parts, None
    air = 0.3
    size = [t[i + 3] - t[i] for i in range(3)]
    wide = thing.translate(tuple(-(t[i] + t[i + 3]) / 2 for i in range(3))).scale(tuple((s + 2 * air) / s for s in size)).translate(tuple((t[i] + t[i + 3]) / 2 for i in range(3)))
    high = max(b[5], t[5]) + OUT  # it is put in from above
    return thing, parts, Manifold.batch_hull([wide, wide.translate((0, 0, high - t[5]))])
