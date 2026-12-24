"""Where the openings go. A page or the user says "4.5 mm below the top" or "in the middle of the lower edge"; small AIs are
bad at turning that into numbers, so it is done here. What nobody said stays the AI's guess, and the user is told so.

A thing that lies flat has its top end at the back (y grows towards it).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace

from . import solid
from .solid import Part, Plan

_FROM = re.compile(r"\b(?:from|below|above|under|to)\s+(?:the\s+|its\s+)?(?:very\s+)?(?P<end>top|upper|bottom|lower)\b", re.IGNORECASE)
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


def put_right(plan: Plan, lines: Sequence[str]) -> list[str]:
    """Moves the openings to where a size or a sentence puts them. Returns those whose place nobody said."""
    known, _ = solid.numbers(plan.values)
    thing = next((b for p in plan.parts if p.does == "holds" and (b := _box(p, known))), None)
    if thing is None or thing[4] - thing[1] <= thing[5] - thing[2]:
        return []  # only for what lies flat in it: then it is clear where its top end is
    low, high, middle = thing[1], thing[4], (thing[1] + thing[4]) / 2
    sure: set[int] = set()
    openings = [i for i, p in enumerate(plan.parts) if p.does == "cut" and p.shape != "text" and solid._OPENING.search(p.name.replace("_", " "))]

    def moved(i: int, by: float) -> None:
        p = plan.parts[i]
        plan.parts[i] = replace(p, at=(p.at[0], f"{solid.number(p.at[1], known) + by:.2f}", p.at[2]))

    for v in plan.values.values():
        if v.source != "user" and not v.source.startswith("page") or not (m := _FROM.search(v.what)) or v.name not in known:
            continue
        about, far = _names(v.what), known[v.name]
        mine = [(i, b) for i in openings if _names(plan.parts[i].name) & about and plan.parts[i].on in ("", "up", "down") and (b := _box(plan.parts[i], known))]
        if not mine or not 0 <= far < high - low:
            continue
        i, box = max(mine, key=lambda x: (x[1][3] - x[1][0]) * (x[1][4] - x[1][1]))
        real = next((known[o.name] for o in plan.values.values() if o is not v and o.name in known and re.search(r"\bheight\b", o.what, re.IGNORECASE) and not re.search(r"\b(?:above|thick)", o.what) and _names(o.what) & about), 0.0)
        air = (box[4] - box[1] - real) / 2
        air = air if 0 <= air <= 4 else 0.3
        by = high - far + air - box[4] if m["end"].lower() in ("top", "upper") else low + far - air - box[1]
        for k, other in mine:
            if abs(by) > SLACK and (k == i or other[1] >= box[1] - 1 and other[4] <= box[4] + 1):  # the lens inside the camera goes with it
                moved(k, by)
            sure.add(k)
    for i in openings:
        p, there = plan.parts[i], _box(plan.parts[i], known)
        said = next((m["end"].lower() for line in lines if (m := _AT.search(line)) and _names(p.name) & _names(line) and not _FROM.search(line)), "")
        if i in sure or not said or there is None:
            continue
        top = said in ("top", "upper")
        sure.add(i)
        if p.on in ("front", "back"):
            plan.parts[i] = replace(p, on="back" if top else "front", faces="back" if top else "front")
        elif ((there[1] + there[4]) / 2 > middle) != top and p.on in ("", "up", "down"):
            moved(i, 2 * middle - there[1] - there[4])
    return [plan.parts[i].name.replace("_", " ") for i in openings if i not in sure]
