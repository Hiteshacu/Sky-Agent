"""Making sense of what was heard: the words are compared with what is really there.

People speak with accents, microphones are poor, and speech recognition writes "What's up" for WhatsApp or
"tight" for "type". So a sentence is never taken letter by letter. Every reading of it (two recognisers, and
words that sound the same) is measured against the screen in front, the open windows and tabs, and the apps and
browser profiles of this PC; the reading that fits best is carried out. When two fit equally well, the user is asked.

Nothing here knows single tasks. It knows kinds of actions (open, click, type, close...) and kinds of things.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from . import apps, instant, names, offline, sayings, sight, spelling, talk
from .instant import Command
from .sounds import alike

if TYPE_CHECKING:
    from .winapi import Rect

SURE = 0.72  # a name has to fit this well to be used without asking
APP_SURE = 0.84  # hundreds of programs are installed, and one of them always sounds a little like it
MAYBE = 0.56  # below this it is not even worth a question
CLOSE_CALL = 0.05  # two names this near to each other: ask


@dataclass(frozen=True, slots=True)
class Thing:
    """Something with a name that an instruction can be about."""

    name: str
    kind: str  # control | field | tab | window | browser | app | site | profile | place | folder | word
    also: tuple[str, ...] = ()


@dataclass(slots=True)
class World:
    """What is there right now."""

    things: list[Thing] = field(default_factory=list)
    focus: str = ""  # where typing would go: address | search | chat | text | "" (nowhere)
    browser: bool = False  # a browser is in front
    typed: str = ""  # what was typed a moment ago
    common: frozenset[str] = frozenset()  # ordinary English words: these are not mended in a text
    front: tuple[str, ...] = ()  # what the window in front may be called
    menu: tuple[str, ...] = ()  # the entries of a menu that is open
    spots: tuple[sight.Spotted, ...] = ()  # everything on the screen with its place
    area: Rect | None = None  # the window in front
    loading: bool = False  # a page whose contents cannot be read yet
    empty: frozenset[str] = frozenset()  # the names of boxes with nothing in them

    def of(self, *kinds: str) -> list[Thing]:
        return [t for t in self.things if t.kind in kinds]

    @property
    def waits_for_enter(self) -> bool:
        """Something was typed into the address bar or a search box a moment ago: the next thing people say is mostly "press Enter"."""
        return bool(self.typed) and self.focus in ("address", "search")


@dataclass(slots=True)
class Reading:
    text: str  # the instruction in clear words, with the real names in it
    score: float  # 0..1
    choices: tuple[str, ...] = ()  # other instructions that fit as well: ask

    @property
    def sure(self) -> bool:
        return self.score >= SURE and not self.choices


# ----------------------------------------------------------------------- names


def _short_forms(name: str, words: int) -> Iterator[tuple[str, float]]:
    """What people may call a thing with a long name, and how much less certain that is."""
    name = re.sub(r"^\(\d+\+?\)\s*|\s*\(\d+\+?\)$", "", name).strip()
    yield name, 0.0
    parts = [p.strip() for p in re.split(r"\s+[-–—|·•:]\s+|[\n,(;]|: ", name) if p.strip()]
    for part in parts[:3]:
        if part != name:
            yield part, 0.01 if part == parts[0] else 0.04
    spoken = re.findall(r"[^\W_]+(?:['’.&+-][^\W_]+)*", name)
    for size in {words, words - 1, words + 1}:
        if 0 < size < len(spoken):
            yield " ".join(spoken[:size]), 0.03 if size == words else 0.06


_MAKER = re.compile(r"^(?:microsoft|ms|google|adobe|mozilla|apple|autodesk) (?=\w)", re.IGNORECASE)  # "Microsoft Word" is called "Word" in the Start menu


def _rest_differs(said: str, name: str) -> bool:
    """Both begin or end alike, and only the other word tells them apart: "Microsoft Word" and "Microsoft To Do", "new tab" and "New chat".
    What they share is no reason to take one for the other."""
    a, b = said.split(), name.split()
    front = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    back = next((i for i, (x, y) in enumerate(zip(a[front:][::-1], b[front:][::-1], strict=False)) if x != y), 0)
    if not front and not back:
        return False
    one, other = (" ".join(w[front : len(w) - back]) for w in (a, b))
    return min(len(one), len(other)) > 1 and alike(one, other) < 0.6


def fit(said: str, thing: Thing) -> float:
    points = _fit(said, thing)
    if points < 0.97 and (bare := _MAKER.sub("", said.strip())) != said.strip() and not _MAKER.match(thing.name) and names.plain(bare) == names.plain(thing.name):
        return 0.98
    return points


def _fit(said: str, thing: Thing) -> float:
    count = len(said.split())
    plain = names.plain(said)
    best = 0.0
    for full in (thing.name, *thing.also):
        forms = list(_short_forms(full, count))
        if thing.kind in ("tab", "window"):  # any word of a title may be used: "the Zerodha tab"
            forms += [(w, 0.08) for w in re.findall(r"[^\W\d_]{5,}", full)[:8]]
        for form, less in forms:
            if names.plain(form) == plain:
                return 1.0 - less
            if len(plain) > 4 and names.plain(form).replace(" ", "") == plain.replace(" ", ""):
                best = max(best, 0.97 - less)  # "login" for "Log in"
            if less in (0.03, 0.06) and plain.startswith(names.plain(form) + " "):
                continue  # only the beginning of its name, and they said something else after it
            points = alike(said, form)
            if points > best + less and points >= 0.5 and _rest_differs(plain, names.plain(form)):
                points = min(points, MAYBE - 0.1)
            if points > best + less:
                best = min(points, 0.98) - less
    if best < 0.9 and 1 < count <= 7 and _same_words(plain, names.plain(thing.name)):
        best = 0.92  # "the invoice for March" for "Invoice March"
    if best < 0.9 and len(plain) > 3 and f" {plain} " in f" {names.plain(thing.name)} ":
        best = max(best, 0.86 if count > 1 or len(names.plain(thing.name).split()) <= 4 else SURE - 0.02)  # "Bookmarks" for "All Bookmarks"; "page" for "Add this page to favorites" is asked
    if best < 0.9 and thing.kind not in ("tab", "window") and names.plain(thing.name) in names.also_called(said):
        best = 0.9  # "preferences" where this program says "Settings"
    return best


_SMALL = frozenset(["the", "a", "an", "my", "of", "for", "from", "in", "on", "to", "with", "and", "this", "that", "please", "it"])


def _same_words(said: str, name: str) -> bool:
    """The same words in another order, or with small words between."""
    words, parts = [w for w in said.split() if w not in _SMALL], [w for w in name.split() if w not in _SMALL]
    if not 2 <= len(parts) <= 5 or len(words) != len(parts):
        return False
    left = list(parts)
    for word in words:
        near = max(left, key=lambda p: alike(word, p))
        if alike(word, near) < 0.84:
            return False
        left.remove(near)
    return True


_THE = re.compile(r"^(?:the|my|this|that|a|an|on|in|one|over|at|to|into)\s+", re.IGNORECASE)


def rank(said: str, things: Iterable[Thing], prefer: Sequence[str] = ()) -> list[tuple[float, Thing]]:
    """The things from the best fitting one down. ``prefer``: kinds that come first when equal."""
    said = said.strip(" .,!?\"'“”")
    forms = {said, _THE.sub("", said)} - {""}
    result = []
    for thing in things:
        points = max((fit(s, thing) for s in forms), default=0.0)
        if points >= MAYBE - 0.05:
            place = prefer.index(thing.kind) if thing.kind in prefer else len(prefer)
            result.append((points - place * 0.004, thing))
    return sorted(result, key=lambda r: -r[0])


# -------------------------------------------------------------- the words of commands

# What recognisers write for the short words commands begin with. Those that sound alike need no entry.
_HEARD = {
    "type": "tight tie tied dive died dye time typed types tai taipei stifi tip pipe hype", "write": "right rite ride wright", "click": "clip clique quick lick kick play clock claude cliff",
    "hide": "height hied hyde heighten", "close": "clothes claws clue claus chlorus plus claude", "open": "over oven oben orban orden upon hope opens often", "pause": "was for what what's photos paws post both",
    "refresh": "replace repress", "delete": "believe", "scroll": "school scrawl crawl stroll scrolls", "search": "such church surge", "play": "nate blay pay plate lay blame", "press": "breast dress",
    "select": "selected", "minimize": "minimum minimise minimized", "maximize": "maximum", "switch": "which witch", "send": "then sent", "paste": "face based taste past waste", "copy": "coffee", "double": "devil trouble", "right": "write light", "go": "goto", "zoom": "soon",
}  # fmt: skip
_OTHER_VERBS = frozenset(["read", "answer", "book", "skip", "list", "check", "mark", "add", "reply", "solve", "look", "call", "tell", "remove"])  # not commands of one step, but words that were meant
_VERB = {heard: verb for verb, words in _HEARD.items() for heard in words.split()}
_VERBS = (
    "open", "close", "click", "type", "write", "search", "scroll", "minimize", "maximize", "switch", "go", "press", "select", "play", "pause", "refresh", "delete", "launch", "start", "erase",
    "send", "zoom", "restore", "message", "copy", "paste", "undo", "double", "turn", "drag", "right", "show", "take", "stop", "find", "make", "choose", "rename", "clear",
)  # fmt: skip
_LAST = {  # the kind of thing at the end of a command, and what is written for it
    "tab": "tan ten 10 then than gamb damp stab tap time jam top tabs dab", "tabs": "jams champs taps", "window": "win no windows", "chat": "chair chats jet chart charts", "page": "pitch base peach",
    "profile": "file", "screen": "strain scream green string strange", "button": "bottom", "video": "radio", "left": "net lift lef", "word": "world", "top": "chalk talk stock",
}  # fmt: skip
_ENDS = {heard: word for word, forms in _LAST.items() for heard in forms.split()}


_LIKE_TYPE = frozenset(["save", "dave", "grave", "tape", "taped", "bye", "by", "tab", "tap", "dab", "buy"])


def _for_people(name: str) -> bool:
    return bool(re.search(r"message|reply|comment", name, re.IGNORECASE))


_WEIGHTY = re.compile(r"\b(?:chats?|conversations?|contacts?|groups?|accounts?|files?|folders?|e?mails?|profiles?|me|everyone|all|every|everything|not|don't|dont|never|both|other)\b")


_DRAFTS = ("erase everything", "clear everything", "remove everything", "erase the message box", "erase the text", "clear the text", "delete everything")
_MESSAGES = ("delete the message", "delete the last message", "delete that message", "send this message", "send the message")
_BACK = ("go back to the same tab", "go back to the previous tab")


def _phrases(world: World) -> list[str]:
    more: tuple[str, ...] = _BACK if world.browser else ()
    if world.focus in ("chat", "text", "search") or world.typed or any(re.match(r"(?:type|write) a message|message\b", t.name, re.IGNORECASE) for t in world.of("field")):
        more = (*more, *_DRAFTS, *_MESSAGES)
    return ["press enter", "press escape", "press tab", "click okay", *instant._KEY_NAMES, *instant._BROWSER_KEYS, *instant._CLICK_HERE, *more]


def _variants(clause: str, world: World) -> Iterator[tuple[str, float]]:
    """The clause, and what may have been said instead, with how unlikely that is."""
    yield clause, 0.0
    words = clause.split()
    first = words[0].lower().strip(",.!?") if words else ""
    if not first:
        return
    if (told := instant.directed(clause)) and told.action == "play":
        return  # songs and singers have names no dictionary knows: "play lofi music" is not "open the music folder"
    begins: list[tuple[str, float]] = [(clause, 0.0)]
    if m := re.match(r"(?:just )?(?:cancel|end|quit) ((?:the |this |that )?(?:browser|window|tab|app|program))\b", clause, re.IGNORECASE):
        yield f"close {m[1]}", 0.25  # likely, but only after a question
    if first in _LIKE_TYPE and 1 < len(words) <= 4 and (world.focus in ("chat", "text", "search") or any(_for_people(t.name) for t in world.of("field"))):
        begins.append((" ".join(["type", *words[1:]]), 0.27))  # "save high" for "type hi": likely, but only after a question
    if (verb := _VERB.get(first)) and len(words) > 1:
        begins.append((" ".join([verb, *words[1:]]), 0.05))
        if verb == "click":  # "clique one", "play compute" for "click on"
            begins.append((" ".join(["click on", *words[2:]]), 0.1))
    if first not in _VERBS and first not in _OTHER_VERBS:
        for count in (1, 2):
            said = " ".join(words[:count])
            if len(words) > count:
                # Any words can be typed, so "type" always fits: a word that people really say is not taken for it without a question.
                begins += [(" ".join([v, *words[count:]]), 0.03 + (1 - p) * 0.4 + (0.2 if v == "type" and _a_word(said, world) else 0)) for v in _VERBS if (p := alike(said, v)) >= 0.76]
        if len(words) > 1 and len(first) > 2 and first != "how":  # the first sound is lost easily: "top the music", "lose the tab"
            begins += [(" ".join([v, *words[1:]]), 0.2 if _a_word(first, world) else 0.12) for v in _VERBS if v != "send" and v.endswith(first) and 0 < len(v) - len(first) <= 2]
    for text, less in begins:
        if less:
            yield text, less
        *front, last = text.split()
        if (end := _ENDS.get(last.lower().strip(".,!?"))) and front:
            yield " ".join([*front, end]), less + 0.07
    low = re.sub(r"[^\w' ]", "", clause.lower()).strip()
    if len(words) <= 7 and not _names_something(low, world):
        for phrase in _phrases(world):
            # "close all tabs" is not "close the tab": words that change everything may not get lost
            if len(phrase) > 5 and phrase != low and (p := alike(low, phrase)) >= (0.76 if len(words) > 1 else 0.85) and set(_WEIGHTY.findall(low)) <= set(_WEIGHTY.findall(phrase)):
                if p < 0.9 and re.search(r"\b(?:here|there|this|that|it)$", phrase):
                    continue  # a name that was misheard is not "here": nothing is done at the pointer on a guess
                if len(words) == len(phrase.split()) and any(a in world.common and len(a) > 3 and alike(a, b) < 0.4 for a, b in zip(low.split(), phrase.split(), strict=False)):
                    continue  # "next month" is not "next tab"
                yield phrase, 0.04 + (1 - p) * 0.7
    for text, less in begins:
        if re.match(r"write\s", text, re.IGNORECASE) and not offline._WRITE.fullmatch(text):
            yield f"type {text[6:]}", less  # not "a letter" or "a poem": these words themselves


def _names_something(low: str, world: World) -> bool:
    """Does the sentence end with the exact name of a window or app? Then it is about that, and was not misheard."""
    words = low.split()
    ends = {" ".join(words[i:]) for i in range(1, len(words))} - {"settings", "text"}
    return any(len(n) > 3 and n in ends for t in world.of("window", "app", "browser") for n in (names.plain(t.name),))


# ------------------------------------------------------------- a command and the world

_OPENS = ("app", "browser", "site", "folder", "profile", "place", "tab", "window", "control")
_FRONT = ("control", "field", "tab", "app", "browser", "site", "place", "profile", "folder")
_GOES = ("tab", "window", "browser", "site", "app", "folder", "place", "profile", "control")
_CLOSES = ("window", "browser", "app", "tab", "site")
_TARGETS: dict[str, tuple[str, tuple[str, ...]]] = {  # command: (its argument that is a name, kinds of things in the order of likelihood)
    "open_app": ("name", _OPENS), "click_name": ("name", _FRONT), "switch_window": ("title", _GOES), "close_app": ("name", _CLOSES), "window": ("name", ("window",)),
    "open_profile": ("name", ("profile",)), "tab": ("name", ("tab", "site")), "type_in": ("field", ("field",)), "turn": ("name", ("control", "folder")),
    "open_tab": ("name", ("site", "browser")), "focus_field": ("name", ("field",)), "clear_field": ("field", ("field",)),
}  # fmt: skip


# "Click Switch to this tab", "open the chat with Kiran": any words may be a name if something here is called that.
_ANY_NAME = re.compile(r"(?P<verb>click|tap|press|hit|select|choose|pick|open|go to|show me|show|play|start)(?: on| at)?\s+(?P<name>.{2,70})", re.IGNORECASE)
_CHAT = re.compile(r"(?:the |my )?(?:chat|conversation|messages?)\s+(?:with|of|from)\s+(?P<who>.+)|(?P<whose>.+?)(?:'s)? (?:chat|conversation)", re.IGNORECASE)


def _by_any_name(clause: str, world: World) -> tuple[str, float, tuple[str, ...]] | None:
    m = _ANY_NAME.fullmatch(clause)
    if not m:
        return None
    said = m["name"]
    if chat := _CHAT.fullmatch(said):
        said = chat["who"] or chat["whose"]
        world = World([t for t in world.things if t.kind in ("control", "word")], world.focus, world.browser)
    opens = m["verb"].lower() in ("open", "go to", "show me", "show", "start")
    text, points, choices = _grounded(Command("open_app" if opens else "click_name", {"name": said}), clause, world, False)
    if chat and points < SURE:
        # People's names are misheard most of all: the ones that are here come first.
        people = rank(said, world.of("word", "control"), ("word",))
        if people and people[0][0] >= (0.66 if people[0][1].kind == "word" else 0.76):
            return f"open {_short(people[0][1].name)} chat on whatsapp", max(0.8, people[0][0]), ()
        return f"open {said} chat on whatsapp", 0.74, ()
    return (text, points, choices) if points >= MAYBE else None


def _only_a_name(clause: str, world: World) -> tuple[str, float, tuple[str, ...]] | None:
    """"Take vegetarian only", "hit me up the full screen": whatever the verb was, the rest is the name of something
    on the screen. Or nothing but that name was said."""
    words = clause.split()
    if len(words) < 2 or re.match(r"(?:do|don'?t|never|not|no|without|why|what|how|who|when|is|are|did|does|can)\b", clause, re.IGNORECASE):
        return None
    here = world.of("control", "tab")
    for start, needed in ((0, 0.95), (1, 0.9), (2, 0.95)):
        rest = _THE.sub("", " ".join(words[start:]))
        if len(names.plain(rest)) >= 5 and (found := rank(rest, here)) and found[0][0] >= needed:
            return f'click "{_short(found[0][1].name)}"', 0.82, ()
    # Only a name, and not heard well: worth a question if it is the name of something here.
    said = _THE.sub("", clause)
    if len(names.plain(said)) >= 9 and len(words) <= 5 and (found := rank(said, world.of("control"))) and found[0][0] >= 0.8:
        return f'click "{_short(found[0][1].name)}"', 0.66, ()
    return None


# ------------------------------------------------ things described by their place or looks

_AIMS = re.compile(
    r"(?:(?P<button>right|double)[ -])?(?P<verb>click|tap|press|hit|push|select|choose|pick|open|use|go to|go into|focus on|put the (?:cursor|mouse) (?:in|on)|tick|check|untick|uncheck)(?: on| in| into| inside| at| over)?\s+(?P<name>.{4,120})", re.IGNORECASE)
_FILLS = re.compile(r"(?:type|write|enter|put|insert|fill(?: in)?|key in|add|set)\s+", re.IGNORECASE)


def fits(said: str, thing: sight.Spotted) -> float:
    return fit(said, Thing(thing.name, "control", (thing.near,) if thing.near else ()))


def _is_a_name(said: str, world: World) -> bool:
    """Something here is called exactly that, like a link "Top left"."""
    plain = {names.plain(said), names.plain(_THE.sub("", said))}
    return any(names.plain(t.name) in plain for t in world.of("control", "tab", "field"))


def _by_place(clause: str, world: World, blind: bool) -> Reading | None:
    """"Click the button next to Cancel", "type hello in the second box"."""
    if (m := _FILLS.match(clause)) and (into := sight.words_and_place(clause[m.end() :])) or (into := sight.words_and_place(clause, begun=False)):
        text, name, verb, button = *into, "type", ""
    elif m := _AIMS.fullmatch(clause):
        text, name, verb, button = "", m["name"], m["verb"].lower(), (m["button"] or "").lower()
    elif m := _ASKS_WHERE.fullmatch(clause):
        text, name, verb, button = "", m["a"] or m["b"] or m["c"], "where", ""
    elif re.match(r"(?:the|that|this) \w+ ?", clause, re.IGNORECASE) and len(clause.split()) <= 9:  # "now the purple one"
        text, name, verb, button = "", clause, "click", ""
    else:
        return None
    where = sight.described(name)
    if where is None or _is_a_name(name, world):
        return None
    found = sight.choose(where, world.spots, world.area, fits)
    if not found and not blind:
        return None
    points = 0.95 if found and not where.colour else 0.8
    name = re.sub(r"^(?:the|my|this|that)\s+", "", name.replace('"', "").strip(" .,!?"), flags=re.IGNORECASE)
    if len(found) == 1 and not where.colour and (real := found[0].name or found[0].near) and len(real) <= 70 and sum(names.plain(t.name or t.near) == names.plain(real) for t in world.spots if t.kind != "text") == 1:
        name = _short(real)
    if verb == "type":
        text = _for_field(text, name, world)
        return Reading(f'type "{text}" in the "{name}" field', points - _strange(text, world))
    if verb == "where":
        return Reading(f'where is "{name}"', points)
    if verb in ("tick", "check", "untick", "uncheck") and len(found) == 1 and found[0].kind == "checkbox" and (found[0].name or found[0].near):
        return Reading(f'turn {"off" if verb.startswith("un") else "on"} "{name}"', points)
    return Reading(f'{button + " " if button else ""}click "{name}"', points)


# ------------------------------------------------------- what is to happen to a window

_NAME = r"(?:the |my |this |that )?(?P<n>[^\"]{2,50}?)"
_NOW = r"(?: (?:now|completely|for me|please|right now|quickly))*"
_TO_WINDOWS = (
    ("minimize", re.compile(rf"(?:put|move|send|take|keep|push|get) {_NAME} (?:away|aside|down|out of (?:the|my) way|(?:down )?to the (?:task ?bar|background)|in the (?:task ?bar|background)){_NOW}", re.IGNORECASE)),
    ("minimize", re.compile(rf"(?:put away|hide|put aside|send away) {_NAME}{_NOW}", re.IGNORECASE)),
    ("switch to", re.compile(rf"(?:bring|put|get|pull|take|move|show) (?:me )?(?:up |back )?{_NAME} (?:back )?(?:(?:to|in|on) (?:the )?(?:front|top)|in front|forward|up|back|on (?:the |my )?screen){_NOW}", re.IGNORECASE)),
    ("switch to", re.compile(rf"(?:bring up|bring back|pull up|see|view|show me|look at|work (?:in|on|with)|continue (?:in|with)) {_NAME}{_NOW}", re.IGNORECASE)),
    ("close", re.compile(rf"(?:remove|get rid of|take away|kill|end|stop|exit from|get out of|clear away|dismiss|shut) {_NAME}(?: from (?:the |my )?(?:screen|desktop|task ?bar|display))?{_NOW}", re.IGNORECASE)),
    ("close", re.compile(rf"(?:i|we) (?:don'?t|do not|no longer) need {_NAME}(?: any ?more)?{_NOW}|(?:i'm|i am|we are|we're) (?:done|finished) with (?:the |my )?(?P<n2>[^\"]{{2,50}}?)(?:,? (?:and |so |please |just )*(?:close|quit|exit|shut|remove) (?:it|that|this))?{_NOW}", re.IGNORECASE)),
)  # fmt: skip
_AS_WINDOW = re.compile(r"\s+(?:windows?|app|application|program|browser|software)$", re.IGNORECASE)


def _to_a_window(clause: str, world: World) -> Reading | None:
    """"Remove the VS Code", "put Chrome away", "bring Notepad to the front": other words for closing, minimizing and
    switching, if such a window is really open. Closing is always asked first, because "remove" may mean something else."""
    for what, pattern in _TO_WINDOWS:
        m = pattern.fullmatch(clause)
        if not m:
            continue
        said = m["n"] or m.groupdict().get("n2") or ""
        if what == "close" and (this := re.fullmatch(r"(?:this|that|the|current)? ?(tab|window|page)", said, re.IGNORECASE)):
            return Reading(f"close this {'tab' if this[1].lower() != 'window' and world.browser else 'window'}", SURE - 0.01)
        bare = _AS_WINDOW.sub("", said)
        if names.plain(said) in ("browser", "web browser", "internet"):
            if world.browser or any(t.kind == "window" and apps.browser_key(t.name) for t in world.things):
                return Reading({"close": "close the browser", "minimize": "minimize the browser", "switch to": "go to the browser"}[what], SURE - 0.01 if what == "close" else 0.93)
            continue
        found = rank(bare, world.of("window"))
        programs = [r for r in rank(bare, world.of("app", "browser")) if r[0] >= 0.84]
        if (not found or found[0][0] < 0.84) and programs:  # "VS Code" is the window of Visual Studio Code
            found = [(min(programs[0][0], p), t) for p, t in rank(programs[0][1].name, world.of("window"))]
        if (not found or found[0][0] < 0.84) and what == "close" and programs and any(names.plain(bare) == names.plain(n) for n in (programs[0][1].name, *programs[0][1].also) if n.lower() != "files"):
            return Reading(f'close "{_short(programs[0][1].name)}"', 0.93)  # it is not open, and that is the answer
        if not found or found[0][0] < 0.84:
            continue
        if what == "close" and bare == said and not programs:
            continue  # "remove the invoice": a word in a title is no program
        name = _short(found[0][1].name)
        if what == "close":
            return Reading(f'close "{name}"', SURE - 0.01)
        return Reading(f'{what} "{name}"', min(0.95, found[0][0]))
    return None


_CALLED = re.compile(r"(?:go (?:in|inside|into|in to)|get (?:in|into|inside)|enter(?: into)?|move (?:in|into) ?(?:to)?|open up) (?:the |my )?(?P<a>.+?)(?: here| there| now)*|(?:the |that |this )?(?P<b>.+?) (?:button|link|icon|option|menu)(?: here| there| now| please)*", re.IGNORECASE)


def _called(clause: str, world: World) -> Reading | None:
    """"The Send button please", "go into Settings here"."""
    m = _CALLED.fullmatch(clause)
    if not m or m["b"] and (_VERB.get(clause.split()[0].lower()) or re.match(rf"(?:{'|'.join(_VERBS)}|is|are|what|where|which|why|how|no|not|don'?t|there|a|an)\b", clause, re.IGNORECASE)):
        return None
    found = rank(m["a"] or m["b"], world.of("control", "tab"))
    if not found or found[0][0] < 0.84:
        return None
    others = tuple(f'click "{_short(t.name)}"' for p, t in found[1:3] if found[0][0] - p < CLOSE_CALL and found[0][0] < 0.95 and names.plain(t.name) != names.plain(found[0][1].name))
    return Reading(_say(Command("click_name", {}), found[0][1]), found[0][0], others)


def _announced(text: str, world: World) -> Reading | None:
    """"I'll just minimize the browser": done, if it is about something that is really here. Closing is asked first."""
    rest = talk.announced(text)
    if not rest:
        return None
    reading = _sentence(rest, world)
    commands = instant.parse(reading.text)
    if not commands or reading.score < SURE and not (reading.score >= MAYBE and _closes(commands)):
        return None
    if rest.split()[0].lower() in talk.MOVES and any(c.action not in ("type_in", "window", "switch_window", "tab", "press", "click_name") for c in commands):
        return None
    if any(c.action not in _TARGETS for c in commands) and [c.action for c in instant.parse(rest) or ()] != [c.action for c in commands]:
        return None  # "I'll open a shop" only sounds like "open a tab"
    for c in commands:
        if c.action in _TARGETS and c.action != "type_in" and not any(t for t in rank(str(c.args.get(_TARGETS[c.action][0]) or ""), world.things) if t[0] >= SURE) and names.plain(str(c.args.get(_TARGETS[c.action][0]) or "browser")).removeprefix("the ") not in ("browser", "web browser"):
            return None  # "I'll open a shop": there is no such thing here
    return Reading(reading.text, min(reading.score, SURE - 0.01) if _closes(commands) else min(reading.score, 0.92), reading.choices)


def _closes(commands: Sequence[Command]) -> bool:
    return any(c.action == "close_app" or c.args.get("keys") in ("alt+f4", "ctrl+w", "ctrl+shift+w") for c in commands)


# ------------------------------------------------------------------ the best guess

_FUNCTION = frozenset(
    "a an the my your this that these those it its me i we you u to of for in on at with and or so then now please just can could would will shall may should want need like let us get have has do does did be is are was here there up down out over from by some any "
    "sky guess think believe suppose maybe hey hi ok okay yes no kindly really quickly bit little one thing stuff wanna gonna go going time right also again back into inside window app program button link icon menu page screen tab box field option part section place for".split())
_FAMILIES = (
    ("close", re.compile(r"\b(?:close|quit|exit|kill|shut|get rid|remove|finish(?:ed)?|done with|no longer|not need|don'?t need)\b", re.IGNORECASE)),
    ("minimize", re.compile(r"\b(?:hide|away|aside|minimi[sz]e|task ?bar|out of (?:the|my) way)\b", re.IGNORECASE)),
    ("press", re.compile(r"\b(?:click(?:ing)?|press(?:ing)?|hit|push|tap|touch|select|choose|pick|go(?:ing)?|open(?:ing)?|enter|get|take|start|launch|run|use|try|need|want|load|visit)\b", re.IGNORECASE)),
    ("show", re.compile(r"\b(?:show|see|view|look|watch|front|bring|switch|move|jump|work|continue|read|check|find)\b", re.IGNORECASE)),
)  # fmt: skip
_REFUSES = re.compile(r"\b(?:don'?t|do not|never|not|without|stop|except|instead)\b(?! need)", re.IGNORECASE)


def guess(words: str, world: World) -> tuple[Reading, bool] | None:
    """No rule fits: which thing here is spoken of, and what would one do with it? True if there is hardly a doubt."""
    said = re.findall(r"[\w'&+.-]+", talk.bare_instruction(words))
    if not 1 < len(said) <= 16 or _REFUSES.search(words) or sight.is_a_place(words):
        return None
    best: tuple[float, int, int, Thing] | None = None
    things = world.of("window", "tab", "control", "field", "app", "browser", "site", "folder")
    for size in range(min(5, len(said)), 0, -1):
        for at in range(len(said) - size + 1):
            part = said[at : at + size]
            if all(w.lower() in _FUNCTION for w in part) or part[0].lower() in _FUNCTION or part[-1].lower() in _FUNCTION or len("".join(part)) < 4:
                continue
            if size == 1 and any(pattern.fullmatch(part[0]) for _, pattern in _FAMILIES):
                continue
            exact = [(p, t) for p, t in rank(" ".join(part), things, ("window", "tab", "control")) if p >= 0.9 and (size > 1 or len(names.plain(t.name).split()) <= 2)]
            if exact and (best is None or exact[0][0] + 0.02 * size > best[0] + 0.02 * best[1]):
                best = exact[0][0], size, at, exact[0][1]
    if best is None:
        return None
    _, size, at, thing = best
    rest = [w for i, w in enumerate(said) if not at <= i < at + size]
    around = " ".join(rest)
    family = next((name for name, pattern in _FAMILIES if pattern.search(around)), "")
    name = _short(thing.name)
    if family in ("close", "minimize"):
        if thing.kind not in ("window", "app", "browser"):
            return None
        text = f'{family} "{name}"'
    elif thing.kind == "window":
        text = f'switch to "{name}"'
    elif thing.kind == "tab":
        text = f'go to the "{name}" tab'
    elif thing.kind in ("control", "field"):
        text = f'click "{name}"'
    else:
        text = f"open {name}"
    unknown = [w for w in rest if w.lower() not in _FUNCTION and not any(pattern.search(w) for _, pattern in _FAMILIES)]
    return Reading(text, 0.8 if family else 0.6), bool(family) and family != "close" and not unknown and best[0] >= 0.95


def _short(name: str) -> str:
    """The part of a long name that is enough to find the thing again."""
    name = re.sub(r"[\"“”]", "", name.split("\n")[0]).strip()
    return name if len(name) <= 70 else name[:70].rsplit(" ", 1)[0]


def _say(command: Command, thing: Thing) -> str:
    """The instruction in clear words with the thing's real name."""
    name, action, args = _short(thing.name), command.action, command.args
    if action == "type_in":
        return f'type "{args["text"]}" in the "{name}" field'
    if action == "turn":
        name = re.sub(r" settings$", "", name, flags=re.IGNORECASE) if thing.kind == "folder" else name
        return f'turn {"on" if args.get("on") else "off"} "{name}"'
    if action == "open_tab":
        return f"open {name} in a new tab" + (f" in {args['browser']}" if args.get("browser") else "")
    if action in ("focus_field", "clear_field"):
        return f'go to the "{name}" field' if action == "focus_field" else f'clear {"what you typed in " if args.get("mine") else ""}the "{name}" field'
    if action == "close_app":
        return f'close "{name}"' if thing.kind != "tab" else f'go to the "{name}" tab then close this tab'
    if action == "window":
        return f'{args["do"]} "{name}"'
    if thing.kind in ("control", "field"):
        button = str(args.get("button") or "")
        return f'{button + " " if button else ""}click "{name}"'
    if thing.kind == "tab":
        name = re.sub(r"^\(\d+\+?\)\s*(?=\S)", "", name)  # how many are unread may change before it is clicked
        return f'go to the "{name}" tab'
    if thing.kind == "profile":
        return f"open {name} profile" + (f" in {args['browser']}" if args.get("browser") else "")
    if thing.kind == "window" and action != "open_app":
        return f'switch to "{name}"'
    return f"open {'new ' if args.get('new_window') and thing.kind == 'browser' else ''}{name}"


def _for_field(text: str, field: str, world: World) -> str:
    if re.search(r"\be-?mail\b", field, re.IGNORECASE) and not re.search(r"\b(?:search|body|message|subject)\b", field, re.IGNORECASE):
        from . import letters

        if address := letters.dictated_address(text):
            return address
    if re.search(r"\b(?:search|find|address|url)\b", field, re.IGNORECASE):
        return mend(text, world, search=True)
    return mend(text, World(world.things, "text", False, "", world.common))


def _named_field(text: str, world: World) -> tuple[str, float, tuple[str, ...]] | None:
    """"Type Mysore in the city", "type in the feedback box thank you": the name of a field that is here."""
    fields = world.of("field")
    m = re.fullmatch(r"(?P<text>.+)\s(?:in|into|on|under|for)\s(?:the |my |your |a |an |me )?(?P<field>[^\"]{2,40}?)(?: field| box| bar| column)?", text, re.IGNORECASE | re.DOTALL)
    tries = [(m["text"], m["field"], 0.8)] if m else []
    if m := re.match(r"(?:in|into)\s(?:to )?(?:the |my |your )?", text, re.IGNORECASE):
        words = text[m.end() :].split()
        for count in range(1, min(5, len(words))):
            rest = words[count:]
            boxed = rest[0].lower().strip(",:") in ("field", "box", "bar", "column") and len(rest) > 1
            tries.append((" ".join(rest[1:] if boxed else rest), " ".join(words[:count]), 0.72 if boxed else 0.85))
    best: tuple[str, float, tuple[str, ...]] | None = None
    for what, name, needed in tries:
        if re.fullmatch(r"(?:this|that|it|them|these|those|something)", what.strip(), re.IGNORECASE):
            continue  # "put this in the message" is not the word "this"
        found = rank(name, fields, ("field",))
        if found and found[0][0] >= needed and (best is None or found[0][0] > best[1]):
            what = _for_field(what, found[0][1].name, world)
            best = _say(Command("type_in", {"field": name, "text": what}), found[0][1]), min(0.97, found[0][0]) - _strange(what, world), ()
    return best


_TYPES = r"(?:type|write|put|enter|add|insert|fill in|(?<=just )(?:right|rite|ride)|(?<=and )(?:thanks?|tie|tight|time|typed|types|tape|right))"  # and what is written for them, after "just" and "and"
_INTO_A_FIELD = re.compile(
    r"(?:(?:and|now|then|okay|ok|so|please|just|next)[, ]+)*(?:(?:go|come|move)(?: and)? (?=click|tap|press)|(?:go|come|move) (?:to|in|into|on|over) |(?:and|any|an|the) (?=(?:the |my )?(?:message|subject|body)\b)|(?=in|on|under|inside|click|tap|press))"
    r"(?:(?:click|tap|press|select)(?: (?:on|over|in|into|inside|at|to))*|in|into|on|under|inside)?\s*(?:the |my |your |this |that |a )?(?P<field>[\w'’@-]+(?: [\w'’@-]+){0,4}?)"
    r"(?: (?:field|box|bar|column|section|line|area|part|input|text box))?[, ]+(?:(?:and|then|please|just|simply|now|also|can you|could you|you can|you|only)[, ]+)*"
    rf"{_TYPES}(?: down| in)?[:,]? (?P<text>.+)", re.IGNORECASE | re.DOTALL)
_TO_HEARD = r"(?:to|two|too|2|tool|tube|tune|toe|do)"  # the shortest name a box can have
_TO_BEHIND = re.compile(rf"(?:(?:and|now|then|also|please|just)[, ]+)*(?:add|put|type|write|enter|insert) (?P<text>\S+(?: \S+){{0,6}}?)(?: also| too)? (?:in|into|to|on) (?:the |a )?{_TO_HEARD}(?: (?:field|box|line|section))?", re.IGNORECASE)
_ADDRESS_LAST = re.compile(rf"(?P<lead>(?:[\w'’]+[, ]+){{0,5}}?){_TYPES} (?P<text>.+)", re.IGNORECASE | re.DOTALL)
_SAME_FIELD = {"message": ("message body", "body", "text"), "body": ("message body",), "mail": ("message body",), "email": ("email address", "message body"), "text": ("message body",), "search": ("search mail",),
               "to": ("to recipients", "recipients"), "two": ("to recipients", "recipients"), "too": ("to recipients", "recipients"), "2": ("to recipients", "recipients")}  # fmt: skip


def a_draft(world: World) -> bool:
    """Is an email open that is being written?"""
    boxes = [names.plain(t.name) for t in world.of("field")]
    return any(re.match(r"(?:add a )?subject\b", b) for b in boxes) and any(re.search(r"\bto\b|recipient|message|body", b) for b in boxes)


_IN_THE_TO = re.compile(rf"(?:(?:and|now|then|okay|so)[, ]+)*(?:in|on|into) (?:the |a )?{_TO_HEARD}(?: (?:field|box|line|section))?[, ]+(?:(?:please|just)[, ]+)*{_TYPES} (?P<text>.+)", re.IGNORECASE)
_CLOSE_THIS = re.compile(r"(?:please |now |just )*(?P<verb>close|save|discard) (?:this|the|my) (?P<what>\w+)", re.IGNORECASE)


def names_a_box(text: str) -> bool:
    """May this sentence be about a box that is on the screen? Then it is worth a look before anything else is thought of."""
    whole = " ".join(text.split())
    t = instant._clean(whole)
    return bool(_INTO_A_FIELD.fullmatch(whole) or _CHANGE_FIELD.fullmatch(whole) or _TO_BEHIND.fullmatch(t) or _IN_THE_TO.fullmatch(t)
                or (m := _CLOSE_THIS.fullmatch(t)) and m["what"].lower() not in _CLOSED_BY_NAME or re.search(r"@|\bat\b.*(?:\.|\bdot\b)", t) and _ADDRESS_LAST.fullmatch(t))


def in_a_draft(heard: Sequence[str], world: World) -> Reading | None:
    """What is said while an email is being written, as far as it is certain: who gets it, and closing it. The small word "to" is heard as "two", "tool" or "tube"."""
    from . import letters

    if not a_draft(world):
        return None
    def to(who: str) -> Reading:
        who = re.sub(r"^(?:(?:uh|um|er)[, ]+)*(?:(?:it )?to\s+)?", "", who.strip(" ."), flags=re.IGNORECASE)
        return Reading(f'type "{letters.dictated_address(who) or who}" in the "To" field', 0.97)

    for text in heard:
        t = instant._clean(" ".join(text.split()))
        if m := _TO_BEHIND.fullmatch(t):
            return to(m["text"])
        if m := _IN_THE_TO.fullmatch(t):
            return to(m["text"])
        if m := _CLOSE_THIS.fullmatch(t):
            if m["what"].lower() not in _CLOSED_BY_NAME and alike(m["what"], "draft") >= 0.6:
                return Reading(f"{m['verb'].lower()} this draft", 0.9)
    for text in heard:  # an address is typed: only one line of an email takes it, whatever became of the words before
        t = instant._clean(" ".join(text.split()))
        if (m := _ADDRESS_LAST.fullmatch(t)) and not re.search(r"\b(?:subject|body|message|mail|search|name|cc|bcc|address bar|box|field)\b", m["lead"], re.IGNORECASE) and len(m["text"].split()) <= 7:
            if (address := letters.dictated_address(m["text"])) and re.search(r"@|\bat\b", m["text"]):
                return Reading(f'type "{address}" in the "To" field', 0.95 if m["lead"] else 0.9) if m["lead"] else None
    return None


_CLOSED_BY_NAME = frozenset("tab tabs window page chat browser app program email mail message menu box file folder document video dialog popup panel".split())


def into_a_field(text: str, world: World) -> Reading | None:
    """"In the To just type …", "now in the message write …", "click over the subject and type …": a box that is on the screen, and the words for it."""
    m = _INTO_A_FIELD.fullmatch(" ".join(text.split()).strip(" "))
    if m is None or "terminal" in m["field"].lower() or instant._WRITE_IT_THERE.fullmatch(instant._clean(text)):
        return None
    said = re.sub(r" (?:field|box|bar|column|section|line|area|part|input|text)$", "", m["field"].lower())
    if instant._field_name(said) == "To" and not any(re.match(r"(?:to|recipients?)\b", names.plain(t.name)) for t in world.of("field")):
        return None  # the line is closed up just now: no other box is meant
    fields = world.of("field")
    exact = next((t for name in (said, *_SAME_FIELD.get(said, ())) for t in fields if names.plain(t.name) == name), None)
    found = [(1.0, exact)] if exact else rank(said, fields, ("field",)) if len(said) > 2 else []
    if not found or found[0][0] < 0.85 or len(found) > 1 and found[0][0] - found[1][0] < 0.03 and names.plain(found[0][1].name) != names.plain(found[1][1].name):
        return None
    words = re.sub(r"^(?:(?:uh|um|er)[, ]+)+", "", m["text"].strip(), flags=re.IGNORECASE)
    words = re.sub(r"^eye (?=(?:will|am|have|can|could|would|was|want|need|think|hope|ll|m|ve)\b)", "I ", words, flags=re.IGNORECASE)
    words = words.rstrip(" ,")
    if words.endswith(".") and not re.search(r"[.!?]", words[:-1]):
        words = words[:-1]  # the recogniser's mark behind one sentence, not the user's
    if _ENDS_WITH_AN_ORDER.search(words):
        return None  # "… and then click send": more than one thing
    return Reading(_say(Command("type_in", {"field": said, "text": _for_field(words, found[0][1].name, world)}), found[0][1]), 0.97)


def best_words(found: Sequence[Reading], common: frozenset[str]) -> Reading | None:
    """Each recogniser's words for the same box: which of them were said? "river side" and "Riverside" are Riverside, "Lexon" loses against words that exist."""
    if not found:
        return None
    parts = [(r, m) for r in found if (m := _WORDS_IN.fullmatch(r.text))]
    if len(parts) < 2 or parts[0][0] is not found[0] or any((m[1], m["rest"]) != (parts[0][1][1], parts[0][1]["rest"]) for _, m in parts):
        return found[0]

    def points(m: re.Match[str]) -> tuple[int, int]:
        words = re.findall(r"[\w'’@.+-]+", m["text"])
        return -sum(w.lower().strip(".") not in common and not w[:1].isupper() and not w[:1].isdigit() and "@" not in w for w in words), -sum(bool(re.fullmatch(r"(?:[A-Z]\.)+|[a-hj-z]", w)) for w in words)

    joined = {"".join(names.plain(m["text"]).split()) for _, m in parts}
    if len(joined) == 1:
        return min(parts, key=lambda p: (len(p[1]["text"].split()), sum(c.isupper() for c in p[1]["text"]) == 0))[0]
    return max(parts, key=lambda p: points(p[1]))[0]


_WORDS_IN = re.compile(r'(type|write|choose) "(?P<text>.+)" (?P<rest>(?:in|over) the "[^"]+" (?:field|list))', re.DOTALL)
_CHANGE_FIELD = re.compile(r"(?:(?:and|now|then|okay|ok|so|please|just)[, ]+)*(?:change|set|update|correct)(?: the text (?:in|of))? (?:the |my |this )?(?P<field>[\w'’-]+(?: [\w'’-]+){0,3}?)(?: (?:field|box|line|section))? (?:to|as|into) (?P<text>.+)", re.IGNORECASE | re.DOTALL)


def over_a_field(text: str, world: World) -> Reading | None:
    """"Change the subject to picnic", "set the name to Maple Leaf": a box with exactly this name is here, and gets other words."""
    m = _CHANGE_FIELD.fullmatch(" ".join(text.split()).strip(" ."))
    if m is None or _ENDS_WITH_AN_ORDER.search(m["text"]):
        return None
    said = names.plain(m["field"])
    there = next((t for name in (said, *_SAME_FIELD.get(said, ())) for t in world.of("field") if names.plain(t.name) == name), None)
    return Reading(f'write "{_tidy(m["text"])}" over the "{_short(there.name)}" field', 0.97) if there else None


def the_button(heard: Sequence[str], world: World) -> str:
    """"Save and close it", and a button here is called "Save & close": the whole sentence is its name. "" if there is none, or several."""
    called: dict[str, str] = {}
    for t in world.of("control"):
        called.setdefault(" ".join(w for w in names.plain(t.name.replace("&", " and ")).split() if w != "and"), t.name)
    for text in heard:
        said = re.sub(r"\s+(?:it|this|that|now|please|(?:the |this )?(?:e-?mail|draft|page|form|file))$", "", names.plain(instant._clean(text)))
        words = [w for w in said.split() if w != "and"]
        if len(words) > 1 and "and" in said.split() and (name := called.get(" ".join(words))):
            return f'click "{_short(name)}"'
    return ""


_ENDS_WITH_AN_ORDER = re.compile(r"(?:,|\.| and| then) (?:then )?(?:press|hit|click|tap|send it|(?:in|on|under) (?:the |my )?[\w ]{2,20} (?:just |please )?(?:type|write|put|enter|add))\b", re.IGNORECASE)


def _grounded(command: Command, clause: str, world: World, blind: bool) -> tuple[str, float, tuple[str, ...]]:
    """The command with the real name in it, how well it fits, and what else it could mean."""
    args = command.args
    if command.action == "type" and (into := _named_field(str(args["text"]), world)):
        return into
    if command.action == "type":
        text = mend(str(args["text"]), world)
        return f"type {text}", 0.94 - _strange(text, world), ()
    if command.action == "web_search":
        said = str(args["query"])
        meant = mend(said, world, search=True)
        return clause.replace(said, meant) if said in clause else clause, 0.93 - _strange(meant, world), ()
    if command.action == "click_nth" and (m := _ANY_NAME.fullmatch(clause)) and (exact := rank(m["name"], world.of("control", "tab"))) and exact[0][0] >= 0.95:
        return f'click "{_short(exact[0][1].name)}"', exact[0][0], ()  # it is called "First class"
    if command.action in ("click_name", "open_app", "focus_field") and sight.is_a_place(str(args.get("name") or "")) and not _is_a_name(str(args["name"]), world):
        return clause, 0.78 if blind else 0.35, ()
    if command.action == "play" and args.get("what"):
        return clause, 0.97 - _strange(str(args["what"]) + " " + clause, world), ()
    if command.action == "scroll" and args.get("where") and not re.search(r"\b(?:up|down|left|right|top|bottom|end|beginning|start|more|further|lower|higher)\b", clause, re.IGNORECASE):
        return clause, 0.85, ()  # "scroll icon": the direction was not heard, and the other recogniser may have it
    if command.action == "remove_person":
        return clause, 0.95, ()
    if command.action not in _TARGETS:
        return clause, 0.9 if command.action in ("message", "email", "research") else 1.0, ()
    key, kinds = _TARGETS[command.action]
    said = str(args.get(key) or "")
    if not said:
        return clause, 1.0, ()
    if said.lower() in ("browser", "web browser", "the browser", "this browser", "my browser", "the window in front"):
        return clause, 1.0, ()
    if command.action == "type_in" and said in ("To", "Cc", "Bcc") and any(re.search(r"\bsubject\b", t.name, re.IGNORECASE) for t in world.of("field")):
        return clause, 0.97, ()  # the line of a draft that is open; it may be closed up just now, and then it is no field
    if command.action == "type_in":
        command = Command("type_in", args := {**args, "text": _for_field(str(args["text"]), said, world)})
    if args.get("button"):
        kinds = ("control",)
    if command.action in ("window", "close_app", "switch_window"):
        said = _AS_WINDOW.sub("", said) or said  # "the Notepad window" is Notepad
    found = rank(said, world.of(*kinds), kinds)
    if command.action in ("window", "close_app") and world.front and found:
        # The window in front is the likeliest one: "minimize the claw" while Claude is in front.
        points, name = max((fit(said, Thing(n, "window")), n) for n in world.front)
        if points >= MAYBE and points > found[0][0] - 0.15:
            front = Thing(world.front[0] if names.plain(name) == names.plain(world.front[0]) else name, "window")
            found = [(max(points, found[0][0]) if points >= SURE else points, front), *(f for f in found if f[0] > points + 0.08)]
    if command.action == "click_name":  # what is clicked is on the screen; anything else only if it was said clearly
        seen = [f for f in found if f[1].kind in ("control", "field", "tab")]
        found = seen if seen and seen[0][0] >= max(MAYBE, found[0][0] - 0.2) else [f for f in found if f in seen or f[0] >= SURE + 0.06 and not args.get("kind")]  # "the download button" is not the folder Downloads
        if world.loading and found and found[0][1].kind not in ("control", "field", "tab") and found[0][0] < 1.0:
            found = [(min(p, SURE - 0.01), t) for p, t in found]  # it may be on the page that is still coming: ask
    if command.action == "type_in" and len(found) > 1 and not re.search(r"address|url", said, re.IGNORECASE):
        found = [f for f in found if not re.match(r"address and search", f[1].name, re.IGNORECASE)] or found  # the page's own box first
    if command.action == "click_name" and args.get("kind") == "tab" and (tabs := rank(f"{said} tab", world.of("tab"))) and tabs[0][0] >= 0.95:
        found = tabs  # "the new tab": it is called "New Tab"
    elif command.action == "click_name" and args.get("kind") == "tab" and said.lower() == "new" and world.browser:
        return "open a new tab", 0.96, ()  # none is open: that is what they want
    if command.action == "tab" and any(t.kind == "tab" and p > 0.8 for p, t in found):
        found = [f for f in found if f[1].kind == "tab"]
    if args.get("button") and said.lower() in ("file", "folder", "page", "link", "image", "picture", "text", "it", "here", "there", "item", "video", "screen"):
        return f"{args['button']} click", 0.95, ()  # "this file": the one under the pointer
    if not found or found[0][0] < MAYBE:
        return clause, 0.78 if blind else 0.35, ()  # after "open ..." the screen is another one: looked up then
    points, thing = found[0]
    if thing.kind == "app" and points < (0.95 if world.menu else APP_SURE):  # while a menu is open its entries are meant
        points = min(points, SURE - 0.01)
    if thing.kind in ("site", "folder") and points < APP_SURE and command.action != "turn" and all(w in world.common for w in names.plain(said).split()):
        points = min(points, SURE - 0.01)  # real words that are not on the screen, "this week", only sound a little like Facebook: ask
    if blind and points < SURE:
        return clause, 0.76, ()
    if command.action == "type_in":
        points -= _strange(str(args["text"]), world)
    if thing.also and sum(names.plain(t.name) == names.plain(thing.name) for _, t in found) > 1:
        thing = next((Thing(full, thing.kind) for full in thing.also if fit(said, Thing(full, thing.kind)) > fit(said, Thing(thing.name, thing.kind)) + 0.02), thing)
    others = [t for p, t in found[1:6] if points - p < CLOSE_CALL and points < 0.95 and names.plain(t.name) != names.plain(thing.name) and alike(t.name, thing.name) < 0.9]
    if command.action == "close_app" and points < 0.9 and not others:
        points = min(points, SURE - 0.01)  # closing the wrong thing hurts: ask when it was not heard clearly
    return _say(command, thing), points, tuple(_say(command, t) for t in others[:2])


def refit(command: Command, world: World) -> Reading | None:
    """A single command measured against the screen as it is now."""
    text, points, choices = _grounded(command, "", world, False)
    return Reading(text, points, choices) if text else None


# ------------------------------------------------------------------------ typed text


def _tidy(text: str) -> str:
    text = text.strip()
    if text.count('"') % 2:
        text = text.replace('"', "").strip()
    if len(text) > 1 and text[0] in "\"'“‘" and (text[-1] in "\"'”’" or text[-2:-1] in "\"'”’"):
        text = text.strip("\"'“”‘’ ") if text[-1] in "\"'”’" else text[1:-2] + text[-1]
    return text


def _strange(text: str, world: World) -> float:
    letters = len(re.findall(r"(?<![\w'’])[b-hj-zB-HJ-Z](?![\w'’])", text)) if " " in text.strip() else 0  # "window c please"
    return min(0.2, _unknown(text, world) + 0.1 * letters)


def _unknown(text: str, world: World) -> float:
    """Words that do not exist speak against a reading: the other recogniser may have heard real ones."""
    if not world.common and not spelling.available():
        return 0.0
    known = {w for t in world.of("site", "app", "browser", "word", "profile", "field", "control") for w in names.plain(t.name).split()}
    words = [w for w in re.findall(r"[^\W\d_]{3,}", text.lower())]
    return min(0.2, 0.1 * sum(not _a_word(w, world) and w not in known for w in words))


def _own_names(world: World) -> list[str]:
    """The words on the screen that no dictionary has: names of people, places and products."""
    found = {w: None for t in world.of("control", "field", "tab") for w in re.findall(r"[^\W\d_]{5,}", t.name)[:8]}
    return [w for w in found if not _a_word(w, world)]


def _joined(heard: Sequence[str], world: World) -> list[str]:
    """One recogniser got the name and the other the rest: "Type you be in the from box" and "Type Udupi in the different barks"."""
    result = []
    for a in heard:
        for b in heard:
            if a is b or here(b, world) <= here(a, world):
                continue
            one, two = a.split(), b.split()
            new = list(one)
            for what, i, j, k, m in reversed(difflib.SequenceMatcher(None, [names.plain(w) for w in one], [names.plain(w) for w in two], autojunk=False).get_opcodes()):
                if what == "replace" and here(" ".join(two[k:m]), world) and j - i <= 4:
                    # Only the name itself goes over, to where it sounds most alike.
                    name = max((" ".join(two[x:y]) for x in range(k, m) for y in range(x + 1, m + 1)), key=lambda n: (here(n, world), -len(n)))
                    spots = [(x, y) for x in range(i, j) for y in range(x + 1, j + 1)]
                    x, y = max(spots, key=lambda s: alike("".join(one[s[0] : s[1]]), name))
                    if alike("".join(one[x:y]), name) >= 0.5:
                        new[x:y] = [name]
            if new != one:
                result.append(" ".join(new))
    return result


def here(text: str, world: World) -> int:
    """How many names from the screen are in this? The reading that has them was heard better: nobody hears "Udupi" by chance."""
    plain = names.plain(text)
    said = set(plain.split())
    whole = {names.plain(f) for t in world.of("control", "field", "tab") for f, _ in _short_forms(t.name, 2) if 2 <= len(f.split()) <= 4 and len(f) >= 8}
    return sum(names.plain(n) in said for n in _own_names(world)) + sum(f" {n} " in f" {plain} " for n in whole)


def job(heard: Sequence[str], world: World) -> str:
    """The better reading of a longer task, with the names on the screen put right in it."""
    plain = World(world.things, "text", False, "", world.common)
    ways = list(dict.fromkeys(mend(h, plain) for h in (*heard, *_joined(heard, world))))
    return max(ways, key=lambda h: here(h, world) - 6 * _unknown(h, world) - 0.1 * ways.index(h))


def _a_word(word: str, world: World) -> bool:
    return word.lower().replace("’", "'") in world.common or spelling.available() and spelling.known(word)


def mend(text: str, world: World, search: bool = False) -> str:
    """Text to be typed, with names that were misheard put right. Ordinary words are left alone, except
    where only a name makes sense: "what's up" in the address bar is WhatsApp, in a chat it is a greeting."""
    text = _tidy(text)
    bare = text.strip(" .?!")
    known = [t for t in world.of("site", "app", "browser", "word", "profile")]
    in_bar = search or world.focus in ("address", "search") or (world.browser and not world.focus)
    if in_bar and len(bare.split()) <= 3:
        found = rank(bare, known, ("site", "word", "browser", "app"))
        if found and found[0][0] >= (0.86 if search else 0.78) and (names.plain(found[0][1].name) == names.plain(bare) or not (search and _unknown(bare, world) == 0)):
            return found[0][1].name  # "photos" are photos, and not Google Photos
        if " " in bare and _unknown(bare, world) > 0 and (found := rank(bare, world.of("control"), ())) and found[0][0] >= 0.86:
            return _short(found[0][1].name)  # looked for in a list that is on the screen
    if in_bar:
        text = bare
    if not search and world.focus != "address" and bare.lower() in ("high", "hie", "hy", "hai", "height") and any(_for_people(t.name) for t in world.of("field")):
        return "hi"  # the greeting, to somebody one can write to
    if not world.common:
        return text

    here = _own_names(world)

    def one(match: re.Match[str]) -> str:
        word = match[0]
        if len(word) < 4 or _a_word(word, world) or any(names.plain(word) == names.plain(t.name) for t in known):
            return word
        found = [f for f in rank(word, known, ("word", "site")) if f[0] >= 0.78]
        if found and " " not in found[0][1].name:
            return found[0][1].name
        near = max(here, key=lambda n: alike(word, n), default="") if len(word) > 4 else ""
        return near if near and alike(word, near) >= 0.86 else word

    return re.sub(r"[^\W\d_]+(?:['’][^\W\d_]+)?", one, text)


# -------------------------------------------------------------------------- sentences

_JOINT = re.compile(r"\s*[.;,?!]\s+(?:and\s+)?(?:then\s+)?(?:after that\s+)?|\s+(?:and|end|an)\s+(?:then\s+|after that\s+)?|\s+then\s+", re.IGNORECASE)
_CHANGES_SCREEN = ("open_app", "open_url", "switch_window", "tab", "open_profile", "open_folder", "click_name", "web_search", "click_nth", "open_result", "open_row")


_WHERE = re.compile(r"\W*(?:(?:ok|okay|now|so|then|and|please|uh|um)\W+)*(?:in|into|on|under|inside|with)\s+(?:(?:the|my|a|this|that)\s+)?(?:(?!and\b)[\w'-]+\s*){1,4}", re.IGNORECASE)


def _clauses(text: str) -> list[str]:
    """Cut before every word that starts an action: "search salt and pepper" is one, "... and press enter" are two."""
    if instant._WRITE_IT_THERE.fullmatch(instant._clean(text)):
        return [text.strip()]  # first the words, then "please write it there"
    parts, last = [], 0
    marks = list(_JOINT.finditer(text))
    dictated = re.match(r"\W*(?:\w+\W+){0,3}?(?P<verb>type|write|message|tell(?! (?:me|us)\b)|send|mail|email|e-mail|text|say)\b", text, re.IGNORECASE)
    # Its own words may contain anything; only a clear command ends them.
    of_text = r"(?:press|hit|click|send it|open|close|search|scroll|go)\b"
    of_order = rf"(?:{'|'.join(_VERBS)}|tell|read|summari[sz]e|research|email|mail|put|save|unmute|mute|increase|decrease|reduce|visit|right-click|double-click)\b"
    for mark in marks:
        rest = text[mark.end() :]
        ends = of_text if dictated and mark.end() > dictated.start("verb") else of_order  # "open Word and type meeting notes": the text begins behind "type"
        if _WHERE.fullmatch(text[last : mark.start()]):
            continue  # "in the subject, please write ...": one thing
        while (shorter := instant._POLITE.sub("", rest)) != rest:
            rest = shorter
        if not dictated and talk.clearly(rest) and instant.parse(text[last : mark.start()]) is not None:  # "open the calculator, what is my name?"
            parts.append(text[last : mark.start()])
            last = mark.end()
            continue
        begin = rest.split(" ", 1)[0].lower().strip(",.!?")
        if re.match(ends, rest, re.IGNORECASE) or (_VERB.get(begin) in ("type", "click", "open", "close") and " " in rest and "type" not in ends[:12]):
            parts.append(text[last : mark.start()])
            last = mark.end()
    parts.append(text[last:])
    return [p.strip() for p in parts if p.strip() and not instant._FILLER.fullmatch(p)]


_PUT = re.compile(r"(?:enter|put|insert|fill(?: in)?|key in|write|add|set|tight|dive|dyke|dike)\s+", re.IGNORECASE)


_UNITS = {w: i for i, w in enumerate(["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"])}
_YEAR = re.compile(rf"\b(?:twenty )?two thousand(?: and)? (?P<n>{'|'.join(list(_UNITS)[1:])})\b", re.IGNORECASE)


def _years(text: str) -> str:
    """"Two thousand six" for the 2006 in a name."""
    return _YEAR.sub(lambda m: str(2000 + _UNITS[m["n"].lower()]), text)


def _hurts(command: Command) -> bool:
    """Sending, deleting and closing are not done because something sounded a little like it."""
    if command.action == "close_app" and str(command.args.get("name")).lower() not in ("", "browser"):
        return True
    return command.action in ("send", "clear_draft", "clear_field", "cancel_draft", "take_back", "delete_what", "delete_message", "message", "email", "redraft") or command.args.get("all_tabs") is True or command.args.get("keys") in ("enter", "delete", "shift+delete", "alt+f4", "ctrl+w", "ctrl+enter", "win+l")


_CHOOSING = re.compile(r"(?:open|click|tap|press|select|choose|pick|hit|go to)(?: on| at)?\s+(?:the )?(?P<name>.+)", re.IGNORECASE)


# "Go to the previous question" where the button is only called "Previous". Tabs, windows and songs have keys of their own.
_STEP = re.compile(r"(?:(?:go|move|jump)(?: back| on)? to|show(?: me)?|open|click(?: on)?|press|take me to) (?:the )?(next|previous)(?: (?!tab|window|song|track|chat|video)\w+)?", re.IGNORECASE)
_CLICK_IT = re.compile(r"(?P<about>.{4,120}?)[\s.,;]+(?:(?:and|so|then|please|just|now) )*(?:click|select|choose|press|tick|mark|pick|take|tap)(?: on)? (?:it|that|that one|this one)", re.IGNORECASE)


def _click_it(text: str, world: World) -> Reading | None:
    """"The answer is unique index, click it": what was named just before is meant, if it is here once."""
    m = _CLICK_IT.fullmatch(text.strip(" .!?"))
    if not m or _REFUSES.search(m["about"]):
        return None
    about = f" {names.plain(m['about'])} "
    found = {names.plain(t.name): t for t in world.of("control") if len(names.plain(t.name)) >= 3 and f" {names.plain(t.name)} " in about}
    longest = [t for n, t in found.items() if not any(n != o and n in o for o in found)]
    return Reading(f'click "{_short(longest[0].name)}"', 0.93) if len(longest) == 1 else None


def _then_choose(text: str, world: World) -> Reading | None:
    """"The second one is right, choose foreign key": a reason first, then a clear instruction about something that is here."""
    m = re.fullmatch(r"(?P<why>.{6,120}?)[\s,.;]+(?:(?:and|so|then|please|just|now) )*(?P<do>(?:click|select|choose|press|tick|mark|pick|tap)(?: on)? .{3,70}?)", text.strip(" .!?"), re.IGNORECASE)
    if not m or _REFUSES.search(m["why"]) or _acts_itself(m["why"]):
        return None
    entry = _ANY_NAME.fullmatch(m["do"])
    found = rank(entry["name"], world.of("control")) if entry else []
    return Reading(f'click "{_short(found[0][1].name)}"', 0.9) if found and found[0][0] >= 0.95 and (len(found) == 1 or found[1][0] < 0.95) else None


def _acts_itself(text: str) -> bool:
    """An instruction of its own, not only a reason: then nothing of it may get lost."""
    first = text.split()[0].lower().strip(",.!?")
    return first in _VERBS or first in _OTHER_VERBS or first in _VERB or instant.parse(text) is not None or talk.is_talk(text) and "?" in text


def _named_exactly(clause: str, world: World) -> Reading | None:
    """"Skip the ad" while there is a button "Skip ad": the whole sentence is its name, apart from the small words."""
    said = [w for w in names.plain(clause).split() if w not in _SMALL]
    if len(said) < 2:
        return None
    same = {names.plain(t.name): t for t in world.of("control") if [w for w in names.plain(t.name).split() if w not in _SMALL] == said}
    return Reading(f'click "{_short(next(iter(same.values())).name)}"', 0.97) if len(same) == 1 else None


def _in_menu(clause: str, world: World) -> Reading | None:
    """An entry of the menu that is open. Its name may begin with a verb: "Open Recent", "Close Window"."""
    entries = [Thing(name, "control", (m["name"],) if (m := _CHOOSING.fullmatch(name)) else ()) for name in world.menu]
    m = _CHOOSING.fullmatch(clause)
    if not entries or len(clause.split()) > 7:
        return None
    found = max((r for said in {clause, *([m["name"]] if m else ())} for r in rank(said, entries)[:1]), key=lambda r: r[0], default=None)
    if found is None or found[0] < (SURE if m else 0.9):
        return None
    others = [t for p, t in rank(clause, entries)[:4] if t != found[1] and found[0] - p < CLOSE_CALL and found[0] < 0.95]
    return Reading(f'click "{_short(found[1].name)}"', found[0], tuple(f'click "{_short(t.name)}"' for t in others[:2]))


_ASKS_WHERE = re.compile(
    r"(?:(?:can you |please )?(?:show me |tell me )?where (?:is|are|'s|can i find|do i find)|where's) (?:the |my )?(?P<a>.+?)(?: button| icon| menu| option| field| link)?"
    r"|(?:can you |please )?(?:show me|tell me) where (?:the |my )?(?P<b>.+?)(?: button| icon| menu| option| field| link)? (?:is|are)|(?:please )?point (?:at|to) (?:the |my )?(?P<c>.+?)(?: button| icon| menu| option| field| link)?", re.IGNORECASE)


def launches(text: str) -> bool:
    """Does this open something from outside the window in front?"""
    return any(c.action in ("open_app", "open_profile", "open_folder") for c in instant.parse(text) or [])


def _understand(clause: str, world: World, blind: bool) -> tuple[Reading, bool]:
    """The best meaning of one clause, and whether the screen is another one after it."""
    clause = instant._clean(clause) if not instant._letter(clause) else clause
    if not blind and (place := _by_place(clause, world, blind)) and place.text.startswith("where"):
        return place, False
    if not blind and (m := _ASKS_WHERE.fullmatch(clause)):  # a question is answered by pointing, never by a click
        found = rank(m["a"] or m["b"] or m["c"], world.of("control", "field", "tab"))
        if found and found[0][0] >= SURE:
            return Reading(f'where is "{_short(found[0][1].name)}"', 0.97), False
        return Reading(clause, 0.85), False
    if not blind and (entry := _in_menu(clause, world)):
        return entry, True
    if not blind and instant._one(clause) is None and (exact := _named_exactly(clause, world)):
        return exact, True
    if not blind and (m := _STEP.fullmatch(clause)) and (step := next((t for t in world.of("control") if re.sub(r"\W+", "", t.name).lower() == m[1].lower()), None)):
        return Reading(f'click "{_short(step.name)}"', 0.95), True
    if place := _by_place(clause, world, blind):
        return place, not place.text.startswith(("type", "where"))
    if not blind and re.match(r"(?:open|show) \w", clause, re.IGNORECASE) and len(same := [t for t in world.of("control") if names.plain(t.name) == names.plain(clause)]) == 1:
        return Reading(f'click "{_short(same[0].name)}"', 0.97), True  # a button that is called "Open Recent", word for word
    if talk.clearly(clause) and instant._one(clause) is None and offline.only_talk(clause):
        return Reading(clause, 0.9 - _unknown(clause, world)), False
    best, changes = Reading(clause, 0.0), False
    for text, less in _variants(clause, world):
        command = instant._one(text)
        if command is None:
            continue
        said, points, choices = _grounded(command, text, world, blind)
        points -= less
        if less and _hurts(command):
            points = min(points, SURE - 0.03)  # only a sound like it: ask, never just do it
        if points > best.score + 1e-6:
            best, changes = Reading(said, points, choices), command.action in _CHANGES_SCREEN
    if best.score < 0.95 and (m := _PUT.match(clause)) and (into := _named_field(clause[m.end() :], world)) and into[1] > best.score:
        best, changes = Reading(*into), False
    if best.score < 0.86 and (m := re.match(r"([a-z]+),? (?=\w)", clause, re.IGNORECASE)) and m[1].lower() not in _VERBS and m[1].lower() not in _OTHER_VERBS and alike(m[1], "type") >= 0.5 \
            and (into := _named_field(clause[m.end() :], world)) and into[1] >= 0.9:
        best, changes = Reading(into[0], 0.86), False  # "that thank you in the message body": only typing goes into a box
    if best.score < 0.95 and (named := _by_any_name(clause, world)) and named[1] > best.score:
        best, changes = Reading(*named), True
    for other in (_to_a_window, _called):
        if best.score < 0.93 and not blind and (meant := other(clause, world)) and meant.score > min(best.score, SURE - 0.02):
            best, changes = meant, True
    if best.score < SURE - 0.02 and (named := _only_a_name(clause, world)):
        best, changes = Reading(*named), True
    if best.score < SURE:
        plan = offline.understand(clause)
        if plan.kind in ("tasks", "reply") and not any(s.kind in ("unknown", "desktop") for s in plan.steps) and (talk.clearly(clause) or not any(s.kind == "talk" for s in plan.steps)):
            # a question or a job for the text model: likely, unless a command fits really well
            asks = plan.kind == "reply" or plan.steps[0].kind in ("groq", "lookup", "talk")
            points = 0.7 if asks and len(clause.split()) < 4 else 0.85
            if points > best.score and not (_VERB.get(clause.split()[0].lower()) and asks):  # "what the video" is no question
                best, changes = Reading(clause, points), False
    if best.score < MAYBE and talk.is_talk(clause):
        best, changes = Reading(clause, 0.8 - _unknown(clause, world)), False
    return best, changes


_UH = re.compile(r"[\s,]*\b(?:uh+|um+|uhm+|erm+|hmm+)\b[\s,.]*", re.IGNORECASE)


def _box(text: str, world: World) -> str:
    """The word "box" and the name "To" are heard as other words: "in the from barks", "into box"."""
    if not world.of("field") or not re.match(r"\W*\w+ .+ (?:in|into|to|two)\b", text, re.IGNORECASE):
        return text
    text = re.sub(r"\b(box|field)\W*$", r"\1", re.sub(r"(?<=\w )(?:barks?|bars?|bugs?|bucks?|books?|backs?|bikes?)\W*$", "box", text, flags=re.IGNORECASE), flags=re.IGNORECASE)
    if any(names.plain(f) == "to" for t in world.of("field") for f in (t.name, *t.also)):
        text = re.sub(r"\b(?:in the|in|into|in to|into the) ?(?:to|two|too)? (box|field)$", r"in the To \1", text, flags=re.IGNORECASE)
    return text


_ONE_WORD = re.compile(r"\b(mail|text|check|message|search|chat|comment)box\b", re.IGNORECASE)  # "the search mailbox": the box "Search mail"


def _sentence(text: str, world: World) -> Reading:
    text = _years(names.unspell(" ".join(_UH.sub(" ", text).split())))
    text = _ONE_WORD.sub(r"\1 box", instant._last_place(text) or text)
    if instant._letter(text):  # messages and emails keep their own words
        moved = _to_a_window(instant._clean(text), world)  # "send Chrome to the taskbar" is no message
        return moved if moved and moved.sure else Reading(text, 0.9)
    if meant := _announced(text, world):
        return meant
    if clicked := _click_it(text, world) or _then_choose(text, world):
        return clicked
    parts = _clauses(_box(text, world))
    if not parts or len(parts) > 6:
        return Reading(text, 0.0)
    said: list[str] = []
    scores: list[float] = []
    choices: tuple[str, ...] = ()
    blind = False
    for part in parts:
        reading, changes = _understand(part, world, blind)
        said.append(reading.text)
        scores.append(reading.score)
        if reading.choices and not choices:
            before = "".join(s + " then " for s in said[:-1])
            choices = tuple(before + c for c in reading.choices)
        blind = blind or changes
    if len(parts) > 1 and offline.only_talk(text):
        return Reading(text, 0.9 - _unknown(text, world))
    # One part that makes no sense spoils the whole; a part more or less must not.
    sure = 0.7 * min(scores) + 0.3 * sum(scores) / len(scores)
    if len(parts) > 1 and sure >= SURE and len(whole := instant.parse(text) or []) == 1 and whole[0].action in ("open_url", "web_search") and not re.search(r"[.!?;] \w", text):
        return Reading(text, sure)  # "go to YouTube and search for piano music" is one wish: cut in two, the search would leave the site
    return Reading(" then ".join(said), sure, choices if len(parts) == 1 else ())


_NO = re.compile(r"(?:(?:no|nope|not that|wrong|i said|i mean|i meant|actually|sorry|it is|it's|the word is)\b[\s,.:]*)+", re.IGNORECASE)


def _correction(heard: Sequence[str], world: World) -> Reading | None:
    """The same word once more, after it was typed wrongly: type it again, right this time."""
    if not world.typed:
        return None
    for text in heard:
        bare = _tidy(_NO.sub("", text.strip(), count=1)).strip(" .?!")
        denied = bool(_NO.match(text.strip()))
        if not bare or len(bare.split()) > 5 or instant.parse(bare) or sight.described(bare):  # "no, the red one"
            continue
        if alike(bare, world.typed) >= (0.5 if denied else 0.62):
            better = mend(bare, World(world.things, "search", world.browser, "", world.common))
            return Reading(f"replace that with {better}", 0.9)
    return None


def conversation(heard: Sequence[str], common: frozenset[str] = frozenset()) -> str:
    """The sentence, if it is only talk whichever recogniser is right: nothing on the screen has to be looked at for it."""
    heard = [h for h in (once(h.strip()) for h in heard if h.strip()) if not _STUCK.search(h)]
    if heard and all(re.match(r"\W*(?:please |sky,? )*(?:remember that|(?:keep|bear) in mind|don'?t forget that|please note that|make a note that)\b", h, re.IGNORECASE) for h in heard):
        return min(heard, key=lambda h: _unknown(h, World(common=common)))  # what is to be remembered is kept as it was said
    if not heard or not all((talk.clearly(h) or offline.about_sky(h)) and offline.only_talk(h) and not _ASKS_WHERE.fullmatch(instant._clean(h)) for h in heard):
        return ""
    return min(heard, key=lambda h: _unknown(h, World(common=common)))


def once(text: str) -> str:
    """"Switch to Edge switch to Edge": recognisers fill silence with what they just wrote."""
    words = text.split()
    bare = [w.lower().strip(".,!?") for w in words]
    for size in range(1, len(words) // 2 + 1):
        if len(words) >= max(4, size * 2) and all(bare[i] == bare[i % size] or i == len(bare) - 1 and bare[i % size].startswith(bare[i]) for i in range(len(bare))):
            return " ".join(words[:size])
    return text


_STUCK = re.compile(r"(\w{1,4})\1{4,}", re.IGNORECASE)  # a recogniser that repeats itself: "hihihihihihi"


def explicit(text: str) -> bool:
    """These requests should survive old learned aliases and approximate screen matches."""
    q = sight.question(text)
    return bool(instant.directed(text) or offline.direct_reply(text) or q and q.about == "visible_text")


_LEAD_IN = re.compile(r"\W*(?:(?:so|for|the|of|or|a|and|uh|um|i|good|there|are|at|in|to|just|okay|oh|get|got|time)\W+){1,4}(?=(?P<verb>\w+)\b)", re.IGNORECASE)
_OF_THE_BROWSER = re.compile(rf"(?<=\btab) (?:of|in|on|from) (?:the |my |this )?(?P<b>{instant._BROWSER_WORDS})(?: browser)?(?=\W*$)", re.IGNORECASE)


_TAKEN = re.compile(r"^\W*(?:(?:just|please|okay|now|so)\W+)*(?:take|tight|tie) (?!(?:a|an|the|this|that|it|me|my|us|out|away|back|off|down|over|notes?|care|one|all|some|screenshots?|pictures?|photos?|look)\b)(?=\w)", re.IGNORECASE)


def _orders_in(heard: Sequence[str]) -> set[str]:
    return {names.plain(instant._clean(h)) for h in heard if instant.parse(h) is not None}


_ASKS = re.compile(r"(?:^|[,.!;]? )(?:are|is|was|were|do|does|did|can|could|will|would|shall|should|have|has|what|when|where|why|who|which|how) \w[^.!?]*\?\W*$", re.IGNORECASE)


def with_its_mark(reading: Reading, heard: Sequence[str]) -> Reading:
    """"Type hi Maple, are you free tomorrow?": a question that is dictated keeps its mark."""
    if reading.score < SURE or reading.text[-1:] in "?\"" or not re.match(r"\W*(?:just |please )*(?:type|write)\b", reading.text, re.IGNORECASE) or not any(_ASKS.search(h) and names.plain(h).endswith(" ".join(names.plain(reading.text).split()[-2:])) for h in heard):
        return reading
    marked = reading.text.rstrip(" .") + "?"
    commands = instant.parse(marked)
    return replace(reading, text=marked) if commands and commands[-1].action == "type" else reading


def bare_order(text: str) -> str:
    """The command behind little words that were only half heard: "The type of tea" from "So, type tea", "I remove that" from "Uh, remove that". "" if there is none."""
    m = _LEAD_IN.match(text)
    if not m or len(text.split()) > 9 or instant.parse(text) is not None or not _like_a_command(rest := text[m.end() :].strip()):
        return ""
    rest = re.sub(r"^type (?:of|for) (?=\w)", "type ", rest, flags=re.IGNORECASE)
    return rest if instant.parse(rest) else ""


_GO_AND_CLICK = re.compile(r"^\W*(?:(?:now|then|and|please|just|okay|ok)\W+)*go (?:and |ahead and |just )?(?=(?:click|tap|press) (?:on |over |the |my )?\w)", re.IGNORECASE)


def read(heard: Sequence[str], world: World) -> Reading:
    """The best reading of a sentence. ``heard``: what each recogniser wrote, the better one first."""
    heard = list(dict.fromkeys(instant.said_once(once(h.strip())) for h in heard if h.strip() and not _STUCK.search(h)))
    if not heard:
        return Reading("", 0.0)
    heard = list(dict.fromkeys(re.sub(r"^((?:click|tap|press) (?:on |over )?(?:the |my )?(?!here|there|it|this|that)\w.*?),? (?:over )?there\W*$", r"\1", _GO_AND_CLICK.sub("", h), flags=re.IGNORECASE) for h in heard))
    if any('" field then type "' in h for h in heard) or (row := next((r for h in heard if (r := instant.lines_in_a_row(h))), "")):
        return Reading(next((h for h in heard if '" field then type "' in h), "") or row, 0.97)
    if button := the_button(heard, world):
        return Reading(button, 0.97)
    if world.browser and world.front:  # "the new tab of the Chrome", with Chrome in front
        heard = [_OF_THE_BROWSER.sub(lambda m: "" if any(names.plain(m["b"]) in names.plain(f) for f in world.front) else m[0], h) for h in heard]
    if world.focus:  # nobody "takes" a name; where words can go, "type" was said
        heard = [_TAKEN.sub("type ", h) for h in heard]
    for text in heard:
        if offline.direct_reply(text) or (q := sight.question(text)) and q.about == "visible_text":
            return Reading(text, 1.0)
    directed = [(text, cmd) for text in heard if (cmd := instant.directed(text))]
    if len(heard) > 1 and any(cmd.action == "play" for _, cmd in directed):  # what is to be played may be right only in the other one
        ways = [f"play {rest}" if _VERB.get(first.lower().strip(",.")) == "play" and rest else t for t in heard for first, _, rest in [t.partition(" ")]]
        plays = [t for t in ways if (cmd := instant.directed(t)) and cmd.action == "play"]
        best_play = max(plays, key=lambda t: 0.06 * min(2, here(t, world)) - _unknown(t, world) - 0.01 * plays.index(t))
        return Reading(best_play, 1.0)
    if directed:
        # A field name is a destination, not a request to click a similarly named menu.
        text, _ = max(directed, key=lambda t: bool(t[1].args.get("text") or t[1].args.get("name")))
        return Reading(text, 1.0)
    if clear := next((t for t in heard if sayings.certain(t)), ""):
        return Reading(clear, 1.0)
    if exact := next((t for t in heard if instant.whole_order(t)), ""):
        return Reading(exact, 1.0)
    if lone := _lone(heard, world):
        return lone
    if world.focus == "text" and len(heard) > 1:
        # Only remove a stutter when the second recogniser confirms the shorter version.
        for text in heard:
            spoken = instant._clean(text)
            if not re.match(r"(?:could )?(?:just )?(?:type|write)\b", spoken, re.IGNORECASE):
                continue
            short = re.sub(r"\b(\w+(?: \w+){0,2}) \1\b", r"\1", spoken, count=1, flags=re.IGNORECASE)
            if short != spoken:
                for alternative in heard:
                    other = instant._clean(alternative)
                    # The speech engines can also differ on an extra article before a vowel.
                    simple = re.sub(r"\ba (?=[aeiou])", "", names.plain(short))
                    if names.plain(other) in (names.plain(short), simple):
                        return Reading(other, 0.95)
    said_by = list(heard)
    if again := _correction(heard, world):
        return again
    heard += [t for t in _joined(heard, world) if t not in heard]
    readings = [_sentence(text, world) for text in heard]
    best = max(range(len(readings)), key=lambda i: readings[i].score - 0.01 * i + 0.06 * min(2, here(readings[i].text, world)))
    # Two hearings that have nothing in common: neither can be trusted, unless what it names is really here.
    apart = len(heard) > 1 and alike(heard[0], heard[1]) < 0.62
    if (readings[best].score < 0.9 or apart and readings[best].score < 0.95) and (asked := _by_all(heard, readings[best], world, apart)):
        return asked
    if readings[best].score < MAYBE:
        return Reading(heard[0], readings[best].score)
    twice = len(_orders_in(heard)) == 1 < sum(instant.parse(h) is not None for h in said_by)  # two of three heard the same order
    if apart and not twice and readings[best].score >= SURE and not readings[best].choices and any(c.action in ("web_search", "type", "play") for c in instant.parse(readings[best].text) or ()):
        return Reading(readings[best].text, SURE - 0.02)  # any nonsense can be searched for or typed: ask
    return readings[best]


# Very short orders. One word gives a recogniser little to go by, so what it writes is often a word that only sounds like it.
_LONE = {"click": "click", "click it": "click", "click here": "click here", "click enter": "press enter", "press enter": "press enter", "enter": "press enter",
         "press escape": "press escape", "escape": "press escape", "press tab": "press tab", "press space": "press space", "go back": "go back", "next": "next", "submit": "submit", "click okay": "click okay"}  # fmt: skip


def _an_order(text: str, world: World) -> bool:
    """Is it a command as it stands? "Press Enday" is none unless something here is called that."""
    commands = instant.parse(text)
    if not commands or commands[0].action != "click_name" or not re.match(r"\W*press\b", text, re.IGNORECASE):
        return bool(commands)
    return any(alike(str(commands[0].args["name"]), _short(t.name)) >= SURE for t in world.of("control", "field", "tab"))


AWAITED = 0.54  # so much must words sound like the order that is expected now


def _lone(heard: Sequence[str], world: World) -> Reading | None:
    """"Click and go", "press and die", "grass escape": no command as it stands, and one very short order sounds just like it."""
    said = [re.sub(r"[^\w' ]", "", h.lower()).strip() for h in heard]
    if world.waits_for_enter and said and all(1 < len(s.split()) <= 4 and not instant.parse(h) and "?" not in h and max(alike(s, "click enter"), alike(s, "press enter")) >= AWAITED for s, h in zip(said, heard, strict=True)):
        return Reading("press enter", 0.95)
    if not said or any(not s or len(s.split()) > 4 or _an_order(h, world) or talk.clearly(h) or offline.only_talk(h) for s, h in zip(said, heard, strict=True)):
        return None

    def near(words: str) -> float:
        points = [alike(s, words) for s in said]
        return 0.6 * max(points) + 0.4 * sum(points) / len(points)

    points: dict[str, float] = {}
    for words, meaning in _LONE.items():
        points[meaning] = max(points.get(meaning, 0.0), near(words))
    best = max(points, key=lambda m: points[m])
    # What stands on the screen, and all other commands, may be meant just as well.
    others = [near(m) for m in points if m != best and not (best.startswith("click") and m.startswith("click"))]
    others += [near(p) for p in _phrases(world) if " " in p and p not in _LONE] + [near(_short(t.name).lower()) for t in world.of("control", "field", "tab", "app", "site") if len(t.name) < 40]
    single = all(" " not in s for s in said)  # one word that people really say is more often just that word; "gleak" is none
    needed = 0.8 if not single else 0.85 if any(_a_word(s, world) for s in said) else 0.74
    if points[best] < needed:
        return None
    return Reading(best, 0.95 if points[best] - max(others, default=0.0) >= 0.06 else SURE - 0.05)  # something else sounds like it too: ask


def _by_all(heard: Sequence[str], best: Reading, world: World, apart: bool) -> Reading | None:
    """No reading is clear. What sounds most like all of them together, among the things one could say here? "Open no pad"
    and "open no cat" are both a little like "open Notepad". It is asked, never just done: a wrong click costs more than a question."""
    said = [s for h in heard if 1 < len((s := re.sub(r"[^\w' ]", "", instant._clean(h).lower()).strip()).split()) <= 7]
    chat = [h for h in heard if talk.clearly(h) or offline.only_talk(h) and not _like_a_command(h)]
    if not said or len(chat) == len(heard) or best.choices and best.score >= SURE:
        return None
    if len(heard) > 1 and best.score < SURE and len({names.plain(h) for h in heard}) == 1 and len(heard[0].split()) > 2 and [c.action for c in instant.parse(heard[0]) or ()] == ["click_name"]:
        return Reading(heard[0], SURE)  # all heard the same words: then these were said, also if nothing with this name was found yet. "Click okay" for "click on compose" helps nobody
    needed = 0.8 if len(heard) == 1 else 0.72 if chat else 0.64  # typed, or heard by one alone: then it is probably right as it is
    if best.score >= SURE and apart and len(_orders_in(heard)) == 1 and any(c.action == "type" for c in instant.parse(best.text) or ()):
        return None  # one of them heard a whole order, the other one only noise: that order is asked about
    if best.score >= SURE and not apart and any(c.action in _TARGETS for c in instant.parse(best.text) or ()):
        return None  # it names something that is really here

    def near(words: str) -> float:
        points = [alike(s, words) for s in said]
        return 0.6 * max(points) + 0.4 * sum(points) / len(points)

    could: dict[str, str] = {}  # what may have been said: what it means
    for t in world.of("control", "field", "tab"):
        name = _short(t.name)
        if len(names.plain(name)) >= 4:
            for form in {f for f, _ in _short_forms(t.name, 3) if len(f.split()) <= 4 and len(names.plain(f)) >= 4} or {name}:
                for way in ("", "click ", "open ", "choose ", "go to "):
                    could.setdefault(f"{way}{form}".lower(), f'click "{name}"')
    for t in world.of("app", "site", "browser", "folder"):
        could.setdefault(f"open {t.name}".lower(), f"open {t.name}")
    one_of: dict[str, str] = {}  # "refresh page" and "refresh this page" are one thing to ask about
    could |= {p: one_of.setdefault(repr(instant.parse(p)), p) for p in _phrases(world) if len(p) > 5}
    points: dict[str, float] = {}
    for words, meaning in could.items():
        if " " in words:
            points[meaning] = max(points.get(meaning, 0.0), near(words))
    top = sorted(points.items(), key=lambda p: -p[1])[:3]
    if not top or top[0][1] < needed:
        return None
    if best.score >= SURE and not apart:
        now = near(re.sub(r"[^\w' ]", "", best.text.lower()))
        rival = max((p for m, p in top if m != best.text and names.plain(m) != names.plain(best.text)), default=0.0)
        if rival < now - 0.05:
            return None  # nothing else comes near it
    options = list(dict.fromkeys([m for m, p in top if p >= top[0][1] - 0.08] + ([best.text] if best.score >= MAYBE else [])))[:3]
    return Reading(options[0], SURE - 0.05, tuple(options[1:]))


def _like_a_command(text: str) -> bool:
    """Does it begin like something one tells a computer to do?"""
    first = text.split()[0].lower().strip(",.!?") if text.split() else ""
    return first in _VERBS or first in _OTHER_VERBS or first in _VERB


_NO_APP = re.compile(r"\.(?:txt|html?|pdf|url|md|chm|rtf)$|^(?:uninstall|read ?me|licen[sc]e|release notes)|\b(?:uninstaller|documentation|help file)$", re.IGNORECASE)


def on_this_pc(index: Sequence[str], browsers: Iterable[str], places: Iterable[names.Place], own: Iterable[str]) -> list[Thing]:
    """The things that are always there: apps, browsers, sites, folders, profiles, the user's own words."""
    result = [Thing(b.title(), "browser", tuple(apps.BROWSERS[b][1:])) for b in browsers]
    result += [Thing(n, "app", tuple(a for a, full in apps.ALIASES.items() if full == n.lower())) for n in index if not _NO_APP.search(n)]
    result += [Thing(apps.SITE_TITLES.get(s, s.title()), "site") for s in apps.WEB_APPS if s != "x"]
    result += [Thing(f.title(), "folder") for f in (*apps.FOLDERS, *(f"{p} settings" for p in apps.SETTINGS_PAGES))]
    result += [Thing(p.name, "profile" if p.kind == "profile" else "place", p.also) for p in places]
    result += [Thing(w, "word") for w in own]
    return result
