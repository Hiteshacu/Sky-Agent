"""Ready pieces for designs, and where they go. A small AI knows that a mug is hollow and has a handle at its side, but it is bad at
working out where in space that is. So it may say "a hollow cylinder", "a handle, on the right", and the numbers are computed here.

- "hollow box", "hollow cylinder": walls of one thickness, open on one side, with as many rooms as wished.
- "handle": half a ring that stands out of a side. "arm": a hook that stands out of a side, with its tip up.
- "rest": a foot, a back that leans, and an edge in front, for what leans on it: a phone, a tablet, a book, a picture.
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
OWN = ("handle", "arm", "rest")  # made in this file
SHAPES = (*HOLLOW, *OWN)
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
        if p.shape == "hollow cylinder" and p.faces in ("up", "down") and p.size[1] == p.size[2] != p.size[0]:
            p = replace(p, size=(p.size[0], p.size[0], p.size[2]))  # [width, height, height]: a mug is round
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


def on_a_plate(part: Part, there: Manifold, known: Mapping[str, float]) -> Part:
    """An arm that was put on the narrow edge of a plate belongs on its large face, and so does a hole that is wider than the edge. It keeps how far it sticks out and how high its tip is."""
    size = solid.extent(there)
    if part.shape == "arm" and (out := SIDES.get(part.on or "front", SIDES["front"])[0]) != 2:
        try:
            wide, deep = solid.number(part.size[1 - out], known), solid.number(part.size[out], known)
        except ValueError:
            return part
        if wide > size[1 - out] and deep < wide:  # "80 long, 12 wide": an arm is not wider than what it is on, it sticks out that far
            texts = list(part.size)
            texts[out], texts[1 - out] = texts[1 - out], texts[out]
            part = replace(part, size=(texts[0], texts[1], texts[2]))
    thin = min(range(3), key=lambda i: size[i])
    axis, way = SIDES.get(part.on or "front", SIDES["front"])
    if part.shape not in ("arm", "cylinder") or axis == thin or size[thin] > 0.4 * sorted(size)[1]:
        return part
    if part.shape == "cylinder":
        try:
            wide = min(solid.number(t, known) for t in part.size)
        except ValueError:
            return part
        if part.does != "cut" or wide < 0.8 * size[thin]:
            return part  # a hole that has its place in the edge
    texts = list(part.size)
    texts[axis], texts[thin] = texts[thin], texts[axis]
    side = next(n for n, (a, w) in SIDES.items() if a == thin and w == (1 if thin == 2 else way))
    middle = there.bounding_box()
    at = [f"{(middle[i] + middle[i + 3]) / 2:.6f}" if i == axis else part.at[i] for i in range(3)]
    return replace(part, on=side, size=(texts[0], texts[1], texts[2]), at=(at[0], at[1], at[2] if thin != 2 else "0"))


def missed(part: Part, solids: Sequence[Manifold], there: Manifold) -> bool:
    """Round holes that lie beside the body or in its edge, so that there is no hole at all."""
    if part.does != "cut" or part.on or part.shape != "cylinder" or part.faces not in SIDES or part.turn != ("0", "0", "0") or not re.search(r"holes?\b|screws?\b", part.name.replace("_", " "), re.IGNORECASE):
        return False
    body, axis = there.bounding_box(), SIDES[part.faces][0]
    return any(b[i] < body[i] or b[i + 3] > body[i + 3] for b in (s.bounding_box() for s in solids) for i in range(3) if i != axis)


def upright(part: Part, there: Manifold, known: Mapping[str, float]) -> Part:
    """The handle of something that is higher than it is wide stands up, in whatever order its sizes were written."""
    axis, _ = SIDES.get(part.on or "right", SIDES["right"])
    other = 1 - axis
    try:
        size, body = [solid.number(t, known) for t in part.size], solid.extent(there)
    except ValueError:
        return part
    if axis == 2 or size[2] >= size[other] or body[2] < 0.9 * body[other]:
        return part
    texts = list(part.size)
    texts[2], texts[other] = texts[other], texts[2]
    return replace(part, size=(texts[0], texts[1], texts[2]))


def shaped(part: Part, known: Mapping[str, float]) -> list[Manifold]:
    """The solid of a handle or an arm, standing at the side it is on, with its inner end at 0."""
    from manifold3d import CrossSection, Manifold

    axis, way = SIDES.get(part.on or ("right" if part.shape == "handle" else "front"), SIDES["front"])
    size: Three = tuple(solid.number(t, known) for t in part.size)  # type: ignore[assignment]
    if min(size) <= 0:
        raise ValueError("each of its sizes must be more than 0")
    if part.shape == "rest":
        return [_rest(size, solid.number(part.wall, known), solid.number(part.top, known) or 12.0).translate(tuple(solid.number(t, known) for t in part.at))]
    if part.shape == "arm":
        if axis == 2:  # on a plate that lies: made as if it stood, then laid down; the tip looks to the back
            stands = shaped(replace(part, on="front", size=(part.size[0], part.size[2], part.size[1])), known)
            return [s.rotate((-90 if way > 0 else 90, 0, 0)) for s in stands]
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


def _rest(size: Three, wall: float, gap: float) -> Manifold:
    """Seen from the side: the edge in front, the gap for what stands there, and the back that leans by up to 18 degrees."""
    from manifold3d import CrossSection, Manifold

    wide, deep, high = size
    if deep > 1.6 * high:
        raise ValueError(f"it would lie flat: {solid._mm(deep)} mm deep and only {solid._mm(high)} mm high. size is [width, depth, HEIGHT] as it stands")
    wall = min(wall, deep / 8, high / 8)
    front, begin = -deep / 2, -deep / 2 + wall + gap * 1.06
    end = min(begin + 0.325 * high, deep / 2 - wall * 1.06)
    if end - begin < 0.12 * high:
        raise ValueError(f"what is {solid._mm(high)} mm high has to be at least {solid._mm(wall * 2.1 + gap * 1.06 + 0.3 * high)} mm deep to lean safely, and it is {solid._mm(deep)} mm deep")
    edge = wall + min(max(6.0, 0.8 * gap), 0.25 * high)
    side = [[(front, 0), (deep / 2, 0), (deep / 2, wall), (front, wall)], [(front, 0), (front + wall, 0), (front + wall, edge), (front, edge)], [(begin, 0), (begin + 1.06 * wall, 0), (end + 1.06 * wall, high), (end, high)]]
    profile = CrossSection([side[0]]) + CrossSection([side[1]]) + CrossSection([side[2]])
    return Manifold.extrude(profile, wide).translate((0, 0, -wide / 2)).rotate((90, 0, 90))


def put_on(part: Part, solids: list[Manifold], there: Manifold, known: Mapping[str, float], main: Manifold | None = None) -> list[Manifold]:
    """Moved to its side of what is there; ``main`` is the largest piece of that, without its handle or arm. x, y and z along that side stay as they were said; a group of copies has its middle there."""
    from manifold3d import Manifold, OpType

    if part.does == "cut" and part.shape != "text" and len(solids) > 1:  # each hole goes through its own wall
        group = Manifold.batch_boolean(solids, OpType.Add).bounding_box()
        axis, at = SIDES[part.on][0], [solid.number(t, known) for t in part.at]
        off = [0.0 if i == axis else at[i] - (group[i] + group[i + 3]) / 2 if i < 2 else 0.0 for i in range(3)]
        body = there.bounding_box()
        if axis != 2 and abs(at[2]) < 1e-6:
            off[2] = (body[2] + body[5] - group[2] - group[5]) / 2
        mids, closer = [0.0] * 3, [1.0] * 3
        first = solids[0].bounding_box()
        for i in range(3):
            if i == axis:
                continue
            one, all_, face = first[i + 3] - first[i], group[i + 3] - group[i], body[i + 3] - body[i]
            mids[i], room = (group[i] + group[i + 3]) / 2, face - 1.2 * one  # a rim stays around the holes
            if group[i] + off[i] < body[i] + 0.4 * one or group[i + 3] + off[i] > body[i + 3] - 0.4 * one:  # they do not all lie on this side
                if all_ > room and all_ > one + 0.1:
                    closer[i] = max(0.1, (room - one) / (all_ - one))
                off[i] = (body[i] + body[i + 3]) / 2 - mids[i]
        found = []
        for s in solids:
            b = s.bounding_box()
            mid = [mids[i] + ((b[i] + b[i + 3]) / 2 - mids[i]) * closer[i] + off[i] for i in range(3)]
            place = replace(part, at=_texts([mid[0], mid[1], mid[2] - (b[5] - b[2]) / 2 or 1e-5]))
            found += put_on(place, [s], there, known, main)
        return found
    axis, way = SIDES[part.on or ("right" if part.shape == "handle" else "front")]
    main = there if main is None else main
    side, shares = main.bounding_box(), _flat_part(main, axis)
    if part.shape == "text":
        solids = [_smaller(s, main, axis) for s in solids]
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
        if part.shape in ("text", "handle"):  # not beyond the edge of its side
            half = shares[i] * (side[i + 3] - side[i]) / 2 - (box[i + 3] - box[i]) / 2
            now, middle = (box[i] + box[i + 3]) / 2 + move[i], (side[i] + side[i + 3]) / 2
            move[i] += middle + max(-max(half, 0.0), min(max(half, 0.0), now - middle)) - now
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
        if part.shape == "text" and part.does == "add" and sag > 0.3 and axis < 2:  # around something round every letter stands out equally far
            by = [1 + 2 * depth / (side[i + 3] - side[i]) if i < 2 else 1.5 for i in range(3)]
            mid = [(side[i] + side[i + 3]) / 2 for i in range(3)]
            around = main.hull().translate(tuple(-m for m in mid)).scale(tuple(by)).translate(tuple(mid))
            return [kept for s in solids if not (kept := s.translate(tuple(move)) ^ around).is_empty()]
    elif part.shape == "handle":
        move[axis] = face - way * STICKS  # its middle is on the surface; the inner half goes into the body
    else:
        inner = box[axis] if way > 0 else box[axis + 3]
        move[axis] = face - way * (STICKS + min(_sag(there, spot, axis, way, face), 0.3 * (body[axis + 3] - body[axis]))) - inner
    return [s.translate(tuple(move)) for s in solids]


def _flat_part(there: Manifold, axis: int) -> list[float]:
    """Which share of a side words can stand on: something round goes back towards its edges."""
    body, shares = there.bounding_box(), [0.0] * 3
    others = [i for i in range(3) if i != axis]
    deep = body[axis + 3] - body[axis]
    for k, i in enumerate(others):
        spot = [(body[n] + body[n + 3]) / 2 for n in others]
        spot[k] = body[i] + 0.04 * (body[i + 3] - body[i])
        hits = _probe(there, axis, spot, (0.1, 0.1))
        shares[i] = 0.62 if not hits or min(body[axis + 3] - hits[-1][1], hits[0][0] - body[axis]) > 0.1 * deep else 0.92
    return shares


def _smaller(s: Manifold, there: Manifold, axis: int) -> Manifold:
    """Words that are wider than the side they are on, or that go too far around something round, are made smaller. Raised words are no blocks."""
    box, body, shares = s.bounding_box(), there.bounding_box(), _flat_part(there, axis)
    size = [box[i + 3] - box[i] for i in range(3)]
    by = min(1.0, *(shares[i] * (body[i + 3] - body[i]) / max(1e-6, size[i]) for i in range(3) if i != axis))
    high = min(size[i] for i in range(3) if i != axis) * by
    flat = max(1.2, 0.15 * high) / size[axis] if size[axis] > max(3.0, 0.4 * high) else 1.0
    if by >= 1 and flat >= 1:
        return s
    mid = [(box[i] + box[i + 3]) / 2 for i in range(3)]
    return s.translate(tuple(-m for m in mid)).scale(tuple(flat if i == axis else by for i in range(3))).translate(tuple(mid))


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


def opened_up(solid_: Manifold, rooms: Manifold, body: Manifold, whole: Manifold) -> Manifold | None:
    """An opening that begins in the room and ends before the outside is meant to go out through the wall next to it. What still has to be cut for that."""
    from manifold3d import Manifold

    box, outer, walls = solid_.bounding_box(), whole.bounding_box(), whole - rooms  # as they were before any opening
    if (solid_ ^ rooms).volume() < 1e-3 * solid_.volume():
        return None  # it has nothing to do with the room
    touched = solid_ ^ walls
    for i in range(3):
        for k in (i, i + 3):  # does it go through the skin on this side, with more than a corner of it?
            if touched.is_empty() or abs(touched.bounding_box()[k] - outer[k]) > 1e-3:
                continue
            low, high = [outer[n] - OUT for n in range(3)], [outer[n + 3] + OUT for n in range(3)]
            low[i], high[i] = (outer[k] - 0.3, outer[k]) if k > 2 else (outer[k], outer[k] + 0.3)
            skin = Manifold.cube(tuple(high[n] - low[n] for n in range(3))).translate(tuple(low))
            if (touched ^ skin).volume() > 0.5 * (solid_ ^ skin).volume():
                return None  # it is open to the outside already
    ways = []
    for axis in range(3):
        for way in (-1, 1):
            far = outer[axis + 3] - box[axis + 3] if way > 0 else box[axis] - outer[axis]
            long = Manifold.batch_hull([solid_, solid_.translate(tuple(way * (far + OUT) if i == axis else 0.0 for i in range(3)))])
            if far > 0 and (long ^ walls).volume() > 1e-3:
                ways.append((far, axis, way, long))
    way_out = min(ways, key=lambda w: w[:3])[3] if ways else None
    return way_out if way_out is not None and (way_out ^ body).volume() > 1e-3 else None


# ------------------------------------------------------------- what it holds


def give_room(built: Built, name: str, thing: Manifold, parts: list[Manifold], hollow: bool) -> tuple[Manifold, list[Manifold], Manifold | None]:
    """The thing where it fits: as it was said, else on the floor of the room inside. Else (the thing, its parts, the room that has to be cut for it)."""
    from manifold3d import Manifold

    body = solid._all(built.bodies.values())
    if body.is_empty() or (thing ^ body).volume() <= max(0.05, 2e-4 * thing.volume()):
        return thing, parts, None
    b, t = body.bounding_box(), thing.bounding_box()
    floor = min(2.0, b[5] - b[2] - (t[5] - t[2]))
    if not hollow and floor >= solid.THINNEST and all(t[i] >= b[i] + solid.THINNEST and t[i + 3] <= b[i + 3] - solid.THINNEST for i in range(2)) and abs(t[2] - b[2]) < solid.THINNEST:
        thing, parts = thing.translate((0, 0, b[2] + floor - t[2])), [p.translate((0, 0, b[2] + floor - t[2])) for p in parts]  # it was put at the height of the ground, where the floor has to be
        t = thing.bounding_box()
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
