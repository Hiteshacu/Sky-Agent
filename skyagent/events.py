"""One-off Google Calendar events in the selected browser, using the PC's local time."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode, urlsplit

from . import inputs, instant, safety
from .dates import DAY as _DAY, parse_day as _day
from .fields import boxes, is_address
from .screen import Element, Observation

if TYPE_CHECKING:
    from typing import Any as _Base
    from .inputs import Control
else:
    _Base = object

_NUM = "zero one two three four five six seven eight nine ten eleven twelve".split()
_TIME = re.compile(r"\b(?P<h>\d{1,2}|" + "|".join(_NUM) + r")(?::(?P<m>\d\d))?(?:\s*(?P<ampm>[ap])\.?\s*m\.?)?(?![\w:-])", re.I)
_DURATION = re.compile(r"\bfor (an?|one|two|three|\d+) (hours?|hrs?|minutes?|mins?)\b", re.I)
_PREFIX = re.compile(r"^(?:schedule|create|add|set up|setup|book|plan|make) (?:a |an |the |my )?(?:(?:google )?calendar )?(?:(?:calendar|event|meeting|appointment|reminder)\b\s*)?(?:(?:called|titled|named|for|about|with)\s+)?", re.I)





@dataclass(frozen=True)
class Event:
    title: str
    start: datetime
    minutes: int

    def url(self) -> str:
        def utc(t: datetime) -> str:
            return t.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return "https://calendar.google.com/calendar/r/eventedit?" + urlencode({
            "action": "TEMPLATE", "text": self.title,
            "dates": utc(self.start) + "/" + utc(self.start + timedelta(minutes=self.minutes)),
        })


def parse(text: str, today: date) -> tuple[str, date | None, tuple[int, int] | None, int]:
    if re.search(r"\b(?:weekly|daily|every|monthly|recurring|invite|guests?|attendees?|repeat|utc|gmt|[epcim][sd]t|all day)\b|@", text, re.I):
        raise ValueError("I support a single local event without guests. Add guests or recurrence in Calendar.")
    rest = _PREFIX.sub("", text.strip(" .,!?"))
    rest = re.sub(r"\b(?:on|in|to) (?:the |my )?(?:google )?calendar\b", " ", rest, flags=re.I)
    duration = _DURATION.search(rest)
    minutes = 60
    if duration:
        count = duration[1].lower()
        minutes = (int(count) if count.isdigit() else _NUM.index(count) if count in _NUM else 1) * (60 if duration[2].lower().startswith("h") else 1)
        if not 1 <= minutes <= 1440:
            raise ValueError("Specify a duration from one minute to 24 hours.")
        rest = _DURATION.sub(" ", rest, count=1)
    dates = _DAY.findall(rest)
    if len(dates) > 1 or re.search(r"\b(?:until|from|to)\s+\d", rest, re.I):
        raise ValueError("Give one date, one start time and a duration, for example tomorrow at 3 PM for 30 minutes.")
    day = _day(dates[0], today) if dates else None
    rest = _DAY.sub(" ", rest)
    rest = re.sub(r"\bnoon\b", "12 pm", rest, flags=re.I)
    rest = re.sub(r"\bmidnight\b", "12 am", rest, flags=re.I)
    clock = None
    for match in _TIME.finditer(rest):
        if not (match["ampm"] or match["m"] or re.search(r"\bat\s*$", rest[:match.start()], re.I)):
            continue
        if clock is not None:
            raise ValueError("I heard two times. Give one start time and a duration.")
        h = match["h"].lower()
        hour, minute = int(h) if h.isdigit() else _NUM.index(h), int(match["m"] or 0)
        if hour > 23 or minute > 59 or (match["ampm"] and not 1 <= hour <= 12):
            raise ValueError("That time is invalid. Try 3 PM or 15:00.")
        if match["ampm"]:
            hour = hour % 12 + 12 * (match["ampm"].lower() == "p")
        elif 1 <= hour <= 12 and not match["m"]:
            rest = rest[:match.start()] + " " + rest[match.end():]
            break  # ask for AM/PM
        clock = hour, minute
        position = match.span()
    if clock:
        rest = rest[:position[0]] + " " + rest[position[1]:]
    rest = re.sub(r"^(?:[\s,]*(?:on|at|for|called|titled|named)\b)+|(?:\b(?:on|at|for)[\s,]*)+$", " ", rest, flags=re.I)
    return " ".join(rest.strip(' .,!"“”').split()), day, clock, minutes


def _calendar(o: Observation) -> bool:
    for e in o.elements:
        if is_address(e, o) and e.value:
            url = urlsplit(e.value if "://" in e.value else "https://" + e.value)
            return url.scheme == "https" and url.hostname == "calendar.google.com"
    return False


def editor(o: Observation, title: str) -> Element | None:
    if not _calendar(o) or not any(e.value == title and "title" in e.name.lower() for e in boxes(o)):
        return None
    buttons = [e for e in o.elements if e.kind == "button" and e.name.casefold() == "save"]
    return buttons[0] if len(buttons) == 1 else None


class Events(_Base):
    def _do_calendar_event(self, args: dict[str, Any], context: Any, control: Control) -> str:
        def ask(prompt: str) -> str:
            answer = self._question(prompt, words=True)
            if instant.directed(answer):
                raise safety.Instead(answer)
            return answer

        now = datetime.now()
        title, day, clock, minutes = parse(str(args["text"]), now.date())
        if not title:
            title = ask("What is the event title?")
        if not day:
            day = parse(ask("Which day? Say tomorrow, a weekday or YYYY-MM-DD."), now.date())[1]
        if not clock:
            clock = parse(ask("What time? Say 3 PM or 15:00, in local time."), now.date())[2]
        if not day or not clock:
            raise ValueError("I need a clear date and time. I did not open Calendar.")
        event = Event(title, datetime(day.year, day.month, day.day, *clock), minutes)
        if event.start <= now or event.start.astimezone().replace(tzinfo=None) != event.start:
            raise ValueError("That start time is past or invalid. Give a future local time.")
        summary = f"“{title}” on {event.start:%a %d %b %Y at %H:%M} local time for {minutes} min"
        self.host.status(f"Opening Calendar for {summary}")
        control.checkpoint()
        self._opened = self._open_page(event.url(), None, control).hwnd or 0
        def form(o: Observation) -> Element | None:
            return editor(o, title) if not self._opened or o.window.hwnd == self._opened else None
        before, button = self._until(form, control, 15, "Waiting for the Calendar event editor…")
        if not button:
            raise safety.Unverified("I could not verify the Google Calendar draft. Check the title, account and sign-in. I did not click Save.")
        self._expected = before.window.hwnd
        def fields(o: Observation) -> list[Any]:
            return [(e.name, e.value) for e in boxes(o)]
        self._confirm(safety.Risk(safety.Level.ALLOW, f"Save {summary}? Check the account and displayed times in Calendar first."))
        control.checkpoint()
        after = self._observe()
        if (after.window.hwnd != self._expected or not (save := form(after)) or fields(before) != fields(after)
                or after.menu or control.has_messages):
            raise safety.Unverified("Calendar changed during confirmation. I left the draft open.")
        inputs.click(*save.center, control)
        def saved(o: Observation) -> bool:
            return (o.window.hwnd == self._expected and _calendar(o) and not form(o)
                    and bool(re.search(r"\bevent (?:has been |was )?(?:saved|created)\b", o.page_text, re.I)))
        if not self._until(saved, control, 5)[1]:
            raise safety.Unverified("I clicked Save once but could not verify the event. Check Calendar before retrying.")
        return f"Calendar confirmed saving {summary}"
