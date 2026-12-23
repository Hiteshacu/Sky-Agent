"""Single local dates shared by the calendar and travel workflows."""
from __future__ import annotations

import re
from datetime import date, timedelta

_WEEK = "monday tuesday wednesday thursday friday saturday sunday".split()
MONTHS = "January February March April May June July August September October November December".split()
_MONTH = "(?:" + "|".join(m + "|" + m[:3] for m in MONTHS) + "|Sept)"
_D = r"\d{1,2}(?:st|nd|rd|th)?"
DAY = re.compile(r"\b(?:today|day after tomorrow|tomorrow|\d{4}-\d\d-\d\d|(?:next )?(?:" + "|".join(_WEEK)
                 + rf")|(?:{_D} (?:of )?{_MONTH}|{_MONTH} {_D})(?:,? \d{{4}})?)\b", re.I)


def parse_day(text: str, today: date) -> date:
    word = text.lower()
    if word in ("today", "tomorrow", "day after tomorrow"):
        return today + timedelta(days={"today": 0, "tomorrow": 1, "day after tomorrow": 2}[word])
    if re.fullmatch(r"\d{4}-\d\d-\d\d", word):
        return date.fromisoformat(word)
    if word.split()[-1] in _WEEK:
        delta = (_WEEK.index(word.split()[-1]) - today.weekday()) % 7
        return today + timedelta(days=delta or 7)
    if not DAY.fullmatch(word):
        raise ValueError("Give a date like 25 December, tomorrow or YYYY-MM-DD.")
    parts = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b|,|\bof\b", "", word).split()
    if parts[0].isdigit():
        parts[0], parts[1] = parts[1], parts[0]
    month = next(i for i, m in enumerate(MONTHS, 1) if m.lower()[:3] == parts[0][:3])
    year = int(parts[2]) if len(parts) == 3 else today.year
    if len(parts) == 2 and (month, int(parts[1])) < (today.month, today.day):
        year += 1
    return date(year, month, int(parts[1]))


def travel_dates(text: str, today: date) -> list[date]:
    """Either a list of explicit dates or a bounded inclusive date range."""
    matches = list(DAY.finditer(text))
    days = [parse_day(m[0], today) for m in matches]
    if len(matches) == 2 and (re.fullmatch(r"\s*(?:through|to|until|[-–])\s*", text[matches[0].end():matches[1].start()], re.I)
                              or re.search(r"\bbetween\s*$", text[:matches[0].start()], re.I)):
        width = (days[1] - days[0]).days
        if not 0 <= width <= 6:
            raise ValueError("Choose a range of one to seven days in chronological order.")
        days = [days[0] + timedelta(days=i) for i in range(width+1)]
    if len(days) > 7 or any(day < today for day in days):
        raise ValueError("Choose up to seven dates, starting today or later.")
    return list(dict.fromkeys(days))
