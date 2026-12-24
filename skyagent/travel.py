"""Search-only browser tasks. An attempted navigation is not evidence of a result."""
from __future__ import annotations

import re
from datetime import date
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode, urlsplit

from . import apps, dates, modes
from .fields import is_address
from .safety import Instead, Unverified

if TYPE_CHECKING:
    from typing import Any as _Base
    from .inputs import Control
    from .screen import Observation
else:
    _Base = object

_RED = r"red\s*bus"
_MOVIES = r"book\s*my\s*show"
_OPEN = r"(?:open|visit|launch|go to|bring up|start|click(?: on)?) (?:the )?"
_CITY = r"[a-z]+(?:[ -][a-z]+){0,4}"
# IDs and route spellings from public redBus route links. Other cities use the name only.
_IDS = {
    "bangalore": 122, "mysore": 129, "chennai": 123, "hyderabad": 124, "mangalore": 95222,
    "mumbai": 462, "pune": 130, "delhi": 733, "goa": 210, "coimbatore": 141, "madurai": 126,
    "tirupati": 71756, "ernakulam": 216, "udupi": 154, "thiruvananthapuram": 71425,
    "salem": 602, "hubli": 222, "belagavi": 95083, "vijayawada": 134, "visakhapatnam": 248,
}
_ALIASES = {"bengaluru": "bangalore", "mysuru": "mysore", "mangaluru": "mangalore",
            "trivandrum": "thiruvananthapuram", "belgaum": "belagavi", "tirupathi": "tirupati",
            "hubballi": "hubli", "vizag": "visakhapatnam"}
_SLUG = {"tirupati": "tirupathi"}
_NAMES = {"mangalore": "Mangaluru"}


def interpret(text: str) -> tuple[str, dict[str, object]] | None:
    low = " ".join(text.lower().split()).rstrip(" .!?")
    for pattern, service in ((_MOVIES, "BookMyShow"), (_RED, "redBus")):
        if re.fullmatch(rf"{_OPEN}{pattern}(?: website| site| app)?", low):
            return "visit_site", {"name": service}
    if m := re.fullmatch(rf"(?:{_OPEN}{_MOVIES}(?: and| then|,)? )?(?:show(?: me)?|find|search for|list|open) (?:the )?(?:movies|films)(?: playing)? in ({_CITY}?)(?: on {_MOVIES})?", low):
        if re.search(_MOVIES, low):
            return "visit_site", {"name": "BookMyShow", "city": m[1]}
    if re.match(rf"(?:{_OPEN}{_RED}\b|(?:find|look for|check|search(?: for)?|show(?: me)?|list|compare|are there|i need|i want) (?:me )?(?:a |the |available |any |all )?(?:{_RED}|bus(?:es)?|bus tickets)\b)", low):
        if re.search(r"\b(?:bus(?:es)?|tickets?|from|to|find|look for|search|check|compare)\b", re.sub(_RED, "", low)):
            return "bus_search", {"text": text}
    return None


def city(value: str) -> str:
    key = " ".join(value.strip(" .,!").lower().split())
    if not re.fullmatch(_CITY, key) or re.search(r"\b(?:and|then|on|for|to|from|book|search|click|pay|cancel|open|over|these|dates|stop)\b", key):
        raise ValueError("Please give a single city name.")
    return _ALIASES.get(key, key)


def route(text: str) -> tuple[str, str]:
    low = re.sub(rf"\b(?:on |in |using |through )?{_RED}\b", " ", text.lower())
    low = re.sub(r"\b(?:try to|look for|find|search for|check|compare|show me|search) (?:the |a |available )?(?:bus tickets|buses|bus)\b", " buses ", low)
    low = re.sub(r"[,.!?]", " ", low)
    low = " ".join(low.split())
    # Do not turn scheduling constraints or additional actions into city names.
    end = r"(?= (?:on|for|over|between|during|leaving|departing|at|and|then|this|next|these|today|tomorrow|day after|after|before|\d+)\b|$)"
    low = " ".join(dates.DAY.sub(" on ", low).split())
    m = re.search(rf"\bfrom ({_CITY}?) to ({_CITY}?){end}", low)
    if not m and " from " not in low:
        m = re.search(rf"\b(?:buses|tickets|bus) ({_CITY}?) to ({_CITY}?){end}", low)
    if m:
        return city(m[1]), city(m[2])
    start = re.search(rf"\bfrom ({_CITY}?){end}", low)
    finish = re.search(rf"\b(?:buses|tickets|bus) to ({_CITY}?){end}", low)
    return city(start[1]) if start else "", city(finish[1]) if finish else ""


def whole_trip(text: str) -> bool:
    """A bus from one city to another: both are named."""
    if not re.search(r"\bbus(?:es)?\b", text, re.I):
        return False
    try:
        return all(route(_only_trip(text)))
    except ValueError:
        return False


def _only_trip(text: str) -> str:
    """"Book a bus from Udupi to Bangalore on Friday and suggest the best seats": without what comes after the trip."""
    return re.sub(r"\b(?:book|reserve|get|need|want|take|catch)(?: me)? (?:a |the |an |one |some )?(?:(?:ac|sleeper|night|seater|non-ac|volvo) )*bus(?:es)?(?: tickets?| seats?)?\b", "find buses", text, flags=re.I)


def about_trip(o: Observation, text: str) -> bool:
    """Is a page in front already that searches or lists buses?"""
    shown = f"{o.window.title}\n{o.page_text}\n" + "\n".join(f"{e.name} {e.near}" for e in o.elements if not is_address(e, o))
    boxes = {w.lower() for e in o.elements if e.editable or e.kind in ("edit", "combobox") for w in re.findall(r"\b(?:from|to|leaving|going|source|destination)\b", f"{e.name} {e.near}", re.I)}
    return len(boxes) >= 2 and bool(re.search(r"\b(?:bus|coach)(?:es)?\b", shown, re.I)) or bool(_body(o, "redbus.in")) and all(_has_city(_body(o, "redbus.in"), c) for c in route(_only_trip(text)))


def bus_url(origin: str, destination: str, when: date) -> str:
    def slug(key: str) -> str:
        return _SLUG.get(key, key).replace(" ", "-")
    stamp = f"{when.day:02}-{dates.MONTHS[when.month-1][:3]}-{when.year}"
    params = {"onward": stamp, "doj": stamp, "srcCountry": "IND", "destCountry": "IND"}
    for side, key in (("from", origin), ("to", destination)):
        params[side+"CityName"] = _NAMES.get(key, key.title())
        if key in _IDS:
            params[side+"CityId"] = str(_IDS[key])
    return f"https://www.redbus.in/bus-tickets/{slug(origin)}-to-{slug(destination)}?" + urlencode(params)


def _body(o: Observation, domain: str) -> str:
    bar = next((e.value for e in o.elements if is_address(e, o) and e.value), "")
    url = urlsplit(bar if "://" in bar else "https://" + bar)
    if url.scheme != "https" or url.hostname not in {domain, "www."+domain, "in."+domain, "m."+domain}:
        return ""
    pages = [e.rect for e in o.elements if e.kind == "document"]
    values = [o.page_text] + [s for _,s in o.texts]
    for e in o.elements:
        if e.kind not in ("tab", "document") and not is_address(e, o) and not e.password and any(p.contains(*e.center) for p in pages):
            values.extend([e.name, e.value or ""])
    return " ".join(" ".join(values).split())


def _has_city(body: str, key: str) -> bool:
    return any(re.search(rf"\b{re.escape(name)}\b", body, re.I) for name in [key, *[k for k,v in _ALIASES.items() if v == key]])


def results(o: Observation, origin: str, destination: str, day: date) -> str:
    body = _body(o, "redbus.in")
    if not body or not all(_has_city(body, key) for key in (origin, destination)):
        return ""
    # Do not verify the reversed route just because both cities occur somewhere on the site.
    def first(key: str) -> int:
        return min(match.start() for name in [key, *[k for k,v in _ALIASES.items() if v == key]]
                   if (match := re.search(rf"\b{re.escape(name)}\b", body, re.I)))
    if first(origin) >= first(destination):
        return ""
    month = dates.MONTHS[day.month-1]
    m = f"(?:{month}|{month[:3]})"
    d = f"0?{day.day}"
    stamp = re.search(rf"\b(?:{d}[- ]{m}|{m}[- ]{d})(?:[ ,/-]+(\d{{4}}))?\b", body, re.I)
    if not stamp or (stamp[1] and int(stamp[1]) != day.year):
        return ""
    if re.search(r"\bno buses (?:were )?(?:available|found)\b", body, re.I):
        return "no buses shown"
    if count := re.search(r"\b(\d{1,4})\s+buses (?:available|found)\b", body, re.I):
        return f"{count[1]} buses shown"
    if re.search(r"\b(?:view|select) seats\b", body, re.I):
        return "bus listings visible"
    return ""


class Travel(_Base):
    def _do_visit_site(self, args: dict[str, Any], context: Any, control: Control) -> str:
        service = str(args["name"])
        url = apps.WEB_APPS[service.lower()]
        if args.get("city") and service == "BookMyShow":
            place = city(str(args["city"]))
            place = {"bangalore": "bengaluru", "mysore": "mysuru", "mangalore": "mangaluru"}.get(place, place)
            url += "explore/movies-" + place.replace(" ", "-")
        domain = "bookmyshow.com" if service == "BookMyShow" else "redbus.in"
        self._where = service
        self._opened = self._open_page(url, None, control).hwnd or 0
        def loaded(o: Observation) -> bool:
            body = _body(o, domain)
            return (bool(body) and (not self._opened or o.window.hwnd == self._opened)
                    and (not args.get("city") or _has_city(body, city(str(args["city"])))))
        if not self._until(loaded, control, 10)[1]:
            raise Unverified(f"I requested {service}, but could not verify the page in the browser.")
        return f"opened {service}" + (f" for {args['city']}" if args.get("city") else "")

    def _do_bus_search(self, args: dict[str, Any], context: Any, control: Control) -> str:
        from . import instant
        def ask(prompt: str) -> str:
            answer = self._question(prompt)
            if instant.directed(answer):
                raise Instead(answer)
            return answer
        text = _only_trip(str(args["text"]))
        origin, destination = route(text)
        today = date.today()
        in_front = not re.search(_RED, text, re.I) and self.mode == modes.DRIVE and about_trip(seen := self._observe(), text) and not _body(seen, "redbus.in")
        if in_front and (origin or destination):
            raise LookupError("a page for buses is in front already")  # it is used, instead of opening another one
        if not origin and not destination:  # "open redBus and search a bus": what was asked for is done, the rest is still to be said
            days = dates.travel_dates(text, today)
            if in_front:
                self._where, opened = seen.window.title.split(" - ")[0], "a page for buses is open"
            else:
                opened = self._do_visit_site({"name": "redBus"}, context, control)
            self._waiting = True
            return f"{opened}. From where to where{'' if days else ', and on which day'}? Just say it, and I go on there"
        days = dates.travel_dates(text, today)
        if not origin:
            answer = ask("Which city are you leaving from?")
            start, finish = route(answer)  # "from Barkur to Bangalore tomorrow" answers more than was asked
            origin, destination, days = start or city(answer), destination or finish, days or dates.travel_dates(answer, today)
        if not destination:
            answer = ask("Which city are you travelling to?")
            destination, days = route(answer)[1] or city(answer), days or dates.travel_dates(answer, today)
        if origin == destination:
            raise ValueError("Choose two different cities.")
        if not days:
            days = dates.travel_dates(ask("Which travel dates? For example, tomorrow or 25 December and 26 December."), today)
        if not days:
            raise ValueError("I couldn't identify the travel date. Try YYYY-MM-DD.")
        self._settled_details = f"from {origin.title()} to {destination.title()} on {days[0].day} {dates.MONTHS[days[0].month - 1]}" if len(days) == 1 else ""
        summary = []
        missing = []
        for day in days:
            control.checkpoint()
            if control.has_messages:
                raise Unverified("The request changed. I stopped opening route searches.")
            self.host.status(f"Checking {origin.title()} to {destination.title()} · {day:%d %b}")
            self._where = "redBus"
            self._opened = self._open_page(bus_url(origin, destination, day), None, control).hwnd or 0
            def ready(o: Observation, target: date = day) -> str:
                if self._opened and self._opened != o.window.hwnd:
                    return ""
                return results(o, origin, destination, target)
            seen, state = self._until(ready, control, 9, "Waiting for dated redBus results…")
            if not state:
                missing.append(day.isoformat())
                if not _body(seen, "redbus.in"):
                    break
            else:
                summary.append(f"{day:%d %b} — {state}")
        reply = f"{origin.title()} to {destination.title()}. " + ". ".join(summary)
        if missing:
            raise Unverified(reply + " I couldn't verify redBus listings for " + ", ".join(missing) + ". Check the route and dates in the browser.")
        return reply + ". No seats were booked"
