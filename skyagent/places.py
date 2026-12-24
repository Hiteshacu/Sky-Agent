"""Where the openings go. A page or the user says "4.5 mm below the top" or "in the middle of the lower edge"; small AIs are
bad at turning that into numbers, so it is done here. What nobody said stays the AI's guess, and the user is told so.

A thing that lies flat has its top end at the back (y grows towards it).
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace

from . import solid
from .solid import Part, Plan

_FROM = re.compile(r"\b(?:from|below|above|under|to)\s+(?:the\s+|its\s+)?(?:very\s+)?(?P<end>top|upper|bottom|lower)\b", re.IGNORECASE)
_EDGE = re.compile(r"\b(?:edge|side)\b", re.IGNORECASE)
_LEAN = re.compile(r"\blean", re.IGNORECASE)
_WHAT_LEANS = {"wide": re.compile(r"\b(?:width|wide)\b", re.IGNORECASE), "high": re.compile(r"\b(?:height|high|tall|length|long)\b", re.IGNORECASE), "thick": re.compile(r"\b(?:thickness|thick)\b", re.IGNORECASE)}
_OF_THE_STAND = re.compile(r"\b(?:stand|base|foot|back|rest|wall|walls|plate|plates|surface|gap|air|clearance|edge|lip|total|outer|slot|angle|support|cable|camera|button|hole)s?\b", re.IGNORECASE)
_OWN_PART = re.compile(r"\b(?:cables?|charg\w+|usb|speakers?|buttons?|holes?|text|name|letters|logo|pens?|pencils?|cards?|drawer|box)\b", re.IGNORECASE)  # more than a stand has by itself
_PLUG = re.compile(r"\b(?:cables?|charg\w+|usb|ports?|sockets?|plugs?|speakers?)\b", re.IGNORECASE)  # at the lower end of what stands there
_FREE = re.compile(r"\b(?:cameras?|lens\w*|buttons?|flash|keys?|screens?|display|sensors?)\b", re.IGNORECASE)  # nothing of a stand is in front of these
_COVER = re.compile(r"\b(?:cases?|covers?|shells?|bumpers?|skins?)\b", re.IGNORECASE)
_PRESSED = re.compile(r"\b(?:buttons?|switch(?:es)?|volume|power|keys?)\b", re.IGNORECASE)  # at the sides of a flat thing
_AT = re.compile(r"\b(?:in|on|at|along)\s+(?:the\s+)?(?:(?:middle|centre|center)\s+of\s+(?:the\s+)?)?(?P<end>top|upper|bottom|lower)\s+(?:edge|end|side)\b", re.IGNORECASE)
_NO_NAME = set("top upper bottom lower edge edges end side distance from to below above under the its of and for with page says how far height width high wide mm opening openings cutout cutouts room hole holes left right back front phone body case cover part middle centre center".split())
SLACK = 1.5  # mm; nearer than that is right


def _names(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z]{3,}", text.lower().replace("_", " ")) if w not in _NO_NAME}


def _box(part: Part, known: Mapping[str, float]) -> tuple[float, ...] | None:
    try:
        whole = solid._all(solid.shaped(replace(part, on=""), known))
    except ValueError:
        return None
    return None if whole.is_empty() else tuple(whole.bounding_box())


def _around(parts: Sequence[Part], known: Mapping[str, float]) -> tuple[float, ...] | None:
    boxes = [b for p in parts if (b := _box(p, known))]
    return tuple(min(b[i] for b in boxes) for i in range(3)) + tuple(max(b[i] for b in boxes) for i in range(3, 6)) if boxes else None


def _into_the_edge(plan: Plan, i: int, thing: tuple[float, ...], body: tuple[float, ...], top: bool, known: Mapping[str, float]) -> None:
    """A socket in the edge of the thing: the opening leads from there through the wall at that end, and is no higher than the socket needs."""
    p, box = plan.parts[i], _box(plan.parts[i], known)
    if box is None or p.turn != ("0", "0", "0"):
        return
    inner, outer = (thing[4] - 1, body[4] + 1) if top else (thing[1] + 1, body[1] - 1)
    if min(box[1], box[4]) <= min(inner, outer) + 1.01 and max(box[1], box[4]) >= max(inner, outer) - 1.01 and p.faces not in ("up", "down"):
        return  # it does already
    wide, deep, high = box[3] - box[0], box[4] - box[1], box[5] - box[2]
    tall = min(high, deep) if deep >= 1.5 else high  # drawn as seen on the edge, but lying: its second size is the height of the socket
    size = (f"{wide:.2f}", f"{abs(outer - inner):.2f}", f"{tall:.2f}")
    plan.parts[i] = replace(p, size=size, at=(p.at[0], f"{(inner + outer) / 2:.2f}", f"{(thing[2] + thing[5] - tall) / 2:.2f}"), faces="back" if top else "front")


def to_lean(plan: Plan) -> bool:
    """What leans on a stand has a size, and out of it come the sizes of the stand: high enough, deep enough, with an edge in front.
    Small AIs put flat boxes there, so a stand that lies flat is made anew. What it has besides (a name) stays; a hole for a cable goes
    through the edge in front, where the lower end stands. Its old place means nothing any more."""
    known, _ = solid.numbers(plan.values)
    lean = next((i for i, w in enumerate(plan.wishes, 1) if _LEAN.search(w)), 0)
    whole = _around([p for p in plan.parts if p.does == "add"], known)
    if not lean or whole is None:
        return False
    sizes = {k: next((known[v.name] for v in plan.values.values() if v.name in known and which.search(v.what) and not _OF_THE_STAND.search(v.what)), 0.0) for k, which in _WHAT_LEANS.items()}
    wide = sizes["wide"] or whole[3] - whole[0]
    tall = max(sizes["high"], 1.2 * wide if not sizes["high"] else 0.0)
    rests = [p for p in plan.parts if p.shape == "rest"]
    high = whole[5] - whole[2]
    if high >= 0.7 * max(whole[3] - whole[0], whole[4] - whole[1]) and high >= 0.4 * tall or rests and _box(rests[0], known) and high >= 0.4 * tall:
        return False
    up = min(max(0.62 * tall, 60.0), 220.0)
    look = next((p for p in plan.parts if p.does == "add"), Part("stand"))
    rest = Part("stand", shape="rest", size=(f"{max(wide + 6, 0.6 * wide):.1f}", f"{0.85 * up:.1f}", f"{up:.1f}"), wall="4", top=f"{sizes['thick'] or 12:g}", wish=lean, body=look.body, colour=look.colour, material=look.material)
    plan.parts[:] = [rest] + [p for p in plan.parts if p.shape == "text" or p.does != "holds" and p.shape != "rest" and _OWN_PART.search(p.name.replace("_", " ")) and not (p.does == "cut" and _FREE.search(p.name.replace("_", " ")))]
    plan.wishes[:] = [w for i, w in enumerate(plan.wishes, 1) if i == lean or _OWN_PART.search(w) and not _FREE.search(w)]
    kept = {w: i for i, w in enumerate(plan.wishes, 1)}
    rest_at = next(i for w, i in kept.items() if _LEAN.search(w))
    plan.parts[0] = replace(rest, wish=rest_at)
    plan.parts[1:] = [replace(p, wish=0) for p in plan.parts[1:]]
    deep, thick = 0.85 * up, float(plan.parts[0].top)
    slot, done = (-deep / 2 - 1, -deep / 2 + 4 + thick), False
    for i, p in enumerate(plan.parts[:]):
        if p.does == "cut" and p.shape != "text" and _PLUG.search(p.name.replace("_", " ")):
            box = _box(p, known)
            across = min(max(box[3] - box[0], 12.0), 0.4 * wide) if box else 12.0
            plan.parts[i] = Part(p.name, "cut", size=(f"{across:.1f}", f"{slot[1] - slot[0]:.2f}", f"{up:.1f}"), at=("0", f"{sum(slot) / 2:.2f}", "-1"), faces="up", body=p.body) if not done else replace(p, does="")
            done = True
    plan.parts[:] = [p for p in plan.parts if p.does]
    return True


def room_inside(plan: Plan) -> bool:
    """A cover around a flat thing is computed out of the thing: the thing, air, walls. Small AIs forget the room, or make the cover as large as
    its room, so that no wall is left. A cover whose room and walls are there stays as it was planned."""
    known, _ = solid.numbers(plan.values)
    i = next((k for k, p in enumerate(plan.parts) if p.does == "holds" and p.shape == "box" and p.turn == ("0", "0", "0")), -1)
    shells = [(k, b) for k, p in enumerate(plan.parts) if p.does == "add" and p.shape in ("box", "hollow box") and p.faces in ("up", "down") and not p.on and p.turn == ("0", "0", "0") and (b := _box(p, known))]
    thing = _box(plan.parts[i], known) if i >= 0 else None
    if thing is None or not shells or thing[5] - thing[2] > 0.4 * min(thing[3] - thing[0], thing[4] - thing[1]):
        return False
    s, shell = max(shells, key=lambda x: (x[1][3] - x[1][0]) * (x[1][4] - x[1][1]))
    if not _COVER.search(f"{plan.name} {plan.parts[s].name}".replace("_", " ")) or any(abs(shell[k + 3] - shell[k] - thing[k + 3] + thing[k]) > 16 for k in (0, 1)):
        return False  # something larger that also holds it
    rooms = [(k, b) for k, p in enumerate(plan.parts) if p.does == "cut" and p.shape in ("box", "hollow box") and not solid._OPENING.search(p.name.replace("_", " ")) and (b := _box(p, known)) and (b[3] - b[0]) * (b[4] - b[1]) > 0.6 * (thing[3] - thing[0]) * (thing[4] - thing[1])]
    if plan.parts[s].shape == "hollow box" or any(all(b[k + 3] - b[k] >= thing[k + 3] - thing[k] - 0.01 and shell[k + 3] - shell[k] - b[k + 3] + b[k] >= 1.6 for k in (0, 1)) for _, b in rooms):
        return False

    def chosen(which: str, low: float, high: float, normal: float) -> float:
        fits = (known[v.name] for v in plan.values.values() if v.name in known and re.search(rf"\b(?:{which})\b", f"{v.name.replace('_', ' ')} {v.what}", re.IGNORECASE) and low <= known[v.name] <= high)
        return next(fits, normal)

    air, wall = chosen("gap|air|clearance", 0.1, 1.0, 0.3), chosen("walls?", 1.0, 5.0, 1.8)
    wide, long, thick = (thing[k + 3] - thing[k] for k in range(3))
    old, held = plan.parts[s], plan.parts[i]
    corner = solid.number(held.round, known) + air
    cover = replace(old, shape="box", size=(f"{wide + 2 * (air + wall):.2f}", f"{long + 2 * (air + wall):.2f}", f"{wall + thick + air + 1:.2f}"), at=("0", "0", "0"), faces="up", round=f"{corner + wall:.2f}")
    room = Part("room", "cut", size=(f"{wide + 2 * air:.2f}", f"{long + 2 * air:.2f}", f"{thick + 5:.2f}"), at=("0", "0", f"{wall:.2f}"), round=f"{corner:.2f}", body=old.body)
    gone = {k for k, _ in rooms}
    plan.parts[i] = replace(held, at=("0", "0", f"{wall + air / 2:.2f}"))
    parts = [cover if k == s else p for k, p in enumerate(plan.parts) if k not in gone]
    last = max((k for k, p in enumerate(parts) if p.does == "add" and not p.on and p.shape != "text"), default=0)
    plan.parts[:] = [*parts[: last + 1], room, *parts[last + 1 :]]
    return True


def _into_the_side(plan: Plan, i: int, thing: tuple[float, ...], body: tuple[float, ...], known: Mapping[str, float]) -> None:
    """Buttons are at the sides of a flat thing. An opening for them that only goes through the back behind it moves into the nearer side."""
    p, box = plan.parts[i], _box(plan.parts[i], known)
    one = _box(replace(p, copies="1"), known)
    if box is None or one is None or one[0] < thing[0] - 0.5 or one[3] > thing[3] + 0.5 or p.turn != ("0", "0", "0"):
        return
    middle, quarter = (thing[0] + thing[3]) / 2, (thing[3] - thing[0]) / 4
    both = one[0] < middle - quarter and box[3] > middle + quarter  # the copies are for the other side
    left = one[0] + one[3] < thing[0] + thing[3]
    outer, inner = (body[0] - 1, thing[0] + 1) if left else (body[3] + 1, thing[3] - 1)
    tall = 0.6 * (thing[5] - thing[2])
    size = (f"{abs(outer - inner):.2f}", f"{max(box[4] - box[1], 10):.2f}", f"{tall:.2f}")
    plan.parts[i] = replace(p, shape="box", size=size, at=(f"{(outer + inner) / 2:.2f}", f"{(box[1] + box[4]) / 2:.2f}", f"{(thing[2] + thing[5] - tall) / 2:.2f}"), faces="up", copies="2" if both else "1", step=(f"{2 * middle - outer - inner:.2f}" if both else "0", "0", "0"), around=False, on="", round="0")


def corners_together(plan: Plan) -> None:
    """A room with sharp corners inside a shell with round ones cuts the shell open at its corners. The room gets round ones as well,
    unless what goes in has sharper ones: then the shell is less round."""
    known, _ = solid.numbers(plan.values)
    held = next((p for p in plan.parts if p.does == "holds" and p.shape == "box"), None)
    for i, room in enumerate(plan.parts):
        if room.does != "cut" or room.shape != "box" or room.faces != "up" or room.on or solid._OPENING.search(room.name.replace("_", " ")) or (inner := _box(room, known)) is None:
            continue
        for k, shell in enumerate(plan.parts):
            if shell.does != "add" or shell.shape != "box" or shell.faces != "up" or shell.on or shell.body != room.body or (outer := _box(shell, known)) is None:
                continue
            walls = [inner[0] - outer[0], inner[1] - outer[1], outer[3] - inner[3], outer[4] - inner[4]]
            large, small = solid.number(shell.round, known), solid.number(room.round, known)
            wall = min(walls)
            if wall < 0.4 or large <= 0 or large - math.hypot(max(large - small - wall, 0.0), max(large - small - wall, 0.0)) - small >= 0.8 * wall:
                continue
            sharp = solid.number(held.round, known) if held is not None else large
            fits = max(large - wall, small)
            if sharp >= fits - 0.5:
                plan.parts[i] = room = replace(room, round=f"{fits:.2f}")
            else:
                plan.parts[i] = room = replace(room, round=f"{sharp:.2f}")
                plan.parts[k] = replace(shell, round=f"{min(large, sharp + 1.4 * wall):.2f}")


def round_as_said(plan: Plan, high: float, wide: float) -> None:
    """A mug "90 mm high and 80 mm wide": its round body stands and is that wide on the outside. Small AIs write [width, height, wall] or add the wall."""
    known, _ = solid.numbers(plan.values)
    sizes: dict[int, float] = {}
    for i, p in enumerate(plan.parts):
        try:
            if p.does == "add" and not p.on and p.shape not in ("text", "handle", "arm", "ring"):
                one, two, three = (solid.number(t, known) for t in p.size)
                sizes[i] = one * two * three
        except ValueError:
            continue
    if not sizes:
        return
    i = max(sizes, key=lambda k: sizes[k])
    main = plan.parts[i]
    if main.shape not in ("cylinder", "hollow cylinder") or main.faces != "up" or any(t not in ("0", "0.0") for t in main.turn):
        return
    x, y, z = (solid.number(t, known) for t in main.size)
    if high and abs(z - high) > 0.05 and abs(y - high) < 0.05:
        main = replace(main, size=(main.size[0], main.size[0], main.size[1]))
        y = x
    if wide and 0.02 < max(abs(x - wide), abs(y - wide)) < 0.25 * wide:
        main = replace(main, size=(f"{wide:g}", f"{wide:g}", main.size[2]))
    plan.parts[i] = main


def put_right(plan: Plan, lines: Sequence[str], used: set[str] | None = None) -> list[str]:
    """Moves the openings to where a size or a sentence puts them. Returns those whose place nobody said; ``used``: the values that went into it."""
    known, _ = solid.numbers(plan.values)
    thing = next((b for p in plan.parts if p.does == "holds" and (b := _box(p, known))), None)
    if thing is None or thing[4] - thing[1] <= thing[5] - thing[2]:
        return []  # only for what lies flat in it: then it is clear where its top end is
    low, high, middle = thing[1], thing[4], (thing[1] + thing[4]) / 2
    body = _around([p for p in plan.parts if p.does == "add" and not p.on], known) or thing
    sure: set[int] = set()
    openings = [i for i, p in enumerate(plan.parts) if p.does == "cut" and p.shape != "text" and solid._OPENING.search(p.name.replace("_", " "))]

    def moved(i: int, by: float) -> None:
        p = plan.parts[i]
        plan.parts[i] = replace(p, at=(p.at[0], f"{solid.number(p.at[1], known) + by:.2f}", p.at[2]))

    for i in openings:  # ``at`` is a middle, counted from the middle; small AIs count from a corner, or give a corner
        if plan.parts[i].on not in ("", "up", "down") or (box := _box(plan.parts[i], known)) is None:
            continue
        off = [0.0, 0.0]
        for k in (0, 1):
            half = (body[k + 3] - body[k]) / 2
            if (box[k] > body[k + 3] or box[k + 3] < body[k]) and abs((box[k] + box[k + 3]) / 2 - body[k] - half - half) < half:
                off[k] = -half
        if -0.1 < box[3] < 1.2 and box[0] < -3:  # its right edge is the middle: at was the left corner of something in the middle
            off[0] = -(box[0] + box[3]) / 2
        if any(off):
            p = plan.parts[i]
            plan.parts[i] = replace(p, at=(f"{solid.number(p.at[0], known) + off[0]:.2f}", f"{solid.number(p.at[1], known) + off[1]:.2f}", p.at[2]))

    for v in plan.values.values():
        if v.source != "user" and not v.source.startswith("page") or not (m := _FROM.search(v.what)) or v.name not in known:
            continue
        about, far = _names(v.what), known[v.name]
        mine = [(i, b) for i in openings if _names(plan.parts[i].name) & about and plan.parts[i].on in ("", "up", "down") and (b := _box(plan.parts[i], known))]
        if not mine or not 0 <= far < high - low:
            continue
        i, box = max(mine, key=lambda x: (x[1][3] - x[1][0]) * (x[1][4] - x[1][1]))
        real = next((known[o.name] for o in plan.values.values() if o is not v and o.name in known and re.search(r"\bheight\b", o.what, re.IGNORECASE) and not re.search(r"\b(?:above|thick)", o.what) and _names(o.what) & about), 0.0)
        if used is not None:
            used.add(v.name)
        lost = {k for k, b in mine if k != i and not _PRESSED.search(plan.parts[k].name.replace("_", " ")) and (b[0] < box[0] - 1 or b[1] < box[1] - 1 or b[3] > box[3] + 1 or b[4] > box[4] + 1)}
        for k in lost:  # a second hole for the same that is not inside the one with its size: what it is for is open already
            plan.parts[k] = replace(plan.parts[k], size=plan.parts[i].size, at=plan.parts[i].at, shape=plan.parts[i].shape, faces=plan.parts[i].faces, round=plan.parts[i].round, copies="1", around=False)
        mine = [(k, box if k in lost else b) for k, b in mine]
        air = (box[4] - box[1] - real) / 2
        air = air if 0 <= air <= 4 else 0.3
        by = high - far + air - box[4] if m["end"].lower() in ("top", "upper") else low + far - air - box[1]
        for k, other in mine:
            if abs(by) > SLACK and (k == i or other[1] >= box[1] - 1 and other[4] <= box[4] + 1):  # the lens inside the camera goes with it
                moved(k, by)
            sure.add(k)
    for i in openings:
        p, there = plan.parts[i], _box(plan.parts[i], known)
        said, at = next(((m["end"].lower(), m[0]) for line in lines if (m := _AT.search(line)) and _names(p.name) & _names(line) and not _FROM.search(line)), ("", ""))
        if i in sure or not said or there is None:
            continue
        top = said in ("top", "upper")
        sure.add(i)
        if p.on in ("front", "back"):
            plan.parts[i] = replace(p, on="back" if top else "front", faces="back" if top else "front")
        elif ((there[1] + there[4]) / 2 > middle) != top and p.on in ("", "up", "down"):
            moved(i, 2 * middle - there[1] - there[4])
        if _EDGE.search(at) and plan.parts[i].on in ("", "up", "down"):
            _into_the_edge(plan, i, thing, body, top, known)
    for i in openings:
        if i not in sure and _PRESSED.search(plan.parts[i].name.replace("_", " ")):
            _into_the_side(plan, i, thing, body, known)
    return [plan.parts[i].name.replace("_", " ") for i in openings if i not in sure]
