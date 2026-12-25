"""Steps that follow by themselves, so that nobody has to think about each one: the day in a calendar that has opened, and
opening one row of a list after the other to compare them all. No AI is asked here, and nothing in here clicks: it only
tells tasker.py the next step, and the safety questions there hold as for every other step."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from . import names, screen
from .dates import MONTHS

if TYPE_CHECKING:
    from .tasker import View

MOST_ROWS = 8  # of a list are opened one after the other
_MONTH = re.compile(r"\b(" + "|".join(rf"{m[:3]}(?:{m[3:]})?" for m in MONTHS) + r")\.?,? (\d{4})\b", re.IGNORECASE)
_ONWARD = re.compile(r"(?:(?:go to )?(?:the )?next(?: month)?|month forward|forward|[›»→>])\W*", re.IGNORECASE)
_BACKWARD = re.compile(r"(?:(?:go to )?(?:the )?prev(?:ious)?(?: month)?|month back(?:ward)?|[‹«←<])\W*", re.IGNORECASE)
WAY_BACK = re.compile(r"\W*(?:(?:go )?back(?: to (?:the |all |my )?[\w ]{1,30})?|return to (?:the )?[\w ]{1,30}|(?:show |see )?all (?:results|offers))\W*", re.IGNORECASE)
_OPENS = re.compile(r"\b(?:view|see|show|open|details?|seats?|rooms?|read|check|info\w*|menu|more|select|choose|timings?|options?|prices?)\b", re.IGNORECASE)
_EACH = re.compile(r"\b(?:all|each|every|both|compare)\b", re.IGNORECASE)
_PRICE = re.compile(r"(?:₹|\$|€|£|\brs\.?|\binr\b)\s?\d[\d.,]*|\b\d[\d.,]*\s?(?:₹|€|inr|usd|eur)\b", re.IGNORECASE)


# ----------------------------------------------------------------- a day in a calendar


def _month(text: str) -> tuple[int, int] | None:
    m = _MONTH.search(text)
    return (int(m[2]), next(i for i, name in enumerate(MONTHS, 1) if name[:3].lower() == m[1][:3].lower())) if m else None


def day_step(now: View, observation: screen.Observation, day: date) -> dict[str, Any] | None:
    """The click that leads to this day in the calendar on the screen: the day itself, or the arrow to its month. None if there is no calendar, or if it is not clear."""
    def click(number: int) -> dict[str, Any]:
        return {"action": "click", "number": number, "text": "", "enter": False}

    live = [(n, e) for n, e in now.numbered.items() if not e.editable]
    whole = [n for n, e in live if (m := _month(e.name)) == (day.year, day.month) and re.search(rf"(?<!\d){day.day}(?!\d)", _MONTH.sub(" ", e.name))]
    if len(whole) == 1:
        return click(whole[0])  # "Monday, 28 December 2026"
    heads = [(rect, m) for rect, text in [*observation.texts, *((e.rect, e.name) for _, e in live)] if len(text) < 40 and (m := _month(text)) and not re.search(r"\b\d{1,2}\b", _MONTH.sub(" ", text))]
    if not heads or whole:
        return None
    here = [rect for rect, m in heads if m == (day.year, day.month)]
    if here:
        head = here[0]
        others = [rect.center[0] for rect, m in heads if m != (day.year, day.month)]
        found = [n for n, e in live if e.name.strip() == str(day.day) and e.rect.top >= head.top
                 and all(abs(e.center[0] - head.center[0]) <= abs(e.center[0] - x) for x in others)]  # two months side by side: the nearer heading counts
        return click(found[0]) if len(found) == 1 else None
    later = (day.year, day.month) > max(m for _, m in heads)
    arrows = [n for n, e in live if (_ONWARD if later else _BACKWARD).fullmatch((e.name or e.near).strip())]
    return click(arrows[0]) if len(arrows) == 1 else None


# ----------------------------------------------------------------- one row after the other


@dataclass
class Round:
    """Opening every row of a list: with the same button in each, or by a click on the row itself, such as a mail."""

    button: str  # "": the row itself
    rows: list[str]
    here: str = ""  # the row that is open now
    found: dict[str, list[str]] = field(default_factory=dict)  # what was seen in each: things to choose from, or its facts
    choices: bool = True  # were there things to choose from in every one?
    going: bool = False  # does the program go on by itself?
    lost: int = 0  # screens that were neither the list nor what was opened
    leaving: str = ""  # the button that was clicked last on the page of a row
    back: str = ""  # the one that leads from there to the list

    @property
    def left(self) -> list[str]:
        return [r for r in self.rows if r not in self.found]


def begins(now: View, number: int, whole_list: bool) -> Round | None:
    """Clicking this button may begin a round: it is one of several with the same name, and it opens something. ``whole_list``: nothing more below."""
    e = now.numbered.get(number)
    rows = same_button(now, e.name) if e is not None else {}
    if e is None or number not in rows or not 1 < len(set(rows.values())) <= MOST_ROWS or len(set(rows.values())) != len(rows) or not _OPENS.search(e.name) or not whole_list:
        return None
    return Round(e.name, list(rows.values()), rows[number])


def begins_with_rows(now: View, number: int, asked: str) -> Round | None:
    """"Read all my mails", and the first one was clicked: the others follow by themselves. Not if the task names some of them, and only for things
    that open, not for buttons that do something."""
    e = now.numbered.get(number)
    each = [r for _, r in the_list(now)]
    if e is None or e.kind not in ("text", "ocr", "link", "listitem", "dataitem", "treeitem") or not now.whole or len(each) > 20 or named(asked, each):
        return None
    here = next(iter(alike_rows(now, number)), "")
    return Round("", each, here, choices=False, going=True) if here in each else None


def opens(name: str) -> bool:
    """Is this a button that only shows something, such as "View seats"?"""
    return bool(_OPENS.search(name))


def same_button(now: View, name: str) -> dict[int, str]:
    """The buttons with this name, each with what stands in its row."""
    return {n: now.rows[n] for n, e in now.numbered.items() if e.name == name and len(now.rows.get(n, "")) > 4}


def wants_each(goal: str) -> bool:
    return bool(_EACH.search(goal))


def follow(r: Round, now: View, news: str) -> dict[str, Any] | None:
    """The next step of the round, or None: it is over, or the AI has to find the way. What is on the screen is noted in ``r``."""
    rows = same_button(now, r.button) if r.button else dict(the_list(now))
    if set(rows.values()) & set(r.rows):  # the list is there
        if not r.button and r.here and r.here not in r.found:  # it was shown beside the list, or did not open: not once more
            r.found[r.here] = [news[:900] or "nothing opened"]
        r.back = r.leaving or r.back  # that click led back to the list; it will from the next row as well
        r.here, r.lost, r.leaving = "", 0, ""
        number = next((n for n, row in rows.items() if row in r.left), 0)
        if not number or not r.going:
            return None
        r.here = rows[number]
        return {"action": "click", "number": number, "text": "", "enter": False}
    if not r.here:
        r.lost += 1
        return None
    if r.here not in r.found:
        r.found[r.here] = (now.alike or [news[:300]]) if r.button else [news[:900]]
        r.choices = r.choices and bool(now.alike)
    if not r.going:
        return None
    back = [n for n, e in now.numbered.items() if e.kind in ("button", "link") and (e.name == r.back if r.back else WAY_BACK.fullmatch(e.name.strip()))]
    return {"action": "click", "number": back[0], "text": "", "enter": False} if len(back) == 1 and r.left else None


_READ_ALL = re.compile(
    r"\b(?:read|open|check|go (?:through|over)|look (?:at|through|into)|summari[sz]e|review|compare|tell me (?:about|what))\b[^.;\n]{0,40}\b(?:all|each|every|both)\b"
    r"|\babout (?:each|every|all)\b", re.IGNORECASE)  # fmt: skip


def reads_all(goal: str) -> bool:
    """"Read all my mails": each row of the list has to be opened, not only the first ones."""
    return bool(_READ_ALL.search(goal))


def alike_rows(now: View, number: int) -> list[str]:
    """What stands in the row of this control, and then in each other row that looks the same; [] if there is no such list."""
    me = now.numbered.get(number)
    if me is None or me.editable or not me.name or me.kind in ("checkbox", "radio", "combobox", "slider", "tab"):
        return []

    def row(e: screen.Element) -> str:
        return " | ".join(o.name for o in now.numbered.values() if o.name and not o.editable and abs(o.center[1] - e.center[1]) < max(e.rect.height, 8) / 2)[:120]

    same = [e for e in now.numbered.values() if e.kind == me.kind and e.name and not e.editable and abs(e.rect.left - me.rect.left) < 6 and abs(e.rect.height - me.rect.height) < 6]
    cells = row(me).count(" | ")
    rows = list(dict.fromkeys(r for e in same if (r := row(e)).count(" | ") == cells and r != row(me)))
    return [row(me), *rows] if len(rows) >= 1 else []


def the_list(now: View) -> list[tuple[int, str]]:
    """The longest list on the screen: the number of each row's first control, and what stands in that row. [] if there is none of three rows."""
    best: list[tuple[int, str]] = []
    for number, e in now.numbered.items():
        if any(number == n for n, _ in best):
            continue
        rows = alike_rows(now, number)
        if len(rows) < 3 or not all(" | " in r for r in rows) or len(rows) <= len(best):
            continue
        first = {r: n for n, o in reversed(now.numbered.items()) if o.name and (r := next((r for r in rows if r.split(" | ")[0] == o.name), ""))}
        best = sorted((n, r) for r, n in first.items())
    return best


def unopened(rows: list[str], opened: list[str]) -> list[str]:
    """The rows that were never opened. A row may change a little once it was read ("Unread, ..."), so most of its words count."""
    done = [set(names.plain(r).split()) for r in opened]
    return [r for r in rows if (words := set(names.plain(r).split())) and not any(len(words & d) >= 0.7 * min(len(words), len(d)) for d in done if d)]


_COMMON = frozenset("read open check tell what each every both with from about this that these those them they your have short line list mail mails email emails message messages page pages".split())


def named(asked: str, opened: list[str]) -> bool:
    """"Open the mails from the library and the service team and tell me what each says": the rows are named, so the others are not meant."""
    words = {w for w in names.plain(asked).split() if len(w) > 3} - _COMMON
    return any(words & set(names.plain(r).split()) for r in opened)


def over(r: Round) -> bool:
    return r.going and not r.left


# ----------------------------------------------------------------- the best in every row


def _bare(option: str) -> str:
    """Without its price: "Seat L5, window, middle, available"."""
    return re.sub(r"(?:\s*[,;·|])*\s*$", "", re.sub(r"[,;·|]\s*(?=[,;·|]|$)", "", _PRICE.sub("", option))).replace("  ", " ").strip(" ,;·|")


def _sort_of(options: list[str]) -> str:
    return "|".join(names.plain(_bare(o)) for o in options)


def _called(options: list[str]) -> list[str]:
    """A short name for each option, its own if there is one: "Seat L5". An AI that is asked for the number of a line takes
    the 5 of "L5" for it."""
    for short in ([_bare(o).split(",")[0].strip() for o in options], [_bare(o)[:60] for o in options]):
        if len({names.plain(s) for s in short}) == len(short) and all(short) and max(map(len, short), default=0) <= 60 and "none" not in map(str.lower, short):
            return short
    return [f"line {i}" for i in range(1, len(options) + 1)]


def question(r: Round) -> tuple[str, dict[str, Any], list[int]]:
    """One question about everything that was seen: (the words, the form of the answer, which list belongs to each row).
    Rows that offer the same things at another price share one list, so that nobody weighs the same seats four times."""
    sorts: dict[str, int] = {}
    lists: list[list[str]] = []
    of_row: list[int] = []
    for row in r.rows:
        options = r.found[row][1:]
        key = _sort_of(options)
        if key not in sorts:
            sorts[key] = len(lists)
            lists.append(options)
        of_row.append(sorts[key])
    text = ""
    for k, options in enumerate(lists, 1):
        text += f"LIST {k}, what is free" + ("" if len(lists) > 1 else " in every place") + ":\n" + "\n".join(f"{i}. {_bare(o) if len(lists) == 1 else o}" for i, o in enumerate(options, 1)) + "\n\n"
    text += "PLACES:\n" + "\n".join(f"{chr(64 + i)}. {row}" + (f" (has LIST {of_row[i - 1] + 1})" if len(lists) > 1 else "") for i, row in enumerate(r.rows, 1))  # letters: a small AI mixes up two rows of numbers
    fields: dict[str, Any] = {}
    for k, options in enumerate(lists, 1):
        for i in range(1, min(len(options), 40 // len(lists)) + 1):  # one part for each option, so that none is passed over
            fields[f"bad_{k}_{i}"] = {"type": "string", "maxLength": 48, "description": f"number {i} of LIST {k}: where it is, and what is bad about being there, as in 'front row: too close'"}
        fields[f"best_{k}"] = {"type": "string", "enum": _called(options), "description": f"the one in LIST {k} with the least that is bad"}
        fields[f"next_{k}"] = {"type": "string", "enum": [*_called(options), "none"], "description": "the second best, or none if no other one is good"}
    fields["place"] = {"type": "string", "enum": [chr(64 + i) for i in range(1, len(r.rows) + 1)], "description": "the letter of the PLACE you would take, all in all (rating, price, times, comfort)"}
    fields["why"] = {"type": "string", "maxLength": 140, "description": "why this PLACE, in a few words with its facts, without a seat"}
    return text, {"type": "object", "properties": fields, "required": list(fields)}, of_row


def answer_of(r: Round, answer: dict[str, Any], of_row: list[int]) -> str:
    """The list for the user, made of what was seen on the pages, not of what an AI remembers. "" if the numbers do not fit."""
    lines, taken = [], ""
    place = ord(str(answer.get("place") or "@")[0]) - 64
    for i, row in enumerate(r.rows, 1):
        options = r.found[row][1:]
        k = of_row[i - 1] + 1
        called = _called(options)
        best, second = (called.index(a) + 1 if (a := answer.get(f"{part}_{k}")) in called else 0 for part in ("best", "next"))
        if not best:
            return ""
        also = f"; also good: {options[second - 1]}" if 1 <= second <= len(options) and second != best else ""
        lines.append(f"{i}. {row}. Best: {options[best - 1]}{also}")
        if i == place:
            why = str(answer.get("why") or "").strip(" .")
            seen = f"{row} {' '.join(options)}"
            if re.search(r"\b(?:seat|number|option|list|place|row)s? \w{0,2}\d", why, re.IGNORECASE) or any(w not in seen for w in re.findall(r"\d+(?:[.,:]\d+)*", why)):
                why = ""  # a number that stood nowhere
            taken = f"I would take number {i}: {options[best - 1]}" + (f". {why[:1].upper()}{why[1:]}." if why else ".")
    return "\n".join([*lines, taken]).strip() if taken else ""
