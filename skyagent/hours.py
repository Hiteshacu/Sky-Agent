"""Free and taken hours on a page ("1:00 PM: Call with Birch", "2:00 PM: free"), read by the program.

An AI notes "1 PM is taken" and books 1 PM all the same. So the program reads the hours of the day that the user named, tells the AI
which one is right, and refuses a wrong one. It only does so if the user said what to do when an hour is taken, and if the page itself
calls some hours free: a list of appointments alone does not show what is free.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date

from . import dates

_HOUR = r"(?:[01]?\d|2[0-3])(?:[:.][0-5]\d)?\s*[ap]\.?m\b\.?|(?:[01]?\d|2[0-3])[:.][0-5]\d"
_ONE = re.compile(rf"\W*({_HOUR})(?:\s*(?:-|–|to)\s*(?:{_HOUR}))?\W*", re.IGNORECASE)
_SLOT = re.compile(rf"\s*({_HOUR})(?:\s*(?:-|–|to)\s*(?:{_HOUR}))?\s*[:,|–-]?\s+(\S.*)", re.IGNORECASE)
_FREE = re.compile(r"\W*(?:is |still )?(?:free|available|open|vacant)\W*", re.IGNORECASE)
_MATTERS = re.compile(
    r"\b(?:not|isn'?t|aren'?t|i'?m not|no longer) (?:be )?(?:free|available)\b|\b(?:is|am|are|it'?s|i'?m) (?:already )?(?:taken|busy|booked|full|occupied|sold out)\b"
    r"|\b(?:next|first|earliest|nearest) (?:free|available|open)\b|\bwhen(?:ever)? i(?:'?m| am) free\b|\b(?:a|any) (?:free|available) (?:hour|slot|time)\b", re.IGNORECASE)  # fmt: skip
_NEXT = re.compile(r"\b(?:next|first|earliest) (?:free|available|open)\b", re.IGNORECASE)


def minutes(text: str) -> int | None:
    """"1 pm" -> 780. None if the text is not just an hour."""
    if not (m := _ONE.fullmatch(text)):
        return None
    figures = re.findall(r"\d+", m[1])
    hour, more = int(figures[0]), int(figures[1]) if len(figures) > 1 else 0
    if half := re.search(r"[ap]", m[1], re.IGNORECASE):
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half[0].lower() == "p" else 0)
    return hour * 60 + more


def _day(text: str, today: date) -> date | None:
    found = [m[0] for m in dates.DAY.finditer(text)]
    try:  # "Monday 28 December": the date says more than the weekday
        return dates.parse_day(next((f for f in found if re.search(r"\d", f)), found[0]), today) if found else None
    except ValueError:
        return None


class Hours:
    """The hours of the one day the task is about, as they were when they were first seen."""

    def __init__(self, asked: str, today: date) -> None:
        self.matters, self.today = bool(_MATTERS.search(asked)), today
        self._day = _day(asked, today)
        self._weekday = bool(self._day) and not any(re.search(r"\d|today|tomorrow", m[0], re.IGNORECASE) for m in dates.DAY.finditer(asked))  # only "Monday"
        named = [n for m in re.finditer(_HOUR, asked, re.IGNORECASE) if (n := minutes(m[0])) is not None]
        self._from = named[0] if len(named) == 1 else None
        self._next = bool(_NEXT.search(asked))
        self._name = ""
        self.there: dict[int, tuple[str, str]] = {}  # minute -> as it is written, what is there ("" = free)

    def read(self, lines: Sequence[str]) -> None:
        if not self.matters:
            return
        by_day: dict[date | None, dict[int, tuple[str, str]]] = {}
        heading: date | None = None
        for line in lines:
            if m := _SLOT.fullmatch(line):
                if (at := minutes(m[1])) is not None:
                    by_day.setdefault(heading, {})[at] = (m[1].strip(), "" if _FREE.fullmatch(m[2]) else m[2].strip()[:40])
            elif len(line) < 40 and (day := _day(line, self.today)):
                heading = day
        if not any(not what for slots in by_day.values() for _, what in slots.values()):
            return  # nothing here is called free
        day = self._day if self._day and any(by_day) else next(iter(by_day)) if len(by_day) == 1 else None
        if self._weekday and self._day and day not in by_day and len(same := [d for d in by_day if d and d.weekday() == self._day.weekday()]) == 1:
            day = same[0]  # the page shows one Monday, and that is the one that is meant
        slots = by_day.get(day)
        self._name = day.strftime(" (%A %d %B)") if day and slots else self._name
        for at, slot in (slots or {}).items():
            self.there.setdefault(at, slot)  # what the task itself put there later does not make it taken

    @property
    def right(self) -> int | None:
        """"1 pm, and if I am not free the next free hour": which one that is. None if the task leaves a choice."""
        if self._from is None or self._from not in self.there:
            return None
        if not self.there[self._from][1]:
            return self._from
        return next((at for at in sorted(self.there) if at > self._from and not self.there[at][1]), None) if self._next else None

    def told(self) -> str:
        if not self.there:
            return ""
        free = [w for _, (w, what) in sorted(self.there.items()) if not what]
        taken = [f"{w} ({what})" for _, (w, what) in sorted(self.there.items()) if what]
        right = f" So the right hour is {self.there[self.right][0]}." if self.right is not None else ""
        return f"\n\nThe hours of that day{self._name} before this task, read by the program: free: {', '.join(free) or 'none'}; taken: {', '.join(taken) or 'none'}.{right}"

    def wrong(self, text: str) -> str:
        """Why this hour is not to be chosen, or ""."""
        at = minutes(text)
        if at is None or not self.there:
            return ""
        right = f"; the right hour is {self.there[self.right][0]}" if self.right is not None else ""
        if at in self.there and self.there[at][1]:
            return f"{self.there[at][0]} is taken (“{self.there[at][1]}”){right}"
        return f"the task means another hour than {text.strip()}{right}" if right and at != self.right else ""
