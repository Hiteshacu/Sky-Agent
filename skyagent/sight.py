"""Seeing the screen as a person does: what a box without a name is for, "the button next to Cancel", "the second box",
"the blue one", and telling the user what is there.

Everything here works with names, kinds and places only, so it is the same for every program and page.
"""

from __future__ import annotations

import colorsys
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import names

if TYPE_CHECKING:
    from PIL import Image

    from .screen import Element
    from .winapi import Rect

# ------------------------------------------------------------ boxes without a name

_BOXES = ("edit", "combobox", "spinner", "slider")
_TICKS = ("checkbox", "radio")


def _rows(a: Rect, b: Rect) -> bool:
    """Do they stand side by side?"""
    return min(a.bottom, b.bottom) - max(a.top, b.top) >= 0.5 * max(1, min(a.height, b.height))


def _columns(a: Rect, b: Rect) -> int:
    return min(a.right, b.right) - max(a.left, b.left)


def label_boxes(elements: Sequence[Element], texts: Sequence[tuple[Rect, str]]) -> None:
    """Write next to each box what the words beside it say: on its left, or right above it; for a tick box on its right."""
    words = [(r, t.strip(" :*")) for r, t in texts if 1 < len(t.strip(" :*")) <= 80]
    for e in elements:
        box = e.kind in _BOXES or e.editable and e.kind != "document"
        if not box and e.kind not in _TICKS:
            continue
        r = e.rect
        others = [o.rect for o in elements if o is not e and (o.kind in _BOXES or o.editable or o.kind in _TICKS) and o.kind != "document"]
        def free(t: Rect, r: Rect = r, others: list[Rect] = others) -> bool:  # nothing else to fill in lies between the words and the box
            left, right, top, bottom = min(t.right, r.right), max(t.left, r.left), min(t.bottom, r.bottom), max(t.top, r.top)
            if _rows(t, r):
                return not any(_rows(o, r) and left <= o.center[0] <= right for o in others)
            return not any(_columns(o, r) > 0 and top <= o.center[1] <= bottom for o in others)

        inside = [(r.left - t.right, w) for t, w in words if _rows(t, r) and -4 <= r.left - t.right < 260 and free(t)]
        above = [(r.top - t.bottom, w) for t, w in words if -4 <= r.top - t.bottom < 40 and (_columns(t, r) > 0 or abs(t.left - r.left) < 30) and free(t)]
        behind = [(t.left - r.right, w) for t, w in words if _rows(t, r) and -4 <= t.left - r.right < 60 and free(t)]
        for found in ((inside, above) if box else (behind, inside)):
            if found:
                near = min(found)[1]
                e.near = "" if names.plain(near) == names.plain(e.name) else near
                break


# ---------------------------------------------------------------- descriptions


@dataclass(frozen=True, slots=True)
class Spotted:
    """Something on the screen and where it is."""

    name: str
    kind: str
    rect: Rect
    near: str = ""
    editable: bool = False


@dataclass(frozen=True, slots=True)
class Where:
    """A thing described by its looks or its place instead of its name."""

    what: str  # field | button | link | tick | picture | list | any
    name: str = ""
    n: int = 0
    sides: frozenset[str] = frozenset()
    relation: str = ""  # beside | left | right | below | above
    anchor: str = ""
    colour: str = ""


_KINDS = {
    "field": r"(?:text |input |typing |writing |empty |blank )?(?:box|field|input|bar|area|blank|textbox)", "tick": r"(?:check ?box|tick ?box|check mark|radio button|radio|tick)", "link": r"link", "picture": r"(?:picture|photo|image|thumbnail)",
    "list": r"(?:drop ?down(?: list| menu| box)?|list box|combo ?box)", "button": r"(?:button|icon|symbol|sign|logo)", "any": r"(?:one|thing|item|option)",
}  # fmt: skip
_KIND = re.compile(r"(?:(?P<before>.+?) )??(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _KINDS.items() if k != "field") + f"|(?P<field>{_KINDS['field']}))", re.IGNORECASE)
_RELATION = re.compile(
    r"(?P<what>.+?)(?: that is| which is| that's|,)? (?:(?P<left>(?:to|on|at) the left(?: side| hand side)? of|left of|just before|before)|(?P<right>(?:to|on|at) the right(?: side| hand side)? of|right of|just after|after)"
    r"|(?P<beside>(?:right |just )?(?:next to|beside|besides|near(?: to)?|close to|by|with|along with|in the row of|in the same (?:row|line) as|in front of))|(?P<below>(?:right |just )?(?:below|under|underneath|beneath))|(?P<above>(?:right |just )?(?:above|over|on top of)))"
    r" (?:the |my |this |that )?(?P<anchor>.{2,60}?)(?: button| text| label| word| heading| title| field| box)?", re.IGNORECASE)
_SIDE = r"top|bottom|upper|lower|left|right|middle|cent(?:er|re)"
_AT = re.compile(rf"(?P<what>.+?),? (?:at|on|in|to|from|near) (?:the |my )?(?P<sides>(?:(?:{_SIDE}|very|far|extreme|most)[ -]?)+)(?:hand )?(?: ?(?:side|corner|edge|part|end))?(?: (?:of|on|in) (?:the |my |this )?(?:screen|page|window|app|form|display))?", re.IGNORECASE)
_SIDE_FIRST = re.compile(rf"(?P<sides>(?:(?:{_SIDE})(?:most)?[ -])+)(?:(?:side|corner|hand) )?(?P<what>.+)", re.IGNORECASE)
_NTH = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5, "sixth": 6, "6th": 6, "seventh": 7, "7th": 7, "eighth": 8, "8th": 8, "last": -1}
_COLOURS = {"red": "red", "green": "green", "blue": "blue", "yellow": "yellow", "orange": "orange", "purple": "purple", "violet": "purple", "pink": "pink", "black": "black", "white": "white", "grey": "grey", "gray": "grey"}
_SMALL = re.compile(r"^(?:(?:the|a|an|my|this|that|in|on|big|small|little|very|bigger|smaller)\s+)+", re.IGNORECASE)
_SAME = {"upper": "top", "lower": "bottom", "centre": "middle", "center": "middle"}


_CLEAR = re.compile(r"\b(?:next to|beside|left of|right of|below|under|underneath|beneath|above|in the row of|in the same (?:row|line) as)\b", re.IGNORECASE)  # "Sign in with ..." and "News by ..." are names


def _sides(text: str) -> frozenset[str]:
    return frozenset(_SAME.get(s.lower(), s.lower()) for s in re.findall(_SIDE, text, re.IGNORECASE))


def described(said: str) -> Where | None:
    """What a description means; None if it is an ordinary name."""
    said = _SMALL.sub("", " ".join(said.split()).strip(" .,!?\"'“”"))
    relation = anchor = ""
    named = bool(_CLEAR.search(said))
    sides: frozenset[str] = frozenset()
    m = _AT.fullmatch(said)
    if m and (beside := _RELATION.fullmatch(m["what"])) and len(side := _sides(m["sides"]) & {"left", "right", "top", "bottom"}) == 1:  # "next to Cancel, on the right"
        relation, anchor, said = {"left": "left", "right": "right", "top": "above", "bottom": "below"}[next(iter(side))], beside["anchor"], beside["what"]
    elif m:
        said, sides = m["what"], _sides(m["sides"])
    elif m := _RELATION.fullmatch(said):
        relation, anchor, said = next(k for k in ("left", "right", "beside", "below", "above") if m[k]), m["anchor"], m["what"]
    elif m := _SIDE_FIRST.fullmatch(said):
        said, sides = m["what"], _sides(m["sides"])
    m = _KIND.fullmatch(_SMALL.sub("", said))
    if not m:  # "Add next to Tea kettle": its name, and beside what it stands
        return Where("any", said, relation=relation, anchor=anchor) if relation and named and len(said.split()) <= 4 else None
    what = next(k for k in _KINDS if m[k])
    n, colour, rest = 0, "", []
    for word in (m["before"] or "").split():
        low = word.lower().strip(",")
        if low in _NTH and not n:
            n = _NTH[low]
        elif low in _COLOURS and not colour:
            colour = _COLOURS[low]
        elif not _SMALL.match(f"{low} "):
            rest.append(word)
    name = " ".join(rest)
    if not (relation or sides or colour or n and what in ("field", "tick", "list")) or n and name or name and not (relation or sides):
        return None  # "the Save button" is a name, and "the first video" is counted in the list
    if sides and sides >= {"left", "right"} or sides >= {"top", "bottom"}:
        return None
    return Where(what, name, n, sides, relation, anchor, colour)


WINDOW_BUTTONS = re.compile(r"(?:minimi[sz]e|maximi[sz]e|restore(?: down)?|close|system)", re.IGNORECASE)


def _is_a(thing: Spotted, what: str) -> bool:
    if what == "field":
        return thing.editable or thing.kind == "edit"
    if what == "any":
        return thing.kind not in ("document", "text", "group")
    return thing.kind in {"button": ("button", "splitbutton", "image", "link", "custom", "menuitem"), "tick": _TICKS, "link": ("link",), "picture": ("image",), "list": ("combobox", "splitbutton")}[what]


def _inside(a: Rect, b: Rect) -> bool:
    return a != b and b.left <= a.left and b.top <= a.top and a.right <= b.right and a.bottom <= b.bottom


def _gap(a: Rect, b: Rect) -> float:
    return (max(0, a.left - b.right, b.left - a.right) ** 2 + max(0, a.top - b.bottom, b.top - a.bottom) ** 2) ** 0.5


FITS = 0.72  # how well a name has to fit


def _called(said: str, things: Sequence[Spotted], fits: Callable[[str, Spotted], float]) -> list[Spotted]:
    """The things called that, and only the best fitting ones: "Highest price" also sounds a little like "Lowest price"."""
    points = [(fits(said, t), t) for t in things]
    best = max((p for p, _ in points), default=0.0)
    return [t for p, t in points if p >= FITS and p > best - 0.05]


def choose(where: Where, things: Sequence[Spotted], area: Rect | None, fits: Callable[[str, Spotted], float], colour: Callable[[Rect], str] | None = None) -> list[Spotted]:
    """What a description fits, best first; several if it is not clear which is meant."""
    page = max((t.rect for t in things if t.kind == "document"), key=lambda r: r.width * r.height, default=None)
    found = [t for t in things if _is_a(t, where.what) and (where.name or not (t.rect.height < 60 and WINDOW_BUTTONS.fullmatch(t.name)))]
    if where.what == "button" and any(t.kind == "button" for t in found) and not where.name:
        found = [t for t in found if t.kind != "link" or not t.name]
    if page is not None and not where.anchor and (here := [t for t in found if page.contains(*t.rect.center)]):
        found, area = here, page  # not the browser's own buttons
    if where.name:
        found = _called(where.name, found, fits) or ([] if where.what in ("field", "tick", "list") else _called(where.name, [t for t in things if t.kind == "text"], fits))
    found = [t for t in found if not any(o is not t and o.name == t.name and o.name and _inside(o.rect, t.rect) for o in found)]  # a table's cell and the button in it are one
    if where.anchor:
        anchors = _called(where.anchor, [t for t in things if t.kind != "document"], fits)
        anchors = [a for a in anchors if a.name and names.plain(a.name) != names.plain(a.near)] or anchors  # the words themselves, not the box they belong to
        anchors = [a for a in anchors if not any(o is not a and o.kind != "text" and _gap(o.rect, a.rect) == 0 and o.name == a.name for o in anchors)] if len(anchors) > 1 else anchors
        found = _related(where.relation, found, anchors)
    if where.colour and colour is not None:
        found = [t for t in found if colour(t.rect) == where.colour]
    if where.sides and found and area is not None:
        found = _at_side(where.sides, found, area)
    if where.n:
        found = sorted(found, key=lambda t: (t.rect.center[1] // 24, t.rect.left))
        n = where.n - 1 if where.n > 0 else where.n
        found = [found[n]] if -len(found) <= n < len(found) else []
    return found


def _related(relation: str, found: list[Spotted], anchors: list[Spotted]) -> list[Spotted]:
    best: list[tuple[float, Spotted]] = []
    around: list[tuple[float, Spotted]] = []
    for a in anchors:
        for t in found:
            if t is a or t.rect == a.rect or t.kind != "text" and t.name and names.plain(t.name) == names.plain(a.name) and _gap(t.rect, a.rect) == 0:
                continue
            r, b = t.rect, a.rect
            row, column = _rows(r, b), _columns(r, b) > 0 or abs(r.left - b.left) < 30
            right, below = r.center[0] > b.center[0], r.center[1] > b.center[1]
            ok = {"left": row and not right, "right": row and right, "below": column and below and not row, "above": column and not below and not row, "beside": row}[relation]
            far = _gap(r, b)
            if ok and (far < 420 or row):  # a row may be as wide as the window
                best.append((far, t))
            elif relation == "beside" and far < 60:
                around.append((far, t))  # right above or below it: also beside, if nothing stands in the row
    best = best or around
    best.sort(key=lambda b: b[0])
    return [t for i, (far, t) in enumerate(best) if far <= best[0][0] * 1.25 + 6 and t not in [o for _, o in best[:i]]]


def _at_side(sides: frozenset[str], found: list[Spotted], area: Rect) -> list[Spotted]:
    def far(t: Spotted) -> tuple[float, float]:
        x, y = t.rect.center
        across, down = (x - area.left) / max(1, area.width), (y - area.top) / max(1, area.height)
        dx = across if "left" in sides else 1 - across if "right" in sides else abs(across - 0.5) if "middle" in sides else 0.0
        dy = down if "top" in sides else 1 - down if "bottom" in sides else abs(down - 0.5) if "middle" in sides and not sides & {"left", "right"} else 0.0
        return dx, dy

    near = [t for t in found if max(far(t)) <= (0.3 if "middle" in sides else 0.5)]
    near.sort(key=lambda t: sum(far(t)))
    return [t for t in near if sum(far(t)) - sum(far(near[0])) < 0.02]


# "Hello in the box under Name", "in the second box type hello"
_INTO = re.compile(r" (?:in|into|inside|in to|to) (?=(?:the|that|this|my) )", re.IGNORECASE)
_IN_FRONT = re.compile(r"(?:in|into|inside) (?P<where>(?:the|that|this|my) .+?),? (?:please |just |now )*(?:type|write|enter|put|fill in|add)(?: in)? (?P<text>.+)", re.IGNORECASE | re.DOTALL)


def is_a_place(said: str) -> bool:
    """Words that say where something is. They are no name that sounds like another one: "the thing next to Start" is not "Next"."""
    return described(said) is not None or bool(re.search(r"\b(?:next to|beside|left of|right of|below|under|above|at the (?:top|bottom|left|right)|on the (?:left|right|top|bottom)|(?:top|bottom) (?:left|right))\b", said, re.IGNORECASE))


def words_and_place(text: str, begun: bool = True) -> tuple[str, str] | None:
    """What is to be typed and the description of the box it belongs into. ``begun``: "type" was said before the text."""
    if (m := _IN_FRONT.fullmatch(text)) and (w := described(m["where"])) and w.what in ("field", "any", "list"):
        return m["text"], _SMALL.sub("", m["where"])
    for m in _INTO.finditer(text) if begun else ():
        place = text[m.end() :]
        if m.start() and len(place) < 90 and (w := described(place)) and w.what in ("field", "any", "list"):
            return text[: m.start()], _SMALL.sub("", place)
    return None


def colour_of(image: Image.Image, area: Rect, rect: Rect) -> str:
    """The colour a person would name: that of the larger part of a thing."""
    part = image.convert("RGB").crop((rect.left - area.left, rect.top - area.top, rect.right - area.left, rect.bottom - area.top))
    part.thumbnail((40, 40))
    seen: Counter[str] = Counter()
    raw = part.tobytes()
    for r, g, b in zip(raw[::3], raw[1::3], raw[2::3], strict=True):
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s > 0.3 and v > 0.25:
            h *= 360
            seen["red" if h < 14 or h >= 345 else "orange" if h < 42 else "yellow" if h < 70 else "green" if h < 170 else "blue" if h < 255 else "purple" if h < 290 else "pink"] += 1
        else:
            seen["black" if v < 0.25 else "white" if v > 0.93 else "grey"] += 1
    total = sum(seen.values())
    bright = [(n, c) for c, n in seen.items() if c not in ("black", "white", "grey") and n >= 0.25 * total]
    return max(bright)[1] if bright else seen.most_common(1)[0][0] if seen else ""


# ------------------------------------------------------------- what belongs where

_SUITS = (
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), re.compile(r"\be-?mail\b|\brecipient|^to\b", re.IGNORECASE)), (re.compile(r"\+?[\d][\d ()-]{7,14}\d"), re.compile(r"\b(?:phone|mobile|contact|telephone|whatsapp)\b", re.IGNORECASE)),
    (re.compile(r"(?:https?://|www\.)\S+"), re.compile(r"\b(?:website|url|link|web address)\b", re.IGNORECASE)), (re.compile(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"), re.compile(r"\b(?:date|birth|dob)\b", re.IGNORECASE)),
)  # fmt: skip


def suits(text: str, boxes: Sequence[Element]) -> Element | None:
    """The one box these words are clearly made for: an email address goes where "Email" is asked."""
    for looks, label in _SUITS:
        if looks.fullmatch(text.strip()):
            found = [b for b in boxes if label.search(f"{b.name} {b.near}")]
            return found[0] if len(found) == 1 else None
    return None


# --------------------------------------------------------------- telling the user

_PLEASE = r"(?:(?:please|sky|hey|hi|ok|okay|so|and|now|can you|could you|tell me)[\s,]+)*"
_WHOLE = re.compile(
    _PLEASE + r"(?:(?:what|which things?) (?:do|can|are) you (?:see|seeing|look at|looking at|read)(?: (?:here|now|right now|there|(?:on|in) (?:the|my|this) (?:screen|page|window)))*|what(?:'s| is| do i have| all is)(?: there| visible| open| shown)? (?:on|in) (?:the|my|this) (?:screen|page|window)(?: (?:now|right now))?"
    r"|(?:describe|look at|read out|explain) (?:the|my|this) (?:screen|window)|(?:what|which) (?:app|window|program|page|website|site) (?:is (?:this|it|open|in front)|am i (?:on|in))(?: now)?|where am i(?: now)?|can you see (?:the|my|this) screen|do you see (?:the|my|this) screen)", re.IGNORECASE)
_OPEN = re.compile(_PLEASE + r"(?:(?:what|which)(?: all)? (?:apps?|windows?|programs?|applications?|things?|(?P<tabs>tabs?)) (?:are|is|do i have|have i)(?: (?:open(?:ed)?|running|there))?(?: (?:now|right now|on my (?:laptop|screen|computer)|here|in (?:the|my) browser))*|what(?:'s| is| all is) (?:open|running)(?: (?:now|right now))?|(?:show|list|name|read)(?: me| out)? (?:all )?(?:the |my )?(?:open|running) (?:apps?|windows?|programs?|(?P<tabs2>tabs?)))", re.IGNORECASE)
_PARTS = re.compile(_PLEASE + r"(?:what|which) (?:(?P<b>buttons?|links?|things?|options?)|(?P<f>box(?:es)?|fields?)) (?:are|do you see|can i|is)(?: (?:there|here|click|press|fill|fill in|on (?:the|this|my) (?:screen|page|window)|see))*|" + _PLEASE + r"what can i (?:click|press|do) (?:here|on this page|on this screen)", re.IGNORECASE)
_IS_THERE = re.compile(_PLEASE + r"(?:(?:can|do|could) (?:you|u) (?:see|find|notice) (?:the |a |an |my |any )?(?P<a>.{2,60}?)|(?:is|are) there (?:a |an |any |the )?(?P<b>.{2,60}?)|is (?:the |my )?(?P<c>.{2,60}?) (?P<open>open(?:ed)?|running|still open|closed|there|visible|minimi[sz]ed|on (?:the|my|this) screen))(?: (?:here|now|right now|on (?:the|my|this) (?:screen|page|window|laptop)|open))*", re.IGNORECASE)
_ON_SCREEN = re.compile(r"\b(?:window|button|browser|app|tab|page|link|box|field|icon|menu|website)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Question:
    about: str  # whole | windows | tabs | buttons | boxes | thing
    name: str = ""
    certain: bool = True  # surely about the screen, also if nothing there is called that
    opened: bool = False  # "is it open": then it has to be a program or a site


def question(text: str) -> Question | None:
    """Does the user ask what is on the screen?"""
    bare = " ".join(text.replace("’", "'").split()).strip(" .?!")
    if m := re.fullmatch(r"(?:(?:in|on|at) (?:the )?(?:second|first|lower|upper|bottom|top) (?:part|panel|button|half)(?: down| up)?[, ]+)?"
                         r"you can see (.+?)[, ]+(?:right|correct|can’t you|can't you)", bare, re.IGNORECASE):
        return Question("visible_text", m[1].strip(" ,"))
    if _WHOLE.fullmatch(bare):
        return Question("whole")
    if m := _OPEN.fullmatch(bare):
        return Question("tabs" if m["tabs"] or m["tabs2"] else "windows")
    if m := _PARTS.fullmatch(bare):
        return Question("boxes" if m["f"] else "buttons")
    if m := _IS_THERE.fullmatch(bare):
        name = m["a"] or m["b"] or m["c"]
        return Question("thing", re.sub(r"\s+(?:window|app|program|application|button|link|icon|tab|field|box|option|menu)$", "", name, flags=re.IGNORECASE), bool(_ON_SCREEN.search(name)), bool(m["open"] and m["open"] != "there"))
    return None


def listed(found: Iterable[str], most: int = 6) -> str:
    """"Save", "Print" and 4 more."""
    kept = list(dict.fromkeys(f"“{n if len(n) <= 40 else n[:39].rstrip() + '…'}”" for n in found if n.strip()))
    if len(kept) > most:
        return ", ".join(kept[:most]) + f" and {len(kept) - most} more"
    return " and ".join([", ".join(kept[:-1]), kept[-1]]) if len(kept) > 1 else "".join(kept)


def place_of(rect: Rect, area: Rect) -> str:
    """"at the top right"."""
    x, y = (rect.center[0] - area.left) / max(1, area.width), (rect.center[1] - area.top) / max(1, area.height)
    words = " ".join(filter(None, ("top" if y < 0.33 else "bottom" if y > 0.67 else "", "left" if x < 0.33 else "right" if x > 0.67 else "")))
    return f"at the {words}" if words and words not in ("left", "right") else f"on the {words}" if words else "in the middle"
