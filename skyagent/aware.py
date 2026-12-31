"""The agent's awareness of the screen: what is there, which of it the user means, and acting on it.

This is what lets one set of general actions work in every program. Names are never taken as written:
they are looked for on the screen by how they sound (sense.py), and if several things fit, the user is asked.
"""

from __future__ import annotations

import contextlib
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from . import (
    apps,
    background,
    browsers,
    drawing,
    ears,
    eyes,
    forms,
    guess,
    inputs,
    instant,
    jobs,
    media,
    modes,
    names,
    ocr,
    offline,
    product,
    safety,
    screen,
    sense,
    sight,
    skills,
    taskbrain,
    tasker,
    winapi,
)
from .fields import chosen, is_address, same_box, words_in
from .groq import GroqError
from .instant import Command
from .meant import FEW_WORDS
from .safety import Declined, Instead
from .sense import MAYBE, SURE, Reading, Thing, World
from .sight import Spotted
from .writing import TYPED_AGAIN, Writing

if TYPE_CHECKING:
    from .inputs import Control

GUESSING = 8.0  # seconds the task AI may think about what was said; a question to the user is quicker than more
SAME_LOOK = 0.8  # seconds in which one reading of the window serves for understanding a sentence
FRESH = 2.5  # seconds a look at the screen stays good for
NUMBERS_LAST = 60.0  # seconds the numbers on the screen stay good for
_SEEN = "text"  # an element that was only read off the screen
_ANSWER_NO = re.compile(r"\W*(?:no|none|neither|nothing|cancel|stop|never ?mind|nahi)\b", re.IGNORECASE)
_ANSWER_YES = re.compile(r"\W*(?:yes|yeah|yep|ya|right|correct|sure|ok|okay|haan|the first(?: one)?|one|1|do it|go ahead)\W*", re.IGNORECASE)
_ITEMS = {  # what people call the things in a list, and the kinds of controls these are
    "link": ("link",), "result": ("link",), "article": ("link",), "story": ("link",), "news": ("link",), "video": ("link",), "song": ("link", "listitem", "dataitem"), "button": ("button", "splitbutton"),
    "product": ("link",), "post": ("link", "listitem"), "option": ("listitem", "radio", "menuitem", "checkbox"), "suggestion": ("listitem", "menuitem"),
}  # fmt: skip
_NO_WORDS = re.compile(r"\W*(?:it|this|that|these|those|something|some text|the text|the words)?(?: (?:there|here|down))?\W*", re.IGNORECASE)
_CHATS = ("contact", "chat", "conversation", "person", "name")  # counted in the list of chats
_LISTED = ("listitem", "dataitem", "treeitem", "link", "button", "group", "custom")


def targets(elements: list[screen.Element]) -> list[tuple[screen.Element, str]]:
    """Each thing once, with the name people would use. A row of a list, the text and the link in it, and the same
    row with "Draft: ..." or the time behind it are one thing."""
    result: list[tuple[screen.Element, str]] = []
    known: dict[str, list[screen.Element]] = {}
    size = {_SEEN: 2}
    for e in sorted(elements, key=lambda e: 0 if e.kind in _LISTED[:3] else size.get(e.kind, 1)):
        title = skills.row_title(e.name) or e.name or e.near
        same = known.setdefault(names.plain(title), [])
        if not any(_overlap(o.rect, e.rect) for o in same):
            result.append((e, title))
        same.append(e)
    return result


@dataclass(frozen=True, slots=True)
class Spot:
    """A window, and in a browser the tab, that somebody worked in."""

    window: int
    title: str
    browser: bool


def _also(e: screen.Element, title: str) -> tuple[str, ...]:
    """The other names of a thing: all of its row, and the words beside a box."""
    return tuple(n for n in (e.name, e.near) if n and n != title)


def spotted(observation: screen.Observation, words: list[screen.Element]) -> list[tuple[Spotted, screen.Element]]:
    """Everything on the screen with its place, for "the button next to Cancel"."""
    return [(Spotted(e.name, "text" if e.kind == _SEEN else e.kind, e.rect, e.near, e.editable), e) for e in (*observation.elements, *words) if not (e.editable and is_address(e, observation))]


def _short_field(name: str) -> tuple[str, ...]:
    """What people call the lines of an email: "To recipients" is To, "Message Body" the body."""
    lines = [what for what, pattern in skills._LINES if pattern.search(name)]
    return tuple(lines) or (("Subject",) if re.match(r"(?:add a )?subject\b", name, re.IGNORECASE) else ("Body", "message") if skills._BODY.search(name) else ())


def clickable_words(observation: screen.Observation) -> list[screen.Element]:
    """Plain text on the screen, as something that can be clicked too: rows of lists are often only that."""
    start = 10_000
    taken = {names.plain(e.name) for e in observation.elements if e.name}
    return [screen.Element(start + i, _SEEN, text, rect) for i, (rect, text) in enumerate(observation.texts[:250]) if 1 < len(text) <= 80 and names.plain(text) not in taken]


def rows_with(who: str, observation: screen.Observation) -> list[screen.Element]:
    """Lines of a list that have every word of ``who`` in them, as it was heard; from the top down."""
    wanted = [w for w in names.plain(who).split() if w not in ("the", "a", "an", "my", "of")]
    pages = [e.rect for e in observation.elements if e.kind == "document"]
    page = max(pages, key=lambda r: r.width * r.height, default=None)
    found = []
    for e in observation.elements:
        if e.kind not in ("listitem", "dataitem", "treeitem", "link", "button") or e.rect.width < 180 or not 12 <= e.rect.height <= 160 or page and not page.contains(*e.center):
            continue
        there = names.plain(e.name).split()
        more = names.plain(e.name).replace(" ", "") != "".join(wanted) and len(there) > len(wanted)  # a button with only that name is no line of a list
        there += [a + b for a, b in zip(there, there[1:])]  # "Oaktree" is Oak Tree
        if wanted and more and all(any(w == t or len(w) > 3 and names.likeness(w, t) >= 0.82 for t in there) for w in wanted):
            found.append(e)
    outer = [e for e in found if not any(o is not e and o.rect.contains(*e.center) and o.rect.width * o.rect.height > e.rect.width * e.rect.height for o in found)]
    return sorted(outer, key=lambda e: e.rect.top)


def items(observation: screen.Observation, what: str) -> list[screen.Element]:
    """The main list of a window in reading order: chats, videos, results, files..."""
    pages = [e.rect for e in observation.elements if e.kind == "document"]
    page = max(pages, key=lambda r: r.width * r.height, default=None)
    kinds = _ITEMS.get(what, _LISTED)
    found = [e for e in observation.elements if e.kind in kinds and len(e.name) > 2 and e.rect.height >= 12 and (page is None or page.contains(*e.center))]
    if what == "video":
        videos = [e for e in found if re.search(r"watch|video|/shorts/", f"{e.value or ''} {e.name}", re.IGNORECASE)]
        found = videos or [e for e in found if e.rect.width > 120 and e.rect.height > 60]
    groups: dict[tuple[str, int, int], list[screen.Element]] = {}
    for e in found:  # things of one list are of one kind and equally wide, and start at the same height or side
        key = next((k for k in groups if k[0] == e.kind and abs(k[1] - e.rect.width) <= 0.12 * k[1] + 6 and (abs(k[2] - e.rect.left) < 14 or what in ("video", "product", "photo", "image", "picture", "file", "folder"))), None)
        groups.setdefault(key or (e.kind, e.rect.width, e.rect.left), []).append(e)
    if what in ("result", "link", "article", "story", "news") and found:  # links of a page differ in width: they begin at one side
        groups = {}
        for e in found:
            side = next((k for k in groups if abs(k[2] - e.rect.left) < 14), (e.kind, 0, e.rect.left))
            groups.setdefault(side, []).append(e)
    if not groups:
        return []
    def size(group: list[screen.Element]) -> float:
        listed = 2.0 if group[0].kind in ("listitem", "dataitem", "treeitem") else 1.0
        return listed * min(len(group), 12) * (sum(e.rect.width * e.rect.height for e in group) / len(group)) ** 0.5

    main = max(groups.values(), key=size)
    main = [e for e in main if not any(o is not e and o.rect.contains(*e.center) and o.rect.width * o.rect.height > e.rect.width * e.rect.height for o in main)]
    result: list[screen.Element] = []
    for e in sorted(main, key=lambda e: (e.rect.top // 24, e.rect.left)):
        if not any(e.name == o.name and abs(e.rect.top - o.rect.top) < 200 for o in result):
            result.append(e)
    return result


class _Base:
    """What the agent provides."""

    settings: Any
    mind: Any
    host: Any
    app_index: apps.AppIndex
    mode: str
    _expected: int
    _opened: int
    _request: str
    _recorded: Any
    _clicked: Any
    _draft_at: Any
    _address_line: Any
    _do_add_person: Any
    _confirm: Any
    _spoken: bool
    is_for_page: Any
    _observe: Any
    _do_click: Any
    _touch: Any
    _do_type_text: Any
    _do_open_app: Any
    _do_open_folder: Any
    _do_web_search: Any
    _windows: Any
    _by_name: Any


class Aware(Writing, _Base):
    """Mixed into the agent."""

    def _wake_up(self) -> None:
        self._looking = threading.Lock()
        self._seen: tuple[float, int, str, World] | None = None
        self._last_set = (0.0, "", "")  # when, "list" or "tick", and its name: for "no, make it yearly"
        self._fixed: tuple[float, list[Thing]] | None = None
        self._last_look: tuple[float, int, screen.Observation] | None = None  # when, after how many inputs, and what was seen
        self._doubts: dict[str, Reading] = {}
        self._numbered: list[screen.Element] = []
        self._numbered_at: tuple[float, int, str] = (0.0, 0, "")  # when, in which window and with which title
        self._spots: list[Spot] = []  # where the work was, the latest one last
        self._common: frozenset[str] = frozenset()
        self._heard_as: tuple[str, tuple[str, ...]] = ("", ())  # the last long task, and how else it was heard
        self._hearings: dict[str, tuple[str, ...]] = {}  # the last sentence that was not clear, and all that was heard of it
        self._start_writing()

    # --------------------------------------------------------------- looking

    def _remember_look(self, seen: screen.Observation) -> None:
        self._last_look = (time.monotonic(), inputs.sent[0], seen)

    def _just_seen(self, window: int) -> screen.Observation | None:
        """What was read of this window a moment ago, if nothing was pressed since and its title is the same. One sentence is looked at from several
        sides, and each of them needs the page; reading it takes a fifth of a second."""
        last = self._last_look
        if last is None or self.mode != modes.DRIVE or time.monotonic() - last[0] > SAME_LOOK or last[1] != inputs.sent[0]:
            return None
        return last[2] if last[2].window.hwnd == window and last[2].window.title == winapi.window_text(window) else None

    def _look_once(self) -> screen.Observation:
        """For understanding a sentence only: what is done afterwards looks again."""
        seen = self._just_seen(self.host.target_window() or winapi.root_window(winapi.foreground_window()))
        return seen if seen is not None else self._observe()

    def look(self, fresh: bool = False) -> World:
        """What is there now. Called as soon as the user begins to speak, so that it is ready when they end."""
        with self._looking:
            window = self.host.target_window() or winapi.root_window(winapi.foreground_window())
            title = winapi.window_text(window) if window else ""
            now = time.monotonic()
            self._note_spot(window)
            if not fresh and self._seen and self._seen[1:3] == (window, title) and now - self._seen[0] < FRESH:
                return self._with_typed(self._seen[3], window)
            things: list[Thing] = []
            menu: tuple[str, ...] = ()
            focus, browser = "", False
            spots: tuple[Spotted, ...] = ()
            loading = False
            observation = None if fresh else self._just_seen(window)
            if observation is None and (observation := self._try_to_see(window)) is not None and not (observation.window.process in screen.BROWSER_PROCESSES and not _page_is_there(observation)):
                self._remember_look(observation)
            if observation is not None and observation.window.process in screen.BROWSER_PROCESSES and not _page_is_there(observation):
                observation = self._try_to_see(window, wait=True) or observation  # just opened: the page is still coming
            if observation is not None:
                browser = observation.window.process in screen.BROWSER_PROCESSES
                loading = browser and not _page_is_there(observation)
                focus = self._focus(observation)
                menu = tuple(dict.fromkeys(_short_entry(e.name) for e in observation.menu))
                named = [e for e in observation.elements if (e.name or e.near) and e.kind != "document"]
                things += [Thing(e.name, "tab") if e.kind == "tab" else Thing(e.name or e.near, "field", (*_short_field(e.name), *_also(e, e.name or e.near))) for e in named if e.kind == "tab" or e.editable]
                words = self._words(observation)
                for e, called in targets([*(e for e in named if e.kind != "tab" and not e.editable), *words]):
                    things.append(Thing(called, "control", _also(e, called)))
                spots = tuple(s for s, _ in spotted(observation, words))
                with contextlib.suppress(OSError, RuntimeError):  # the window may be closing
                    things += [Thing(link.name, "field", _short_field(link.name)) if kind == "edit" else Thing(link.name, "control") for kind, link in screen.out_of_view(observation.window.hwnd)]
            open_now = self._windows()
            things += [Thing(n, "window") for w in open_now for n in apps.window_names(w)[:4]]
            front = tuple(n for w in open_now if w.hwnd == window for n in apps.window_names(w)[:4])
            empty = frozenset(e.name or e.near for e in observation.elements if e.editable and not (e.value or "").strip()) if observation else frozenset()
            world = World(things + self._always(), focus, browser, "", self._common, front, menu, spots, observation.window_rect if observation else None, loading, empty)
            self._seen = (time.monotonic(), window, title, world)
            return self._with_typed(world, window)

    @staticmethod
    def _try_to_see(window: int, wait: bool = False) -> screen.Observation | None:
        """The window as it is now, or None: a window that cannot be read must never end the listening."""
        try:
            return screen.observe(window or None, settle_browser=wait)
        except (OSError, RuntimeError):
            return None

    def look_quietly(self) -> None:
        try:
            self.look()
        except Exception:  # noqa: BLE001 - only to be quicker; the real look follows
            pass

    def sees(self, name: str) -> bool:
        """Is exactly this on the screen, as far as it was just looked at?"""
        return bool(self._seen and time.monotonic() - self._seen[0] < 10 and any(sense.fit(name, t) >= 0.97 for t in self._seen[3].of("control", "tab")))

    def whole_name(self, words: str) -> bool:
        """Is this a click on something that is on the screen, with its whole name? Then nothing more is to come."""
        commands = instant.parse(words)
        if not self._seen or not commands or len(commands) != 1 or commands[0].action != "click_name":
            return False
        name = names.plain(str(commands[0].args.get("name") or ""))
        there = [names.plain(t.name) for t in self._seen[3].of("control", "tab")]
        return name in there and not any(t.startswith(name + " ") for t in there)

    def _stands_there(self, texts: list[str]) -> Reading | None:
        """"Click subscribe", and one button in the window is called that, or begins with it ("Subscribe now"), and no other one nearly so: nothing further down, in other windows or among the programs
        has to be compared with it. Looking for all of that takes longer than the click."""
        if self.mode != modes.DRIVE or product.ONLINE_AI:
            return None
        wanted: dict[str, str] = {}
        for text in texts:
            commands = instant.parse(text) if len(text.split()) <= 8 and not self.mind.learned(text) else None
            if commands and len(commands) == 1 and commands[0].action == "click_name" and not any(v for k, v in commands[0].args.items() if k != "name"):
                wanted[names.plain(str(commands[0].args["name"]))] = str(commands[0].args["name"])
        if not wanted:
            return None
        try:
            here = [e.name for e in self._look_once().elements if e.name and e.kind != "document"]
        except (OSError, LookupError, ValueError, RuntimeError):
            return None
        found = [name for plain, name in wanted.items() if sum(names.plain(h) == plain for h in here) == 1]
        if len(found) == 1:
            return Reading(f'click "{found[0]}"', 1.0)
        fits = sorted(((max(sense.fit(name, Thing(h, "control")) for name in wanted.values()), h) for h in here), reverse=True) if not found else []
        if fits and fits[0][0] >= 0.97 and (len(fits) < 2 or fits[1][0] < 0.85) and '"' not in fits[0][1]:
            return Reading(f'click "{fits[0][1]}"', fits[0][0])
        return None

    def names_here(self) -> list[str]:
        """What may be named in the next sentence, for the speech recognition on this PC: first what is on the screen, as it was just looked at."""
        try:
            things = self._seen[3].things if self._seen and time.monotonic() - self._seen[0] < 30 else self._always()
        except (OSError, RuntimeError):
            return []
        own = [w.strip() for w in self.settings.vocabulary.split(",") if w.strip()]
        if self._seen and self._with_typed(self._seen[3], self._typed.window).waits_for_enter:
            own += ["press Enter", "click Enter"]
        kinds = ("control", "field", "tab", "window", "profile", "place", "browser", "site", "app")
        # Programs with an everyday name are heard anyway; told as names they are heard where nobody said them ("Google" for "choose").
        things = [t for t in things if t.kind not in ("window", "browser", "site", "app") or any(w not in self._common for w in names.plain(t.name).split())]
        # A page can have hundreds of links, and the programs must still be among the names.
        return [*own, *(t.name for kind in kinds for t in [t for t in things if t.kind == kind][:70 if kind == "control" else 25])]

    def doubts(self, text: str) -> bool:
        """Would the user be asked what this means?"""
        return text in self._doubts

    def _with_typed(self, world: World, window: int) -> World:
        last = self._typed
        return replace(world, typed=last.text if last.text and last.window == window and time.monotonic() - last.at < TYPED_AGAIN else "")

    def _always(self) -> list[Thing]:
        if self._fixed is None or time.monotonic() - self._fixed[0] > 60:
            own = [w.strip() for w in self.settings.vocabulary.split(",") if w.strip()]
            index = [a.name for a in self.app_index.apps()]
            self._common = self._common or ears.common_words()
            self._fixed = (time.monotonic(), sense.on_this_pc(index, apps.installed_browsers(), apps.places.all(), own))
        return self._fixed[1]

    @staticmethod
    def _focus(observation: screen.Observation) -> str:
        focused = observation.focused
        if focused is None or not (focused.editable or focused.kind in ("edit", "document") and observation.window.process not in screen.BROWSER_PROCESSES):
            return ""
        if is_address(focused, observation) or observation.window.process in screen.BROWSER_PROCESSES and re.search(r"address and search|location bar", focused.name, re.IGNORECASE):
            return "address"
        return "search" if safety.is_search_field(focused) else "chat" if safety.is_composer(focused) else "text"

    @staticmethod
    def _words(observation: screen.Observation) -> list[screen.Element]:
        """Text that can be clicked; read off the picture if the program does not tell what it shows."""
        found = clickable_words(observation)
        named = [e for e in observation.elements if e.name and e.kind != "document"]
        blind = observation.window.process in screen.BROWSER_PROCESSES and not _page_is_there(observation)  # only the browser's own buttons are known
        if len(found) + len(named) >= 12 and not blind or observation.window_rect.width < 200:
            return found
        if blind and winapi.root_window(winapi.foreground_window()) != observation.window.hwnd:
            return found  # the picture would show another window
        try:
            left, top = observation.window_rect.left, observation.window_rect.top
            read = ocr.lines(observation.screenshot(), left, top)
        except (OSError, RuntimeError, ValueError, TimeoutError):
            return found
        taken = {names.plain(e.name) for e in (*named, *found)}
        return found + [screen.Element(20_000 + i, _SEEN, text, rect) for i, (rect, text) in enumerate(read) if names.plain(text) not in taken]

    # --------------------------------------------------------- understanding

    def heard(self, texts: list[str]) -> Reading:
        """What was meant by what the recognisers wrote, or by what was typed."""
        reading = self._heard(texts)
        return reading if reading.text in self._doubts else sense.with_its_mark(reading, texts)

    def _heard(self, texts: list[str]) -> Reading:
        texts = list(dict.fromkeys(instant.in_order(t) for t in texts))
        if self.mode == modes.DRIVE and any(sense.names_a_box(t) for t in texts):  # "in the subject just type …": the boxes that are here come before everything else that "in …" may mean
            world = self.look()
            if there := sense.in_a_draft(texts, world) or sense.best_words([r for t in texts if (r := sense.into_a_field(t, world) or sense.over_a_field(t, world))], self._common):
                return there
        if self.mode == modes.DRIVE and any(forms.may_be(t, self._just_set()[0]) for t in texts) and (there := forms.read(texts, self.look(), self._just_set(), self._common)):
            return there
        if self.mode == modes.DRIVE and not product.ONLINE_AI and (on := next((t for t in texts if self.is_for_page(t)), "")):
            return Reading(on, 0.95)
        if self.for_the_quick_look(texts):
            return Reading(texts[0], 0.95)
        if there := self._stands_there(texts):
            return there
        if of_a_quiz := next((meant for t in texts if (meant := self.about_a_quiz(t))), ""):
            return Reading(of_a_quiz, 1.0)
        if not any(instant.parse(t) for t in texts) and (bare := [b for t in texts if (b := sense.bare_order(t))]):
            twice = max(bare, key=lambda b: sum(names.plain(b) == names.plain(o) for o in bare))
            if sum(names.plain(twice) == names.plain(o) for o in bare) > 1 or len(texts) == 1 and self._plainly_said(twice):
                texts = [twice]
            elif len(twice.split()) > 1:
                self._doubts[twice] = Reading(twice, sense.SURE - 0.02)
                return self._doubts[twice]
        plain = [t for t in texts if self._plainly_said(t)]  # one of the recognisers heard a whole command: the other one's odd words are no reason to ask the AI
        if not plain and (on := next((t for t in texts if self._said_in_passing(t)), "")):
            if all(len(t.split()) < 5 for t in texts) and (near := sense.read(texts, self.look())).score >= 0.8 and near.sure and self._plainly_said(near.text):
                return near  # "crawl down": short, and there is one command that sounds like it
            return Reading(on, 0.95)  # what it means here is worked out when it is done
        if plain and len(plain) < len(texts):  # the same sentence, once whole and once with words that make no command
            size = min(len(t.split()) for t in plain)
            texts = [t for t in texts if t in plain or instant.parse(t) is not None or size < 6 or not 0.6 < len(t.split()) / size < 1.6]
        if any(sense.explicit(t) for t in texts):
            return sense.read(texts, self.look() if len(texts) > 1 and any(re.match(r"\W*play\b", t, re.IGNORECASE) for t in texts) else World())  # no learned click alias can override an explicit destination
        if on := next((t for t in texts if self.goes_on(t)), ""):  # "from Barkur to Bangalore", after "search a bus"
            return Reading(on, 0.95)
        for text in texts:
            if m := re.fullmatch(r"(?:open|launch|start) (?:the )?([\w.-]+(?: [\w.-]+){0,2})", instant._clean(text), re.I):
                matches = browsers.exact_profiles(m[1])
                if matches:
                    return Reading(f"open the {m[1]} profile", 1.0)
        for text in texts:  # "write the caption Good morning": if there is such a box, these are the words for it
            if (line := instant.labelled(text)) and '"' not in line[1] and any(re.search(rf"\b{line[0].rstrip('s')}", t.name, re.IGNORECASE) for t in self.look().of("field")):
                return Reading(f'type "{line[1]}" in the "{line[0]}" field', 0.95)
        if self.mode == modes.DRIVE and not product.ONLINE_AI and (own := next((t for t in texts if self.own_way(t)), "")):  # files, tables, reminders: names in it are not on the screen
            return Reading(own, 0.95)
        if making := next((t for t in texts if self._is_making(t)), ""):  # its words are about the thing, not about the screen
            return Reading(self.mind.fill(making), 0.95)
        if said := sense.conversation(texts, self._common):
            return Reading(said, 0.95)
        long = [t for t in texts if jobs.is_job(t)]
        if long and len(long) < len(texts) and (short := sense.read([t for t in texts if t not in long], self.look())).score >= 0.9 and instant.parse(short.text) is not None:
            long = []  # the other recogniser heard one clear command
        if long and self.mode == modes.DRIVE and taskbrain.choose(self.settings):
            meant = self.mind.fill(sense.job(long, self.look()) if len(texts) > 1 else long[0])  # the task AI reads the whole sentence with the screen beside it
            self._heard_as = (meant, tuple(t for t in texts if names.plain(t) != names.plain(meant)))
            return Reading(meant, 0.95)
        texts = [self.mind.fill(self.mind.learned(t) or t) for t in texts]
        began = time.monotonic()
        reading = sense.read(texts, self.look())
        looked = self._seen
        if looked and looked[0] < began and (not reading.sure or looked[3].menu or sense.launches(reading.text)):
            reading = sense.read(texts, self.look(fresh=True))  # a menu or page may have opened since: look before doing or asking
        if not reading.sure:
            self._hearings = {reading.text: tuple(texts)}
            if reading.score >= MAYBE:
                self._doubts[reading.text] = reading
        return reading

    def clear(self, text: str) -> bool:
        """A whole command, and what it names is here: nothing to doubt."""
        if instant.parse(text) is None or not self._plainly_said(text):
            return False
        reading = sense.read([text], self.look())
        return reading.sure and reading.score >= 0.8

    def agreed(self, texts: list[str], alike: bool = False) -> bool:
        """Did both quick recognisers hear the same clear command?"""
        meant = {repr([(c.action, {k: names.plain(v) if isinstance(v, str) else v for k, v in c.args.items()}) for c in instant.parse(t) or ()]) for t in texts}
        return (alike or len(texts) > 1) and len(meant) == 1 and self.clear(texts[0])

    def _is_work(self, text: str) -> bool:
        return jobs.is_job(text) or self.is_for_page(text)

    def _ask_back(self, question: str, of_these: bool = False) -> str:
        """What the user answers to a question about what was meant. A new instruction takes the place of the old one."""
        answer = self.host.ask(question) or ""
        if other := instant.instead(answer, self._is_work, of_these):
            raise Instead(other)
        return answer

    def predict(self, task: str, options: tuple[str, ...], stopped: Callable[[], bool]) -> guess.Guess | None:
        """What was most likely said, from its sound and from what is on the screen. None without a task AI, or if that is too slow today."""
        heard = self._hearings.pop(task, ())
        mind = taskbrain.choose(self.settings) if heard and self._spoken and self.mode == modes.DRIVE and time.monotonic() - self._slow_at > 20 else None  # one long wait is enough
        if mind is None:
            return None
        self.host.status("Working out what you said…")
        ends = time.monotonic() + (FEW_WORDS if len(task.split()) < 5 else GUESSING)
        try:
            observation = self._observe()
            shown = tasker.view(observation, self._words(observation)).text()
            return guess.ask(mind, heard, shown, lambda: stopped() or time.monotonic() > ends, options)
        except (GroqError, OSError, RuntimeError):
            return None  # then the user is asked, as without it

    def _settled(self, task: str, stopped: Callable[[], bool] = lambda: False) -> str:
        """The instruction, after asking the user which of two readings is right."""
        reading = self._doubts.pop(task, None)
        if reading is None:
            return task
        options = [reading.text, *reading.choices][:3]
        if meant := self.predict(task, tuple(options), stopped):
            if meant.sure:
                self.host.status(f"I take it as: {meant.meant}")
                return meant.meant
            options = [meant.meant, *(o for o in options if names.plain(o) != names.plain(meant.meant))][:3]
        shown = [o.replace('"', "“", 1).replace('"', "”", 1) for o in options]
        question = f"Did you mean: {shown[0]}?" if len(shown) == 1 else "Did you mean\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(shown, 1)) + "\nSay the number."
        answer = self._ask_back(question)
        if unclear := len(options) > 1 and bool(_ANSWER_YES.fullmatch(answer)) and not chosen(answer, len(options)):  # yes to which one?
            answer = self._ask_back(question)
            unclear = bool(_ANSWER_YES.fullmatch(answer)) and not chosen(answer, len(options))
        if not answer or _ANSWER_NO.match(answer) or unclear:
            raise Declined("All right. Please say it once more, in other words.", final=True)
        if _ANSWER_YES.fullmatch(answer):
            return options[0]
        if n := chosen(answer, len(options)):
            return options[n - 1]
        again = sense.read([answer], self.look())  # another instruction, or the name once more
        near = max(options, key=lambda o: sense.fit(answer, Thing(re.sub(r'^.*?"|"$', "", o), "control")))
        if again.sure and instant.parse(again.text):
            return again.text
        if sense.fit(answer, Thing(re.sub(r'^.*?"|"$', "", near), "control")) > 0.6:
            return near
        raise Declined("I did not get that. Please say the whole instruction once more.", final=True)

    def _refit(self, command: Command) -> Command:
        """A later step of an instruction: its name is looked for on the screen as it is now."""
        if product.ONLINE_AI or command.action not in sense._TARGETS or self.mode not in (modes.DRIVE, modes.DRY_RUN):
            return command
        reading = sense.refit(command, self.look(fresh=True))
        if reading is None or not reading.sure:
            return command
        commands = instant.parse(reading.text)
        return commands[0] if commands and len(commands) == 1 else command

    # ----------------------------------------------------- finding and clicking

    def _find(self, args: dict[str, Any], observation: screen.Observation, fields: bool = False) -> screen.Element:
        """The control the user named, by its sound if need be. Asks when several fit."""
        name, kind = str(args.get("name") or ""), str(args.get("kind") or "")
        pool = [e for e in observation.elements if (e.name or e.near) and e.kind != "document"]
        if fields:
            pool = [e for e in pool if e.editable or e.kind in ("edit", "combobox")]
        elif not kind:
            pool += self._words(observation)
        if kind == "button" and not any(e.kind == "button" for e in pool):
            pool += self._words(observation)
        things = [(e, Thing(title, "control", _also(e, title))) for e, title in targets(pool)]
        scored = sorted(((sense.fit(name, t), -i, e) for i, (e, t) in enumerate(things)), key=lambda s: (-s[0], -s[1]))
        if (not scored or scored[0][0] < 0.95) and sight.is_a_place(name):
            if where := sight.described(name):
                return self._by_place(where, name, observation, fields)
            scored = []
        scored = [s for s in scored if s[0] >= SURE]
        if not scored:
            raise LookupError(f"nothing on the screen is called “{name}”")
        close = [e for points, _, e in scored if scored[0][0] - points < 0.03]
        if any(e.kind != _SEEN for e in close):  # words that are only shown, like the title of the open chat
            close = [e for e in close if e.kind != _SEEN]
        # A row and the text or link inside it are one target.
        close = [e for e in close if not any(o is not e and _overlap(o.rect, e.rect) and (o.kind != _SEEN, o.rect.width * o.rect.height) > (e.kind != _SEEN, e.rect.width * e.rect.height) for o in close)]
        if len(close) > 1 and observation.window.process in screen.BROWSER_PROCESSES and (page := next((e.rect for e in observation.elements if e.kind == "document"), None)):
            close = [e for e in close if page.contains(*e.center)] or close  # "click Back": the page has such a button, so the browser's own is not meant
        if fields and len(close) > 1 and (here := self._draft_in_use(observation)):  # two emails side by side: the one that was worked on
            close = [e for e in close if here.contains(*e.center)] or close
        return close[0] if len(close) == 1 else self._which(close[:9], name, observation)

    def _by_place(self, where: sight.Where, name: str, observation: screen.Observation, fields: bool = False) -> screen.Element:
        """"The button next to Cancel", "the second box": found by its place, its kind or its colour."""
        if fields and where.what != "list":
            where = replace(where, what="field")
        pairs = spotted(observation, self._words(observation))
        def colour(rect: winapi.Rect) -> str:
            return sight.colour_of(observation.screenshot(), observation.window_rect, rect)

        found = sight.choose(where, [s for s, _ in pairs], observation.window_rect, sense.fits, colour)
        elements = [next(e for s, e in pairs if s is f) for f in found]
        if not elements:
            raise LookupError(f"I looked, but I see no {name} here. Say “show numbers”, and then the number")
        return elements[0] if len(elements) == 1 else self._which(elements[:9], name, observation)

    def _draft_in_use(self, observation: screen.Observation) -> Any:
        """The part of the window with the draft the cursor is in, or was in when I last typed there."""
        focused, last = observation.focused, self._typed
        if focused is None or not focused.editable or is_address(focused, observation):
            spots = [(last.at, last.box)] if last.box is not None and last.window == observation.window.hwnd else []
            spots += [(self._draft_at[2], self._draft_at[1])] if self._draft_at and self._draft_at[0] == observation.window.hwnd else []
            focused = max((s for s in spots if time.monotonic() - s[0] < 300), key=lambda s: s[0], default=(0.0, None))[1]
        return skills.panel(observation, focused) if focused is not None else None

    def _find_or_scroll(self, args: dict[str, Any], context: Any, control: Control, fields: bool = False) -> screen.Element:
        """Like ``_find``; what is further down or up in the window is scrolled to first."""
        try:
            return self._find(args, context.observation, fields)
        except LookupError:
            if self.mode != modes.DRIVE:
                raise
            name = str(args.get("name") or "")
            beyond = [(sense.fit(name, Thing(link.name, "control")), -i, link) for i, (kind, link) in enumerate(screen.out_of_view(context.observation.window.hwnd)) if not fields or kind in ("edit", "combobox")]
            points, _, link = max(beyond, key=lambda b: b[:2], default=(0.0, 0, None))
            if link is None or points < SURE or screen.bring_into_view(link) is None:
                raise
        control.sleep(0.15)
        context.observation = self._observe()
        return self._find({**args, "name": link.name}, context.observation, fields)

    def _which(self, found: list[screen.Element], name: str, observation: screen.Observation, question: str = "") -> screen.Element:
        """Number the things that fit and let the user choose. Returns the chosen one where it is after the answer."""
        if self.mode != modes.DRIVE:
            raise LookupError(f"{len(found)} things here are called “{name}”")
        self._show_numbers(found, 60)
        labels = "\n".join(f"{i}. {e.name[:40] or e.kind} ({e.kind}, {sight.place_of(e.rect, observation.window_rect)})"
                           for i, e in enumerate(found, 1))
        try:
            answer = self._ask_back(f"{question or 'Which one? Say its number.'}\n{labels}", True)
        finally:
            self.host.clear_drawings()
        n = chosen(answer, len(found))
        if not n and answer and not _ANSWER_NO.match(answer):  # the name of one of them
            fits = sorted(((sense.fit(answer, Thing(e.name, "control")), i) for i, e in enumerate(found, 1) if e.name), reverse=True)
            if fits and fits[0][0] >= SURE and (len(fits) == 1 or fits[0][0] - fits[1][0] > 0.05):
                n = fits[0][1]
        if not n:
            raise Declined("I left it as it is.", final=True)
        return self._still_there(found[n - 1], self._observe(), observation)

    def _still_there(self, element: screen.Element, now: screen.Observation, before: screen.Observation | None = None) -> screen.Element:
        """The same thing on the screen as it is now. Never something else that happens to be at its place."""
        if before is not None and now is before:
            return element
        pool = [e for e in now.elements if e.kind == element.kind and e.name == element.name] if element.id < 10_000 else [
            e for e in self._words(now) if names.plain(e.name) == names.plain(element.name)]
        def far(e: screen.Element) -> int:
            return abs(e.center[0] - element.center[0]) + abs(e.center[1] - element.center[1])

        near = min(pool, key=far, default=None)
        if near is None or not element.name and far(near) > 12 or len(pool) > 1 and far(near) > 40 or far(near) > 400:
            raise LookupError("the screen has changed, so I did not click. Please say it again")
        return near

    def _as_seen(self, element: screen.Element, now: screen.Observation | None) -> None:
        """Something out of a picture has no name in Windows: its place has to look as it did in that picture."""
        seen = next((s for s in self._in_picture if s.element is element), None)
        if seen is None or not eyes.still(seen, now or self._observe()):
            raise LookupError("the picture has changed, so I did not click. Look at it again")

    _in_picture: list[eyes.Seen] = []  # what the AI saw in the last picture of a window (tasker.py)

    def _show_numbers(self, elements: list[screen.Element], seconds: float) -> None:
        self.host.draw([drawing.Shape("number", e.rect, f"{i}\n") for i, e in enumerate(elements, 1)], seconds)

    def _do_numbers(self, _: dict[str, Any], context: Any, __: Control) -> str:
        """A number on everything that can be clicked: works in every program, whatever things are called."""
        observation = context.observation
        kinds = ("text", "image", "document", "group", "custom")
        found = [e for e in observation.elements if e.kind not in kinds and e.rect.width > 8 and e.rect.height > 8]
        if len(found) < 6:
            found += self._words(observation)
        found = [e for e in found if not any(o is not e and _overlap(o.rect, e.rect) and o.rect.width * o.rect.height < e.rect.width * e.rect.height and o.kind == e.kind for o in found)]
        self._numbered = sorted(found[:99], key=lambda e: (e.rect.top // 20, e.rect.left))
        if not self._numbered:
            raise LookupError("I see nothing here that can be clicked")
        self._numbered_at = (time.monotonic(), observation.window.hwnd, observation.window.title)
        self._show_numbers(self._numbered, NUMBERS_LAST)
        return "Say “click” and a number"

    def _do_click_number(self, args: dict[str, Any], context: Any, control: Control) -> str:
        n = int(args["n"])
        self.host.clear_drawings()
        numbered, (at, window, title), self._numbered = self._numbered, self._numbered_at, []
        now = context.observation
        if not numbered:
            raise LookupError("there are no numbers on the screen. Say “show numbers” first")
        if time.monotonic() - at > NUMBERS_LAST or (window, _title(title)) != (now.window.hwnd, _title(now.window.title)):
            raise LookupError("the numbers belong to an older screen. Say “show numbers” again")
        if not 1 <= n <= len(numbered):
            raise LookupError(f"there is no number {n} here")
        return self._click_element(self._still_there(numbered[n - 1], now), context, control)

    def _click_element(self, element: screen.Element, context: Any, control: Control, button: str = "") -> str:
        """Click something found on the screen, also if it is only text."""
        if element.id < 10_000 and context.observation.element(element.id) is element:
            outcome: str = self._do_click({"id": element.id, "button": button or "left"}, context, control)
        else:
            now = self._approved(safety.for_click(element), context.observation.window.hwnd)
            last = self._last_look
            if now is None and element.id < eyes.FIRST and last is not None and last[2] is context.observation and time.monotonic() - last[0] > 0.25:
                now = self._observe()  # words have no control that is looked for again: the page may have moved since it was read
            if element.id >= eyes.FIRST:
                self._as_seen(element, now)
            elif now is not None:
                element = self._still_there(element, now)
            element = self._from_under(element, context.observation, control)
            self.host.point(*element.center)
            self._clicked = (element.rect, context.observation.window.hwnd, time.monotonic())
            x, y = element.center
            self._touch(x, y, control, button or "left", element, context.observation.window.hwnd)
            outcome = f"{button + ' ' if button else ''}clicked “{skills.short_name(element, context.observation)}”"
        self._recorded = None
        return outcome

    def _do_click_nth(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"The second one", "the first video": counted in the main list of the window."""
        what, n = str(args.get("what") or ""), int(args.get("n") or 1)
        if what in _CHATS and len(rows := skills.chats(context.observation)) > 1:
            found = [e for e, _ in sorted(rows, key=lambda r: r[0].rect.top)]
        else:
            for _ in range(12):  # a browser's own buttons are never counted instead of a page that is still loading
                if context.observation.window.process not in screen.BROWSER_PROCESSES or _page_is_there(context.observation):
                    break
                control.sleep(0.25)
                context.observation = self._observe()
            else:
                raise LookupError("I cannot read this page yet. Please say it again in a moment")
            films = what in ("video", "song")
            found = media.found(context.observation) if films else items(context.observation, what)
            for _ in range(10):  # the frame of a page is there before its list
                if found or context.observation.window.process not in screen.BROWSER_PROCESSES:
                    break
                control.sleep(0.25)
                context.observation = self._observe()
                found = media.found(context.observation) if films else items(context.observation, what)
            found = found or [e for e in items(context.observation, what) if not media._NO_TITLE.fullmatch(e.name)]
            if not films and what in ("", "product", "item", "result", "article", "thing", "deal", "offer") and context.observation.window.process in screen.BROWSER_PROCESSES:
                from . import onsite

                listed = onsite.entries(context.observation)
                sold = onsite.numbers(context.observation, listed, "price")
                if len(goods := [e for e in listed if e.name in sold and not onsite.A_FILTER.fullmatch(e.name)]) >= 3:
                    found = goods  # a shop: the first one is the first thing with a price, and not a filter beside the list
                else:
                    found = [e for e in found if not onsite.A_FILTER.fullmatch(e.name)] or found
            if 0 < len(found) < n <= 40 and context.observation.window.process in screen.BROWSER_PROCESSES:
                return self._nth_further_down(found, what, n, context, control)
        if len(found) < abs(n):
            raise LookupError(f"I count only {len(found)} {what or 'thing'}{'s' if len(found) != 1 else ''} here")
        element = found[n - 1 if n > 0 else n]
        return self._click_element(element, context, control)

    def _do_open_row(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Open the email from Oak Tree": the first line of a list that has these words. The newest stands on top."""
        who, what = str(args.get("who") or ""), str(args.get("what") or "")
        found = rows_with(who, context.observation)
        for _ in range(8):  # the list may still be coming
            if found or context.observation.window.process not in screen.BROWSER_PROCESSES:
                break
            control.sleep(0.25)
            context.observation = self._observe()
            found = rows_with(who, context.observation)
        if not found:
            if what in ("message", "conversation"):  # "the conversation with ..." may be a chat or a button with that name
                return str(self._do_click_name({"name": who}, context, control))
            raise LookupError(f"I see no {what or 'line'} from or about “{who}” in this list")
        return self._click_element(found[0], context, control)

    def _nth_further_down(self, first: list[screen.Element], what: str, n: int, context: Any, control: Control) -> str:
        """The eighth video is not on the screen yet: go down and count on, each one only once."""
        counted = {e.name: e for e in first}
        for _ in range(12):
            before = len(counted)
            self._do_scroll({"direction": "down", "amount": 4}, context, control)
            control.sleep(0.4)
            context.observation = self._observe()
            for e in media.found(context.observation) if what in ("video", "song") else items(context.observation, what):
                counted.setdefault(e.name, e)
                if len(counted) == n:
                    return self._click_element(e, context, control)
            if len(counted) == before:
                break
        raise LookupError(f"I count only {len(counted)} {what or 'thing'}{'s' if len(counted) != 1 else ''} here")

    # --------------------------------------------------------------- typing

    def _type_in_terminal(self, text: str, observation: screen.Observation, control: Control) -> str:
        """Only insert text in a verified prompt. A separate Enter requires approval."""
        if self.mode != modes.DRIVE:
            raise background.NotPossible("Terminal typing needs Drive mode.")
        if not text.strip() or any(ord(c) < 32 for c in text):
            raise LookupError("Please dictate a single line for the terminal.")
        hwnd = observation.window.hwnd
        standalone = observation.window.process in safety._TERMINALS
        if not standalone and observation.window.process not in ("code.exe", "code - insiders.exe", "cursor.exe"):
            raise LookupError("Open a terminal or the VS Code terminal panel first.")

        def ready(o: screen.Observation) -> bool:
            return o.window.hwnd == hwnd and (standalone or safety.terminal_input(o.focused))

        current = self._observe()
        if current.window.hwnd != hwnd:
            raise LookupError("The active window changed before I could type.")
        if not ready(current):
            targets = [e for e in current.elements if safety.terminal_input(e) and not e.password]
            if not targets:
                targets = [e for e in current.elements if e.kind == "tab" and e.name.casefold() == "terminal"]
            if not targets:
                raise LookupError("I cannot identify the terminal input. Focus the terminal prompt and try again.")
            target = targets[0] if len(targets) == 1 else self._which(targets, "Terminal", current)
            self._ensure_target()
            target = self._still_there(target, self._observe(), current)
            self.host.point(*target.center)
            inputs.click(*target.center, control)
            current, ok = self._until(ready, control, 1.5)
            if not ok:
                raise LookupError("I could not verify terminal focus. No text was typed.")
        box = current.focused
        self._confirm(safety.for_typing(box, text, current))
        self._ensure_target()

        def moved() -> bool:
            now = self._observe()
            return (not ready(now) or bool(now.focused and now.focused.password)
                    or box is not None and (now.focused is None or not same_box(box, now.focused)))

        if moved():
            raise LookupError("Terminal focus changed. No text was typed.")
        previous = current.focused_text or (box.value if box else "") or current.page_text
        with control.whole():
            inputs.type_text(text, control, left=moved)
        for _ in range(5):
            control.sleep(0.1)
            after = self._observe()
            if not ready(after) or (box and (not after.focused or not same_box(box, after.focused))):
                raise safety.Unverified("I lost sight of the terminal. Please check the prompt before retrying.")
            visible = after.focused_text or (after.focused.value if after.focused else "") or after.page_text
            if visible and visible.count(text) > previous.count(text):
                return "typed in the terminal without pressing Enter"
        raise safety.Unverified("I typed without pressing Enter but could not verify the text. Check the terminal prompt.")

    def _do_type_in(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """Type into the field that was named."""
        name, text = str(args.get("field") or ""), str(args.get("text") or "")
        observation = context.observation
        if _NO_WORDS.fullmatch(text):  # "in the subject write it": the words themselves are still to come
            text = self.host.ask(f"What shall I write in “{name}”?") or ""
            if not text.strip() or _ANSWER_NO.fullmatch(text):
                raise Declined("I wrote nothing.", final=True)
            self._ensure_target()
        if name.casefold() == "terminal":
            return self._type_in_terminal(text, observation, control)
        if self.mode == modes.DRIVE and (line := self._address_line(name, observation)):
            return str(self._do_add_person({"name": text, "line": line}, context, control))
        if name.casefold() in ("to", "cc", "bcc") and observation.window.process in screen.BROWSER_PROCESSES:
            raise LookupError("I can’t verify that recipient field. Open the draft and select the recipient line first.")
        if re.fullmatch(r"(?:address|url|web address|location)(?: and search bar)?|address and search", name, re.IGNORECASE) and observation.window.process in screen.BROWSER_PROCESSES:
            if self.mode != modes.DRIVE:
                raise background.NotPossible("In Background mode I cannot use the address bar. Say “open” and the address instead.")
            inputs.press("ctrl+l", control)
            control.sleep(0.12)
            context.observation = self._observe()
            if self._focus(context.observation) != "address":
                raise LookupError("the cursor did not go into the address bar, so I typed nothing")
            return str(self._do_type_text({"text": text}, context, control)) + self._after_typing(text, context, control)
        try:
            element = self._find_or_scroll({"name": name}, context, control, fields=True)
            observation = context.observation
        except LookupError:
            boxes = [e for e in observation.elements if e.editable and not is_address(e, observation)]
            here = ", ".join(f"“{e.name[:40]}”" for e in boxes[:4] if e.name)
            if re.fullmatch(r"search(?: bar| box)?", name, re.IGNORECASE):
                boxes = [e for e in boxes if safety.is_search_field(e)]
            elif re.fullmatch(r"message|text|chat|comment|reply|typing", name, re.IGNORECASE):
                boxes = [e for e in boxes if safety.is_composer(e)]
            else:
                boxes = []  # another box is never filled in instead
            if len(boxes) != 1:
                raise LookupError(f"I see no field called “{name}” here" + (f", only {here}" if here else "")) from None
            element = boxes[0]
        said = str(self._do_type_text({"id": element.id, "text": text}, context, control))
        after = self._after_typing(text, context, control)
        return (said.removesuffix(f" into {element.label()}") if " into " in after[:7] else said) + after

    def _just_set(self) -> tuple[str, str]:
        """The list or tick that was set last, if nothing was typed since and it is not long ago: "no, make it yearly", "untick it"."""
        at, kind, name = self._last_set
        return (kind, name) if at > self._typed.at and time.monotonic() - at < 90 else ("", "")

    def _do_choose_in(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Set the plan to monthly": the entry of a list, which opens for it."""
        name, wanted = str(args.get("field") or ""), str(args.get("text") or "")
        lists = [e for e in context.observation.elements if e.kind == "combobox" and (e.name or e.near)]
        box = next((e for e in lists if (e.name or e.near) == name), None) or max(lists, key=lambda e: sense.fit(name, Thing(e.name or e.near, "control")), default=None)
        if box is None or sense.fit(name, Thing(box.name or box.near, "control")) < SURE:
            raise LookupError(f"I see no list called “{name[:40]}” here")
        label = box.name or box.near or name

        def entries(o: screen.Observation) -> list[screen.Element]:
            return [e for e in o.elements if e.kind in ("listitem", "menuitem") and e.name and e.rect.width > 0]

        before = {(e.name, e.rect) for e in entries(context.observation)}
        self._click_element(box, context, control)
        there: list[screen.Element] = []
        for _ in range(10):
            control.sleep(0.12)
            now = self._observe()
            there = [e for e in entries(now) if (e.name, e.rect) not in before] or there
            if there and (at := forms.option(wanted, [e.name for e in there])) >= 0:
                context.observation, context.stale = now, False
                self._click_element(there[at], context, control)
                self._last_set = (time.monotonic(), "list", label)
                return self._list_shows(label, there[at].name, control)
        with contextlib.suppress(OSError, RuntimeError):
            inputs.press("esc", control)
        raise LookupError(f"the list “{label[:40]}” has no “{wanted[:40]}”" + (f", only {', '.join(e.name[:30] for e in there[:8])}" if there else ""))

    def _list_shows(self, label: str, entry: str, control: Control) -> str:
        """Does the list show it now?"""
        for _ in range(6):
            control.sleep(0.12)
            now = next((e for e in self._observe().elements if e.kind == "combobox" and (e.name or e.near) == label), None)
            if now is not None and names.plain(entry) in names.plain(f"{now.value} {now.name}"):
                return f"chose “{entry[:60]}” in “{label[:40]}”"
        raise safety.Unverified(f"I clicked “{entry[:60]}” in the list “{label[:40]}”, but I cannot see that it is chosen")

    def _do_write_over(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Change the subject to picnic": other words in place of those in this box."""
        name, text = str(args.get("field") or ""), str(args.get("text") or "")
        element = self._find_or_scroll({"name": name}, context, control, fields=True)
        old = words_in(element, context.observation)
        if old is None:
            raise LookupError("I cannot read what is in this box, so I changed nothing")
        if old.strip():
            self._clear_box(element, old, {}, context.observation, control)
            context.observation = self._observe()
        return self._do_type_in({"field": element.name or name, "text": text}, context, control)

    # ------------------------------------------------------- switches and names

    def _do_turn(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """Turn something on or off: a switch in this window, else the one on its settings page."""
        name, on = str(args.get("name") or ""), bool(args.get("on"))
        page = names.plain(name).removesuffix(" settings")
        if (done := self._flip(name, on, context.observation, context, control)) is not None:
            return done
        if page not in apps.SETTINGS_PAGES:
            raise LookupError(f"I see no switch called “{name}” here")
        self._do_open_folder({"name": f"{page} settings"}, None, control)
        self._expected = self._opened or self._expected
        for _ in range(8):
            control.sleep(0.4)
            context.observation = self._observe()
            context.stale = False
            if (done := self._flip(name, on, context.observation, context, control)) is not None:
                return done
        return f"opened the {page} settings; I see no single switch for it there"

    def _flip(self, name: str, on: bool, observation: screen.Observation, context: Any, control: Control) -> str | None:
        found = [(sense.fit(name, Thing(e.name or e.near, "control", _also(e, e.name or e.near))), i, e) for i, e in enumerate(observation.elements) if (e.name or e.near) and e.selected is not None and e.kind in ("button", "checkbox", "custom", "group", "menuitem")]
        points, _, element = max(found, key=lambda f: (f[0], -f[1]), default=(0.0, 0, None))
        if element is None or points < SURE:
            return None
        if element.selected == on:
            return f"“{(element.name or element.near)[:50]}” is {'on' if on else 'off'} already"
        self._click_element(element, context, control)
        for _ in range(6):  # did it really change?
            control.sleep(0.15)
            now = next((e for e in self._observe().elements if e.kind == element.kind and (e.name, e.near) == (element.name, element.near) and _overlap(e.rect, element.rect)), None)
            if now is None or now.selected == on:
                self._last_set = (time.monotonic(), "tick", element.name or element.near)
                return f"turned {'on' if on else 'off'} “{(element.name or element.near)[:50]}”" if now else f"clicked “{(element.name or element.near)[:50]}”; I cannot see whether it is {'on' if on else 'off'} now"
        raise RuntimeError(f"I clicked “{(element.name or element.near)[:50]}”, but it is still {'off' if on else 'on'}")

    def _do_rename(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """Rename the file or folder that is selected in File Explorer."""
        text = re.sub(r'[\\/:*?"<>|]', "", str(args.get("text") or "")).strip()
        if context.observation.window.process != "explorer.exe" or not text:
            raise LookupError("please select a file or folder in File Explorer first")
        inputs.press("f2", control)
        control.sleep(0.35)
        box = self._observe().focused
        if box is None or not (box.editable or box.kind == "edit") or safety.is_search_field(box):
            raise LookupError("no file is ready to be renamed. Please select one first")
        inputs.type_text(text, control, left=self._box_moved(box))
        inputs.press("enter", control)
        for _ in range(8):
            control.sleep(0.2)
            now = self._observe()
            if any(names.plain(e.name).startswith(names.plain(text)) and not e.editable for e in now.elements):
                return f"renamed it to “{text}”"
        raise RuntimeError(f"I do not see “{text}” in the folder. Windows may be asking something, or the name is taken")

    # ------------------------------------------------- where the work was before

    def _note_spot(self, window: int = 0) -> None:
        """Remember the window and tab in front, so that "go back to the same tab" means something."""
        window = window or winapi.root_window(winapi.foreground_window())
        if not window or self.host.own_window(window):
            return
        try:
            info = winapi.window_info(window)
        except (OSError, ValueError):
            return
        spot = Spot(window, _title(info.title), info.process in screen.BROWSER_PROCESSES)
        if not self._spots or self._spots[-1] != spot:
            self._spots = [*self._spots[-19:], spot]

    def _do_go_back(self, args: dict[str, Any], _: Any, control: Control) -> str:
        """"Go back to the same tab": the tab, or window, the work was in before the last change."""
        what = str(args.get("what") or "tab")
        self._note_spot(self.host.target_window())
        here = self._spots[-1] if self._spots else None
        for spot in dict.fromkeys(reversed(self._spots[:-1])):
            if here and (spot.window, spot.title) == (here.window, here.title) or not winapi.user32.IsWindow(spot.window):
                continue
            if what == "window":
                if here and spot.window == here.window:
                    continue
                if not winapi.focus_window(spot.window, timeout=1.5):
                    continue
                self._opened = spot.window
                return f"went back to “{spot.title[:60]}”"
            if not spot.browser:
                continue
            tab = next((e for e in screen.observe(spot.window).elements if e.kind == "tab" and e.name and _same_page(e.name, spot.title)), None)
            if tab is not None:
                return self._to_tab(spot.window, tab, control)
        raise LookupError("I do not know which one you mean. Say its name, for example “go to the WhatsApp tab”" if what == "tab" else "I do not know which window you mean. Please say its name")

    def _to_tab(self, hwnd: int, tab: screen.Element, control: Control) -> str:
        """Click a browser tab and see that it is the open one now."""
        label = skills._ADDRESS.sub("…", _title(tab.name))[:60]
        if self.mode == modes.BACKGROUND:
            with background.keeping_focus(hwnd, control):
                background.click(hwnd, tab, control)
            self._opened = hwnd
            return f"went to the tab “{label}”"
        if not winapi.focus_window(hwnd, timeout=1.5):
            raise RuntimeError("the browser window did not come to the front")
        if not tab.selected:
            now = next((e for e in screen.observe(hwnd, settle_browser=False).elements if e.kind == "tab" and e.name == tab.name and abs(e.center[0] - tab.center[0]) < 40), tab)
            self.host.point(*now.center)
            inputs.click(*now.center, control)
        for _ in range(8):
            if _same_page(tab.name, winapi.window_text(hwnd)) or tab.selected:
                return f"went to the tab “{label}”"
            control.sleep(0.15)
        raise RuntimeError(f"I clicked the tab “{label}”, but it did not open")

    # --------------------------------------------------- what is on the screen

    def _what_i_see(self, task: str) -> str | None:
        """"What do you see?", "is Chrome open?", "which buttons are here?": answered from the screen, not made up."""
        asked = sight.question(task)
        if asked is None or asked.name and re.search(r"[.!?;]\s|, ", asked.name):  # "find me the contact page? I need their address": two sentences are no name
            return None
        windows = self._windows()
        front = self.host.target_window() or winapi.root_window(winapi.foreground_window())
        if asked.about == "windows":
            open_now = sight.listed((_program(w) for w in windows), 12)
            return f"Open now: {open_now}." if windows else "No window is open."
        observation = self._try_to_see(front, wait=True)
        here = next((w for w in windows if w.hwnd == front), None)
        if asked.about == "thing":
            return self._is_it_there(asked, windows, here, observation)
        if observation is None:
            return "I cannot read the window in front."
        if asked.about == "visible_text":
            def compact(value: str) -> str:
                return re.sub(r"[\W_]", "", re.sub(r"\b(?:dot|underscore)\b", "", value.casefold()))

            needle = compact(asked.name)
            visible = [(e.rect, e.name) for e in observation.elements if not e.password]
            visible += observation.texts
            for rect, label in visible:
                if needle and needle in compact(label):
                    return f"Yes, I see “{asked.name}” {sight.place_of(rect, observation.window_rect)}."
            if needle and needle in compact(observation.page_text):
                return f"Yes, I can read “{asked.name}” in this window."
            return f"I can’t verify “{asked.name}” in the visible text."
        named = [e for e in observation.elements if (e.name or e.near) and not is_address(e, observation) and not (e.kind in ("button", "menuitem") and sight.WINDOW_BUTTONS.fullmatch(e.name) and e.rect.top < observation.window_rect.top + 60)]
        pages = [e.rect for e in named if e.kind == "document"]
        inside = [e for e in named if e.kind != "document" and (not pages or any(p.contains(*e.center) for p in pages))]
        parts = {
            "tabs": [e.name for e in named if e.kind == "tab"], "boxes": [e.name or e.near for e in inside if e.editable],
            "buttons": [e.name for e in inside if e.name and e.kind in ("button", "splitbutton", "checkbox", "radio", "menuitem")], "links": [skills.short_name(e, observation) for e in inside if e.kind in ("link", "listitem")],
        }  # fmt: skip
        if asked.about in ("tabs", "boxes"):
            return f"I see these {asked.about}: {sight.listed(map(_title, parts[asked.about]), 10)}." if parts[asked.about] else f"I see no {asked.about} here."
        what = [f"{kind}: {sight.listed(found, 6 if asked.about == 'whole' else 12)}" for kind, found in parts.items() if found and kind not in ("tabs", *(("boxes",) if asked.about == "buttons" else ()))]
        if asked.about == "buttons":
            return f"You can click these. {'. '.join(w[0].upper() + w[1:] for w in what)}." if what else "I see nothing with a name to click here. Say “show numbers”, and I number everything."
        said = f"In front is {_program(here) if here else 'the desktop' if winapi.is_desktop(front) else 'a window'}" + (f" with “{_page_title(here)}”" if here else "") + "."
        others = [_program(w) for w in windows if w.hwnd != front]
        text = " ".join(t for _, t in observation.texts) or " ".join(e.name for e in self._words(observation))
        if not what or observation.window.process in screen.BROWSER_PROCESSES and not _page_is_there(observation):
            what = []  # only the browser's own buttons
        return said + "".join(f" {w[0].upper() + w[1:]}." for w in what) + (f" It says: “{text[:120].rsplit(' ', 1)[0]}…”" if not what and len(text) > 20 else "") + (f" Also open: {sight.listed(others)}." if others else "")

    def _is_it_there(self, asked: sight.Question, windows: list[winapi.WindowInfo], here: winapi.WindowInfo | None, observation: screen.Observation | None) -> str | None:
        window = apps.find_window(asked.name, [*([here] if here else []), *(w for w in windows if w != here)], 0.84)
        if window is not None:
            how = "in front" if window == here else "minimized" if winapi.user32.IsIconic(window.hwnd) else "behind this window"
            return f"Yes, {_program(window)} is open, {how}: “{_page_title(window)}”."
        if observation is not None:
            things = [(sense.fit(asked.name, Thing(e.name or e.near, "control", _also(e, e.name or e.near))), -i, e) for i, e in enumerate([e for e in (*observation.elements, *self._words(observation)) if e.name or e.near])]
            points, _, e = max(things, key=lambda t: t[:2], default=(0.0, 0, None))
            if e is not None and points >= 0.84:
                return f"Yes, I see “{(skills.short_name(e, observation) or e.near)[:60]}” {sight.place_of(e.rect, observation.window_rect)}."
        if not asked.certain and not (asked.opened and (apps.browser_key(asked.name) or self.app_index.find(asked.name) or asked.name.lower() in apps.WEB_APPS)):
            return None  # "is there a god": a question for the conversation
        return f"No, I do not see “{asked.name}” here." + (f" In front is {_program(here)}." if here else "")

    # ------------------------------------------------------------ last resort

    def _nothing_called(self, command: Command, control: Control) -> str | None:
        """Nothing here has this name: offer to look for it on the web."""
        name = str(command.args.get("name") or command.args.get("title") or "").strip()
        if command.action not in ("open_app", "switch_window") or not name or self.mode != modes.DRIVE:
            return None
        own = re.search(r"\bmy (.+)", self._request, re.IGNORECASE)
        tell = f" (Or tell me what it is: “my {name} is …”, and I will remember it.)" if own and names.plain(name) in names.plain(own[1]) else ""
        answer = self._ask_back(f"I find nothing called “{name}” here. Shall I search the web for it?{tell}")
        if tell and self.mind.learn(answer):
            raise Instead(self._request)
        if instant.directed(answer):
            raise Instead(answer)
        if _ANSWER_YES.fullmatch(answer) or re.search(r"\b(?:yes|search|web)\b", answer, re.IGNORECASE):
            return str(self._do_web_search({"query": name}, None, control))
        raise Declined("All right. Please say the name once more.", final=True)


def _program(window: winapi.WindowInfo) -> str:
    """The name of a window's program as people know it."""
    if browser := next((k.title() for k, (exe, *_) in apps.BROWSERS.items() if exe == window.process), ""):
        return browser
    parts = [p.strip() for p in re.split(r"\s+[-–—|]\s+", window.title) if p.strip()]
    return parts[-1][:50] if parts else window.process.removesuffix(".exe").title()


def _page_title(window: winapi.WindowInfo) -> str:
    """The title without the program's name behind it."""
    parts = re.split(r"\s+[-–—|]\s+", _title(window.title))
    return " - ".join(p for p in parts[:-1] if not re.fullmatch(r"\[.*\]", p))[:60] or parts[0][:60]


def _short_entry(name: str) -> str:
    """A menu's entry without its shortcut: "Open Recent\tCtrl+R"."""
    return re.split(r"\t|\s+(?=(?:Ctrl|Alt|Shift|Win)\+)", name)[0].strip()


def _title(text: str) -> str:
    """A window or tab title without what changes by itself: "(3) Inbox", "*notes"."""
    return re.sub(r"^(?:\W*\(\d+\+?\))?\W*", "", _TAB_EXTRAS.sub("", re.sub(r"[\u200b-\u200f]", "", text))).strip()


_TAB_EXTRAS = re.compile(r"\s[-–—]\s(?:memory usage|part of|pinned|inactive|audio|playing|muted)\b.*$", re.IGNORECASE)


def _same_page(tab: str, title: str) -> bool:
    """Is this the tab with that title? A window's title goes on: "WhatsApp - Work - Google Chrome"."""
    a, b = (names.plain(re.sub(r"\(\d+\+?\)", " ", _TAB_EXTRAS.sub("", t))) for t in (tab, title))
    return bool(a and b) and (a == b or a.startswith(b + " ") or b.startswith(a + " "))


def _page_is_there(observation: screen.Observation) -> bool:
    pages = [e.rect for e in observation.elements if e.kind == "document"]
    return sum(any(p.contains(*e.center) for p in pages) for e in observation.elements if e.kind != "document") > 2


def _overlap(a: winapi.Rect, b: winapi.Rect) -> bool:
    """Is most of the smaller one inside the other?"""
    width, height = min(a.right, b.right) - max(a.left, b.left), min(a.bottom, b.bottom) - max(a.top, b.top)
    return width > 0 and height > 0 and width * height >= 0.6 * max(1, min(a.width * a.height, b.width * b.height))


def yes(answer: str) -> bool:
    return bool(_ANSWER_YES.fullmatch(answer))


def no(answer: str) -> bool:
    return bool(_ANSWER_NO.match(answer))


def not_heard(text: str) -> str:
    if len(text.split()) > 1 and offline._VERBS.match(text):
        return (f"I understood “{text[:120]}”, but I do not know how to do that yet. Try it in other words, or say “when I say …, open …” and I will learn it. "
                "To click something without a name, say “show numbers”.")
    return f"I heard “{text[:120]}”. I did not get what to do with it. Please say it once more, for example {offline.EXAMPLES}."
