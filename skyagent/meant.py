"""What does a sentence said in passing mean on the page that is open? "It is too slow", "bigger please", "I'll take the medium one".

The rules (onpage.py, onsite.py) know orders. People also say what they want in a hundred other ways. Then the chosen AI is asked one
small question: which of the orders is that, here? It answers with orders and not with clicks: they are read by the same rules, must fit
the page, and what needs an Allow needs it here too. If the sentence is about something else, everything goes on as without this step."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from typing import Any

from . import groq, instant, jobs, media, modes, onpage, onsite, product, providers, taskbrain
from .inputs import Control
from .onpage import browser
from .screen import Observation

LONGEST = 6.0  # seconds: a longer wait is worse than asking the user
_ALLOWED = {"click_nth", "open_result", "scroll", "mute"}  # orders of the rest of the program that are of use on a page
_KEYS = {"volumeup", "volumedown", "alt+left", "alt+right", "ctrl+plus", "ctrl+-", "ctrl+minus", "ctrl+0", "f5"}
_TO_SKY = re.compile(r"\b(?:how are you|who are you|are you (?:there|sure|ok\w*|listening)|your (?:name|voice|settings)|what can you do|(?:hello|hey|hi) sky|good (?:morning|night|evening))\b|^\W*thank(?:s| you)\b", re.IGNORECASE)
_BEGINS_ELSEWHERE = re.compile(r"\W*(?:type|write|dictate|remember|remind|when i say|forget|learn|send (?!me\b|us\b)|email|mail|message|call|launch|create|make (?:me )?an?|draw|design|summari[sz]e|translate|explain|set an? (?:timer|alarm|reminder))\b", re.IGNORECASE)

_A_QUESTION = re.compile(r"\?|\b(?:who|whom|whose|what|which|when|where|why|how|is|are|was|were|does|do|did|has|have|can|could|will|would|any|tell me|read)\b", re.IGNORECASE)

_COUNTED = re.compile(r"\bthe (?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|\d+(?:st|nd|rd|th))\b", re.IGNORECASE)
_COUNTS = re.compile(r"\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|top|bottom|next|one after|\d+(?:st|nd|rd|th)?|two|three|four|five|six|seven|eight|nine|ten)\b", re.IGNORECASE)

FORM: dict[str, Any] = {
    "type": "object",
    "properties": {"about_this_page": {"type": "boolean"}, "orders": {"type": "array", "items": {"type": "string"}}, "that_is_all": {"type": "boolean"}},
    "required": ["about_this_page", "orders", "that_is_all"],
}
PROMPT = """A person controls a web browser by voice. A page is open. Say which orders their sentence means there. Speech recognition may have got a word wrong.

THE ORDERS. Use these words exactly and replace only what stands in < >:
search for <words>
open <name of a video, product, article or result, as on the page>
open the <first|second|third|last> <video|result|product|article>
open the <cheapest|most expensive|best rated|newest|oldest|longest|shortest|most viewed> one
which one is the <cheapest|best rated|newest|longest|shortest|most viewed>
press <name of a button, link or option, as in CONTROLS>
next page / previous page / page <number> / load more (for "are there more", "older ones") / go back / go back to the results / go to the home page / scroll down / scroll up / refresh the page
sort by <price low to high|newest|rating|...> / show only <filter>
close the pop-up / accept the cookies / reject the cookies
add it to the cart / add the <first|second|...> one to the cart / remove <name> from the cart / set the quantity to <number> / choose size <size> / choose colour <colour>
like this / dislike this / follow this / save this / share this / like the <first|second|...> post / like <name>'s post / follow <name>
show the <comments|reviews|description> / read the <comments|reviews|description> / copy the link of this page
answer
Only where a video is open: skip the ad / pause / resume / next video / previous video / go forward <n> seconds / go back <n> seconds / go to <m:ss> / start again from the beginning / faster / slower / set the speed to <1.5> / turn on captions / turn off captions / full screen / exit full screen / theater mode / set the quality to <720p>
volume up / volume down / mute

RULES
- "answer" is for a question whose answer is written on this page. Nothing else then. If the answer is behind one of the CONTROLS (their messages, orders, account, contact, help), press that one. Their own things (profile, orders, messages, lists) are there too.
- A reason is not the wish: "wait, somebody is at the door" on a video means: pause.
- about_this_page is false if the sentence is for another program or site, is a message or a text to be written, a talk, or a question about the world. Then no orders.
- If they name a thing that is not to be seen, keep their own word for it ("like the lake post": like lake's post). Never take the first one instead.
- Only what was said. One order is mostly enough; more only if the sentence asks for more. Never buy, pay, send, post or delete unless the sentence says so.
- A complaint is an order too. On a video "I missed that" means: go back 15 seconds. "I can't hear it" means: volume up.
- "Bigger" on a video means: full screen. "Small again" means: exit full screen. "Jump over the first <n> minutes" means: go to <n>:00. "The last <n> minutes" begin so long before the end: of 9:30 the last two begin at 7:30.
- In a shop "I'll take the medium one" on the page of a product means: choose size medium. "I want two" means: set the quantity to 2.
- "Too slow" is answered by faster, "too fast" by slower.
- that_is_all is true if these orders do everything the sentence asks for. It is false if it is a longer task: filling in a form, booking, comparing pages, several things one after the other that you cannot name now.
- If no order fits and the sentence is about this page, give no orders."""


class Meant(onsite.OnSite):
    """Mixed into the agent."""

    _means: tuple[str, tuple[str, ...]] = ("", ())  # the sentence, and the orders it stands for
    _here_but_how = ""  # a sentence that is about the page, and no order was found for it
    _asked_about = ""  # a sentence that the AI has looked at, and it is not about the page

    # ------------------------------------------------- the orders instead of it

    def _read_order(self, text: str) -> onpage.Order | None:
        if text.startswith("answer:"):
            return onpage.Order("ask", {"q": text[7:].strip()}, player=False)
        if text.startswith("press:"):
            return onpage.Order("press", {"names": [text[6:].strip()]}, player=False)
        if m := re.fullmatch(r"(like|dislike|follow|save): (.+)", text):
            return onpage.Order("mark", {"what": m[1], "on": True, "name": m[2]}, player=False)
        return super()._read_order(text)

    def is_for_page(self, task: str) -> bool:
        return bool(task and task == self._means[0]) or super().is_for_page(task)

    def _parts(self, task: str) -> list[str]:
        return list(self._means[1]) if task and task == self._means[0] else super()._parts(task)

    # --------------------------------------------------------------- when to ask

    def _said_in_passing(self, text: str, certain: bool = False) -> bool:
        """A page is open, and this sentence is none of the known orders. ``certain``: another way was tried, and it failed."""
        words = len(text.split())
        if not 1 < words <= 16 or text in (self._asked_about, self._means[0], self._not_for_page) or self.mode != modes.DRIVE or product.ONLINE_AI:
            return False
        if _TO_SKY.search(text) or _BEGINS_ELSEWHERE.match(text) or taskbrain.talker(self.settings) is None:
            return False
        if not certain and (instant.parse(text) is not None and not re.match(r"\W*(?:put on|turn|find)\b", text, re.IGNORECASE) or words > 12 and jobs.is_job(text)):
            return False
        try:
            o = self._observe()
        except (OSError, LookupError, ValueError, RuntimeError):
            return False
        return browser(o) and bool(media._address(o)) and not (o.focused is not None and o.focused.editable and len(o.focused.value or "") > 60)

    def _what_is_open(self, o: Observation) -> str:
        """The page in a few lines: enough to know what a sentence is about, and little enough for an answer in half a second."""
        title = re.sub(r" [-–—] (?:Personal|Profile \d+)? ?[-–—]? ?(?:Google Chrome|Microsoft\W+Edge|Mozilla Firefox|Brave)\W*$", "", o.window.title)
        lines = [f"PAGE: {title[:120]}   {re.sub(r'[?#].*', '', media._address(o))[:80]}"]
        if onpage.player(o):
            now = onpage.times(o)
            lines.append("A VIDEO IS OPEN" + (f", at {onpage.told(now[0])} of {onpage.told(now[1])}" if now else "") + (", an advertisement runs" if onpage.ad(o) else ""))
        listed = onsite.entries(o)
        if listed:
            lines.append("LIST: " + " | ".join(media.title(e)[:70] for e in listed[:14]))
        shown = {e.name for e in listed}
        named = list(dict.fromkeys(e.name[:40] for e in o.elements if e.name and e.name not in shown and e.kind in onpage._PRESSABLE and len(e.name) < 60 and onpage._inside(e, o)))
        known = {*named, *(media.title(e) for e in listed), *shown}
        words, room = [], 900
        for _, t in sorted(((r.top // 12, r.left), t.strip()) for r, t in o.texts if r.top < o.window_rect.bottom and r.bottom > o.window_rect.top):
            if len(t) > 2 and t not in known and t not in words and room > 0:
                words.append(t[:110])
                room -= len(words[-1]) + 3
        if words:
            lines.append("WORDS IN VIEW: " + " / ".join(words))
        lines.append("CONTROLS: " + " | ".join(named[:70]))
        if self._answers:
            lines.append(f"LAST DONE: {self._answers[-1][:120]}")
        return "\n".join(lines)

    def _orders_for(self, text: str, control: Control) -> tuple[str, ...]:
        """The orders it stands for on this page; none if it is about something else, or if the AI does not answer in time."""
        self._asked_about = text
        mind = taskbrain.talker(self.settings)
        if mind is None:
            return ()
        if service := providers.PROVIDERS.get(mind.service):
            mind.prefers = service.listens
        self.host.status("Working out what you mean here…")
        o = self._observe()
        ends = time.monotonic() + LONGEST
        try:
            answer: Mapping[str, Any] = mind.decide([{"role": "system", "content": PROMPT}, {"role": "user", "content": f"<page>\n{self._what_is_open(o)}\n</page>\n\nSENTENCE: {text}"}],
                                                    FORM, lambda: control.stopped or time.monotonic() > ends, 120)
        except (groq.GroqError, OSError, RuntimeError):
            control.checkpoint()
            return ()
        given = answer.get("orders") or []
        self._here_but_how = text if answer.get("about_this_page") else ""
        if not answer.get("about_this_page") or not answer.get("that_is_all") or not isinstance(given, list):
            return ()
        fits: list[str] = []
        for order in given[:4]:
            line = " ".join(str(order).split()).strip(" .")
            if line.lower() == "answer":
                if not _A_QUESTION.search(text):
                    continue
                line = f"answer: {text}"
            if _COUNTED.search(line) and not _COUNTS.search(text):
                continue  # "the goat one" is not "the second post": a guess would be seen by others
            if m := re.fullmatch(r"press (?:the )?(.+?)(?: button| link)?", line, re.IGNORECASE):
                line = f"press: {m[1]}"
            elif (m := re.fullmatch(r"(like|dislike|follow|save) (?:the )?(.+?)(?: one)?(?:['’]s)?(?: (?:post|video|one|page|channel|photo|item))?", line, re.IGNORECASE)) and not _COUNTED.search(line) and m[2].lower() not in ("this", "it", "that"):
                line = f"{m[1].lower()}: {m[2]}"
            if fits or self._may_be_done(line):  # the later ones are for the page as it will be then
                fits.append(line)
        return tuple(fits)

    def _may_be_done(self, order: str) -> bool:
        commands = instant.parse(order)
        if commands and all(c.action in _ALLOWED or c.action == "press" and c.args.get("keys") in _KEYS for c in commands):
            return True
        return 1 < len(order) < 160 and self._page_way(order) is not None

    def _instead_of_reading(self, q: str, c: Control) -> str:
        """"Which of them got the most love?" is not written on the page, but it can be compared."""
        if self._asked_about == q or taskbrain.talker(self.settings) is None:
            return ""
        order = next((x for x in self._orders_for(q, c) if not x.startswith("answer:")), "")
        way = self._page_way(order) if re.match(r"which one\b", order) else None  # a question is answered, and nothing is clicked for it
        return way(c) if way else ""

    def meaning_here(self, text: str, control: Control, certain: bool = False) -> bool:
        """From now on this sentence stands for these orders. False: it is not about the page."""
        if not self._said_in_passing(text, certain) or not (orders := self._orders_for(text, control)):
            return False
        self._means = text, orders
        return True
