"""Boxes that can be written in, what stands in them, and answers that choose from a list."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import names, screen

_ADDRESS = re.compile(r"address|location", re.IGNORECASE)
_NUMBERS = {w: i for i, w in enumerate(["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"])}
_NUMBERS |= {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "to": 2, "too": 2, "for": 4, "won": 1, "tree": 3, "ate": 8, "last": -1}


@dataclass(slots=True)
class Typed:
    """What was typed last, and where."""

    text: str = ""
    at: float = 0.0
    window: int = 0
    box: screen.Element | None = None


@dataclass(slots=True)
class Sent:
    text: str
    to: str
    window: int
    at: float


@dataclass(slots=True)
class Added:
    """A person I put into a draft's To, Cc or Bcc line."""

    window: int
    shown: str  # what the line shows for this person
    address: str
    at: float = field(default_factory=time.monotonic)


def in_browser(observation: screen.Observation) -> bool:
    return observation.window.process in screen.BROWSER_PROCESSES


def is_address(e: screen.Element, observation: screen.Observation) -> bool:
    """The browser's own address bar, not a box on the page called "Delivery address"."""
    if not (in_browser(observation) and _ADDRESS.search(e.name)):
        return False
    pages = [d.rect for d in observation.elements if d.kind == "document"]
    return not any(p.contains(*e.center) for p in pages)


def page_identity(o: screen.Observation) -> tuple[int, int, str]:
    address = next((e.value for e in o.elements if is_address(e, o) and e.value), "")
    tab = next((e.name for e in o.elements if e.kind == "tab" and e.selected), "")
    return o.window.hwnd, o.window.pid, address or tab or o.window.title


def boxes(observation: screen.Observation) -> list[screen.Element]:
    """Everything here that can be written in, without the address bar."""
    return [e for e in observation.elements if (e.editable or e.kind == "edit") and not is_address(e, observation)]


def same_box(a: screen.Element, b: screen.Element) -> bool:
    if a.kind != b.kind or a.automation_id != b.automation_id:
        return False
    if a.name and b.name and a.name != b.name:
        return False
    if a.automation_id and a.name == b.name and not re.fullmatch(r"\W*\d*", a.automation_id):
        return True
    # Two drafts side by side have boxes of the same name: only the one at this place is meant.
    return abs(a.center[0] - b.center[0]) < 60 and abs(a.center[1] - b.center[1]) < 160


def words_in(e: screen.Element | None, observation: screen.Observation) -> str | None:
    """What stands in a box now; "" if it is empty, None if the program does not tell."""
    if e is None or e.password:
        return None
    text = observation.focused_text if e.focused and observation.focused_text is not None else e.value
    if text is not None and len(text) >= (screen.FOCUS_LIMIT if e.focused and observation.focused_text is not None else screen.VALUE_LIMIT):
        text = screen.whole_text(observation.window.hwnd, e) or text
    if text is None:
        # A box whose value is empty has no value here. One that holds something says so, except pictures of boxes.
        return "" if e.editable and e.kind in ("edit", "combobox") else None
    bare = text.strip()
    return "" if names.plain(bare) == names.plain(e.name) or bare in ("\n", "\ufeff") else text


def same_words(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


# ----------------------------------------------------------- answers to a choice

_NUMBER_WORDS = re.compile(r"(?:the|number|num|no|option|choice|answer|one|click|choose|select|pick|press|take|on|please|that|it|is|i|mean|meant|want|say|yes|ok|okay|uh|um|and)$")


def chosen(answer: str, count: int) -> int:
    """The number in an answer that is nothing but a choice: "2", "number two", "the second one", "the last".
    0 if it is something else. "Kiran 2006" and "Room 2" are names, not choices."""
    words = re.findall(r"\w+", re.sub(r"(\d+)(?:st|nd|rd|th)\b", r"\1", answer.lower()))
    found = [w for w in words if w.isdigit() or w in _NUMBERS and not (w == "one" and len(words) > 1 and any(o.isdigit() or o in _NUMBERS and o != "one" for o in words))]
    if len(found) != 1 or any(not _NUMBER_WORDS.match(w) for w in words if w != found[0]):
        return 0
    n = int(found[0]) if found[0].isdigit() else _NUMBERS[found[0]]
    n = count if n == -1 else n
    return n if 1 <= n <= count else 0
