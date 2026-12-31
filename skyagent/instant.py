"""Common commands that run instantly, without asking the model (saves time and quota)."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from . import apps, letters, media, names, question_intent, sayings, talk, travel
from .inputs import VK


@dataclass(frozen=True, slots=True)
class Command:
    action: str  # the name of an Agent._do_... method, or "again"
    args: dict[str, object] = field(default_factory=dict)
    only_in: str = ""  # "browser": means something else (or nothing) in other apps


_POLITE = re.compile(
    r"^(please|pls|plz|or|oh|ah|can you|could you|would you|i want you to|i need you to|hey sky|hi sky|sky|"
    r"hey|ok|okay|okey|now|and|then|so|just|um+|uh+|uhm|hmm+|er|well|alright|all right|actually|basically|"
    r"kindly|let's|lets|go ahead and|i said|yeah|again(?=,)|also|later|later on|after that|first of all|firstly|secondly|"
    r"finally|will you|can we|i want to|i need to|i would like to|i'd like to|try to|you have to|you need to)[,.\s]+",
    re.IGNORECASE,
)
_ABLE = re.compile(r"^(?:(?:can|could|would|will)\s+(?:you\s+)?|you\s+(?:can|could|may|should|have to|need to)\s+(?:(?:now|just|also)\s+)*)(?=(?:please\s+|just\s+)?(?:delete|remove|erase|clear|open|close|send|type|write|click|scroll|go|search|minimi[sz]e|maximi[sz]e|switch|press|undo|cancel|discard|unsend)\b)", re.IGNORECASE)
_DELETES = re.compile(r"(?:delete|remove|unsend)\b", re.IGNORECASE)
_TRAILING = re.compile(r"[,\s]+(please|for me|now|thanks|thank you|okay|ok|sir|bro)$", re.IGNORECASE)
_HURRY = re.compile(r"^((?:open|close|launch|minimi[sz]e|maximi[sz]e|restore|hide|show|scroll|click|press|go|switch|refresh|reload|mute|unmute|pause|remove|bring|put|get|take)\b.+?)[,\s]+(?:quickly|fast|right away|right now|immediately|for a (?:moment|minute|second|while)|for now)$", re.IGNORECASE)
_FILLER = re.compile(  # a "sentence" that says nothing: "Okay."
    r"\W*(?:(?:okay|ok|oh|ah|yeah|yes|so|just|um+|uh+|hmm+|please|now|well|right|alright|and|then|later|good|great|thanks|thank you)\W*)+",
    re.IGNORECASE,
)
_THEN = re.compile(
    r"\s*(?:[,.]\s*|\s+)(?:and\s+then|then|and\s+after\s+that|after\s+that|and\s+later|later(?:\s+on)?|and\s+now)[,\s]+", re.IGNORECASE
)
_KEY_NAMES = {
    "page up": "pageup", "page down": "pagedown", "close window": "alt+f4", "close this window": "alt+f4", "close the window": "alt+f4", "close that window": "alt+f4", "close my window": "alt+f4", "close the current window": "alt+f4",
    "make it bold": "ctrl+b", "make this bold": "ctrl+b", "make that bold": "ctrl+b", "bold this": "ctrl+b", "bold it": "ctrl+b", "make it italic": "ctrl+i", "make this italic": "ctrl+i", "underline this": "ctrl+u", "underline it": "ctrl+u",
    "select this line": "home shift+end", "select the line": "home shift+end", "select this word": "ctrl+left ctrl+shift+right",
    "bold": "ctrl+b", "italic": "ctrl+i", "underline": "ctrl+u", "undo that": "ctrl+z",
    "copy that": "ctrl+c", "copy this": "ctrl+c", "paste it": "ctrl+v", "paste that": "ctrl+v",
    "save this": "ctrl+s", "save it": "ctrl+s", "save the file": "ctrl+s", "print": "ctrl+p",
    "show the desktop": "win+d", "go to desktop": "win+d", "go to the desktop": "win+d",
    "lock the screen": "win+l", "lock the computer": "win+l", "lock the laptop": "win+l", "lock my laptop": "win+l", "lock computer": "win+l",
    "switch window": "alt+tab", "next window": "alt+tab", "previous window": "alt+tab", "switch windows": "alt+tab",
    "exit full screen": "f11", "take screenshot": "win+shift+s",
    "take a screen shot": "win+shift+s", "take the screenshot": "win+shift+s",
    "zoom in": "ctrl+plus", "zoom out": "ctrl+minus", "reset zoom": "ctrl+0",
    "copy": "ctrl+c", "paste": "ctrl+v", "cut": "ctrl+x", "undo": "ctrl+z", "redo": "ctrl+y",
    "select all": "ctrl+a", "save": "ctrl+s", "find": "ctrl+f",
    "volume up": "volumeup", "volume down": "volumedown",
    "search it": "enter", "search for it": "enter", "search now": "enter",
    "show desktop": "win+d", "lock screen": "win+l", "task view": "win+tab",
    "take a screenshot": "win+shift+s", "screenshot": "win+shift+s", "full screen": "f11",
    "start menu": "win", "open the start menu": "win", "open start menu": "win", "open start": "win", "press the windows key": "win",
    "hit enter": "enter", "press the enter key": "enter", "enter": "enter", "next line": "enter", "go to the next line": "enter", "new line": "enter",
    "undo it": "ctrl+z", "undo this": "ctrl+z", "copy it": "ctrl+c", "paste it here": "ctrl+v", "paste here": "ctrl+v", "cut it": "ctrl+x", "cut this": "ctrl+x", "select everything": "ctrl+a", "select all the text": "ctrl+a", "select all of it": "ctrl+a",
    "delete this word": "ctrl+backspace", "delete that word": "ctrl+backspace", "delete the last word": "ctrl+backspace", "remove this word": "ctrl+backspace", "remove the last word": "ctrl+backspace",
    "backspace": "backspace", "next field": "tab", "go to the next field": "tab", "previous field": "shift+tab",
    "open the emoji panel": "win+.", "open notifications": "win+n", "open quick settings": "win+a",
    "zoom in a bit": "ctrl+plus", "zoom out a bit": "ctrl+minus", "zoom in more": "ctrl+plus", "make it bigger": "ctrl+plus", "make it smaller": "ctrl+minus",
}  # fmt: skip
# These only make sense with a browser (or File Explorer) in front.
_BROWSER_KEYS = {
    "new tab": "ctrl+t", "open a new tab": "ctrl+t", "open new tab": "ctrl+t",
    "close tab": "ctrl+w", "close this tab": "ctrl+w", "close the tab": "ctrl+w",
    "next tab": "ctrl+tab", "previous tab": "ctrl+shift+tab", "last tab": "ctrl+9",
    "reopen tab": "ctrl+shift+t", "reopen closed tab": "ctrl+shift+t",
    "go back": "alt+left", "back": "alt+left", "go forward": "alt+right", "forward": "alt+right",
    "refresh": "f5", "reload": "f5", "refresh page": "f5", "reload page": "f5",
    "refresh the page": "f5", "reload the page": "f5", "open the new tab": "ctrl+t", "go to a new tab": "ctrl+t", "go to new tab": "ctrl+t", "switch to a new tab": "ctrl+t", "open a tab": "ctrl+t", "open tab": "ctrl+t", "open one more tab": "ctrl+t", "open another tab": "ctrl+t",
    "one more tab": "ctrl+t", "another tab": "ctrl+t", "another new tab": "ctrl+t", "one more new tab": "ctrl+t", "add a new tab": "ctrl+t", "create a new tab": "ctrl+t", "close the current tab": "ctrl+w", "go to next tab": "ctrl+tab",
    "go to the next tab": "ctrl+tab", "go to previous tab": "ctrl+shift+tab", "go to the previous tab": "ctrl+shift+tab", "switch tab": "ctrl+tab",
    "open a new window": "ctrl+n", "new window": "ctrl+n", "open a private window": "ctrl+shift+n", "open private window": "ctrl+shift+n", "open an incognito window": "ctrl+shift+n", "open incognito": "ctrl+shift+n", "incognito window": "ctrl+shift+n",
    "go to the address bar": "ctrl+l", "click on the address bar": "ctrl+l", "open the history": "ctrl+h", "open history": "ctrl+h", "bookmark this page": "ctrl+d", "find on this page": "ctrl+f",
    "refresh this page": "f5", "reload this page": "f5", "go one page back": "alt+left", "go back one page": "alt+left",
    "go back to the previous page": "alt+left", "go to the previous page": "alt+left", "previous page": "alt+left", "go to previous page": "alt+left",
}  # fmt: skip
_CLICK_HERE = {
    "click": "left", "click here": "left", "click there": "left", "click this": "left",
    "double click": "double", "double click here": "double", "double-click": "double",
    "right click": "right", "right click here": "right", "right-click": "right",
}  # fmt: skip
_KEY_SAID = {  # keys as people call them
    "enter": "enter", "return": "enter", "inter": "enter", "escape": "escape", "esc": "escape", "tab": "tab", "space": "space", "space bar": "space", "spacebar": "space", "backspace": "backspace", "back space": "backspace",
    "delete": "delete", "down arrow": "down", "arrow down": "down", "up arrow": "up", "arrow up": "up", "left arrow": "left", "arrow left": "left", "right arrow": "right", "arrow right": "right", "home": "home", "end": "end",
}  # fmt: skip
_ONLY_WITH_KEY = {"return", "inter", "delete", "home", "end", "tab"}  # alone, or with "click", these may be something else
_KEY_WISH = re.compile(rf"(?:(?P<verb>press|hit|click|tap|push|use|give|do|strike)(?: on)?(?: (?:the|an|a))? )?(?P<key>{'|'.join(sorted(_KEY_SAID, key=len, reverse=True))})(?P<word> (?:key|button))?(?: (?:once|here|it))?", re.IGNORECASE)
_OKAY = re.compile(r"\W*(?:(?:please|now|and|then|so|just)\W+)*(?:click|press|tap|hit|choose|select)(?: on)?(?: the)? (?:ok|okay|o k)(?: button)?\W*", re.IGNORECASE)
_NEXT_BUTTON = re.compile(r"(?:click|press|tap|hit)(?: on)?(?: the)? (?P<name>next|previous|back|continue|submit)(?P<kind> button| option)?|(?P<alone>next|previous|submit)(?: (?:it|this|that|the form))?", re.IGNORECASE)
_COMBINATION = re.compile(r"(?:control|ctrl) (?:shift )?[a-z]", re.IGNORECASE)
_THEN_ENTER = re.compile(r"(?P<what>(?:please )?type\b.*?\S),? (?:(?:and|then|and then) (?:just |please )?(?:enter|hit it|press it|(?:hit|tap|push|click|click on|press) (?:the )?(?:enter|return)(?: key| button)?)|(?<=,) (?:hit|press|click|tap) enter)[.!]*", re.IGNORECASE | re.DOTALL)
_AT_THE_POINTER = re.compile(r"(?P<how>double |right |left |single )?click(?: (?:on|at))?(?: (?:it|this|that|here|there|the (?:link|button|picture|image|photo|box|icon|page|screen)|this (?:one|link|button|picture|image|photo|box|icon|thing|place)|where (?:the|my) (?:mouse|pointer|cursor|arrow) is|with the mouse|the mouse))?(?: (?P<n>once|once more|again|twice|one time|two times))?", re.IGNORECASE)


def key_wish(text: str) -> Command | None:
    """"Click enter", "press the enter button", "arrow down": a key, whatever verb it was said with."""
    m = _KEY_WISH.fullmatch(text)
    if not m or not (m["verb"] or m["word"]) and m["key"].lower() in _ONLY_WITH_KEY - {"tab"}:
        return None
    key, verb = m["key"].lower(), (m["verb"] or "").lower()
    if key in ("home", "end", "delete", "return") and not m["word"]:
        if verb not in ("press", "hit") or key == "home":
            return None  # "click home" is a link
    if key == "tab" and verb not in ("", "press", "hit"):
        return None
    named = verb in ("click", "tap") or (m["word"] or "").strip().lower() == "button"
    return Command("press", {"keys": _KEY_SAID[key], **({"named": key} if named else {})})  # ``named``: a button with that name comes first


_HOW_OFTEN = {"twice": 2, "two times": 2, "thrice": 3, **{f"{w} times": n for n, w in enumerate("three four five six seven eight nine ten".split(), 3)}}
_KEY_OFTEN = re.compile(rf"(?P<key>.+?),? (?P<n>{'|'.join(_HOW_OFTEN)}|(?P<digits>[1-9]\d?) times)", re.IGNORECASE)


def keys_wish(text: str) -> list[Command] | None:
    """"Press tab three times", "press down, press enter", "hit up twice and then press enter": several keys, or one several times."""
    parts = re.split(r"(?:,| and| then)+ (?=(?:press|hit|tap)\b)", re.sub(r"\b(press|hit|tap) (up|down)(?: key)?(?=$|,| \w+ times\b| twice\b| and (?:then )?(?:press|hit|tap)\b| then\b)", r"\1 \2 arrow", text, flags=re.IGNORECASE))
    found: list[Command] = []
    for part in parts:
        m = _KEY_OFTEN.fullmatch(part.strip())
        said = m["key"] if m else part.strip()
        combined = re.fullmatch(r"(?:press|hit) ((?:(?:control|ctrl|shift|alt|windows)[ +])+(?:[a-z0-9]|f\d\d?|tab|enter|escape|delete))", said, re.IGNORECASE)
        key = key_wish(said) or (Command("press", {"keys": re.sub(r"[ +]+", "+", combined[1].lower().replace("control", "ctrl").replace("windows", "win"))}) if combined else None)
        if key is None:
            return None
        found.append(Command(key.action, {**key.args, "times": int(m["digits"]) if m["digits"] else _HOW_OFTEN[m["n"].lower()]}) if m else key)
    return found if len(found) > 1 or found[0].args.get("times") else None


def whole_order(text: str) -> bool:
    """"Click okay", "next", "press the enter button": nothing in it is left to guess."""
    t = _clean(text)
    return bool(_OKAY.fullmatch(text) or key_wish(t) or keys_wish(t) or (m := _NEXT_BUTTON.fullmatch(t)) and m["alone"])


_AGAIN = {
    "again": "same", "once more": "same", "one more time": "same", "do it again": "same",
    "do that again": "same", "more": "same", "keep going": "same", "a bit more": "little",
    "a little more": "little", "little more": "little",
}  # fmt: skip
_CLICK_NAME = re.compile(
    r"(?:click|tap|press|hit|choose|select|open|go to)(?: on| over| at)? (?:the )?[\"“']?(?P<name>.+?)[\"”']?"
    r"(?: (?P<kind>button|link|tab|menu|checkbox|check box|option|icon))?",
    re.IGNORECASE,
)
_NOT_A_NAME = re.compile(
    r"\b(first|second|third|last|next|previous|this|that|it|here|there|one|result|video|"
    r"all|any|every|some|and|then|\d+(?:st|nd|rd|th))\b",
    re.IGNORECASE,
)
_UH = re.compile(r"[\s,]*\b(?:uh+|um+|uhm+|erm+|hmm+)\b[\s,.]*", re.IGNORECASE)
_TAKES_BACK = re.compile(r"\W*(?:(?:no|nope|nah|nahi|not that|wrong)\b[\s,.!–-]*)+", re.IGNORECASE)  # "no, no, minimize this"
_THE_NTH = re.compile(  # "click over the Maple Leaf video, the first YouTube video": who describes a thing twice counts it at the end
    r"(?P<verb>click|tap|press|open|play|select|choose|go to|start|watch)\b.{6,90}?(?<!\bof)(?<!\bin)(?<!\bunder)(?<!\bbelow)(?<!\babove)(?<!\bfrom)(?<!\bon)(?<!\bat)(?<!\bfor)(?<!\bafter)(?<!\bbefore)(?<!\bbeside)(?<!\bnext to)(?<!\bor)(?<!\band)(?<!\bthe)[\s,.;]+"
    r"(?P<nth>(?:the )?(?:first|second|third|fourth|fifth|last|1st|2nd|3rd|4th|5th) (?:youtube )?(?:video|result|link|product|article|song|post|item|option|photo|picture|image)s?)", re.IGNORECASE)
_BROWSER_WORDS = "|".join(
    sorted(
        {w for _, *names in apps.BROWSERS.values() for w in names} | set(apps.BROWSERS),
        key=len,
        reverse=True,
    )
)


# "search X and open Y" is two steps; "search salt and pepper" is one query.
_CHAINED = re.compile(
    r"\b(then|and\s+(?:open|type|press|search|go to|scroll|click|switch|launch|start|tell|show|"
    r"give|read|summari[sz]e|find|check|play|message|send|write|reply|compose|download|book|buy|"
    r"order|save|copy|list|compare))\b"
)


# "open YouTube and search lofi" searches YouTube, not Google.
_SITE_SEARCH = {
    "youtube": "https://www.youtube.com/results?search_query=",
    "amazon": "https://www.amazon.in/s?k=",
    "flipkart": "https://www.flipkart.com/search?q=",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=",
    "github": "https://github.com/search?q=",
    "google maps": "https://www.google.com/maps/search/",
    "maps": "https://www.google.com/maps/search/",
}
_SITES = "|".join(sorted(_SITE_SEARCH, key=len, reverse=True))


_AND_ALL = re.compile(r"^(remove|delete|clear|erase) and (?=(?:everything|all|it|that|this)\b)", re.IGNORECASE)  # "remove, uh, everything"


_MORE_WORDS = re.compile(r"(?:type|write)\b.*,.*,\s*(?:thank you|thanks)$", re.IGNORECASE | re.DOTALL)  # "write yes, that works for me, thank you": the thanks are for the one who reads it


def _clean(text: str) -> str:
    text = re.sub(r"^type(?:,| what,?)\s+(?=(?:i want you to|please|open|close|go to|click|search|scroll|minimi[sz]e|maximi[sz]e|find|send)\b)", "", text.strip().rstrip(".!?"), flags=re.IGNORECASE)
    while True:
        stripped = _ABLE.sub("", _POLITE.sub("", text))  # "can delete the message" is no question
        stripped = talk.lead(stripped)  # "would you mind opening ..."
        if not re.match(r"type\b", stripped, re.IGNORECASE) and not _MORE_WORDS.fullmatch(stripped):  # typed words are kept exactly
            kept = _DELETES.match(stripped) and re.search(r"for me[.!?]*$", stripped, re.IGNORECASE)  # "delete it for me": not politeness, but for whom
            stripped = (stripped if kept else _HURRY.sub(r"\1", _TRAILING.sub("", stripped))).rstrip(".!?")
        stripped = _AND_ALL.sub(r"\1 ", stripped)
        if stripped == text:
            return _SAME_AS_OPEN.sub(r"open \g<x>", re.sub(r"^shut (?=(?:the|this|that|my|it|all)\b)", "close ", re.sub(r"^visit (?=\S)", "open ", text, flags=re.IGNORECASE), flags=re.IGNORECASE))
        text = stripped


_SAME_AS_OPEN = re.compile(r"^(?:get|have) (?P<x>[\w .&'-]{2,40}?) (?:open|opened|up and running)$", re.IGNORECASE)


_ORDINALS = {
    "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5,
    "5th": 5, "sixth": 6, "6th": 6, "seventh": 7, "7th": 7, "eighth": 8, "8th": 8, "last": 9, "top": 1,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
}  # fmt: skip
_NTH = "|".join(_ORDINALS)
_GO = r"(?:go|come|move|get|take me|switch|change|shift|jump|return)(?: back| over)? to|open(?: up)?|launch|start|use|show(?: me)?|bring up|focus(?: on)?|select"
_SITE_NAMES = "|".join(sorted((re.escape(n) for n in apps.WEB_APPS if n not in ("x", "google")), key=len, reverse=True))
_CLOSE = r"(?:close|quit|exit|shut|shut down|end)"
_SCREEN_WORD = re.compile(r"\s+(?:screen|screens|strain|strange|string|scream|green)$", re.IGNORECASE)  # "the Claude screen", as it is heard


_NEW = r"(?:a |the |my |another )?(?:brand )?(?:new|another|other|fresh|separate|different|empty) tab"
_IN_NEW_TAB = re.compile(
    rf"(?:(?:in|on|with|into) {_NEW}(?: (?:in|of|on) (?:the |my )?(?P<browser>{_BROWSER_WORDS}))?,? (?:please |just |now )*(?:{_GO}|visit|show)(?: up)? (?:the |my )?(?P<a>[\w.' &/:-]{{2,60}}?)"
    rf"|(?:{_GO}|visit) (?:the |my )?(?P<b>[\w.' &/:-]{{2,60}}?) (?:in|on|into) {_NEW})(?: (?:website|site|page|app))?", re.IGNORECASE)


_IN_THE_BROWSER = re.compile(
    rf"(?:{_GO}|visit|browse)(?: up)? (?:the |my )?(?P<a>[\w.'&/:-]+(?: [\w.'&/:-]+){{0,4}}?)(?: (?:website|web ?site|site|web ?page|page|web|app))* (?:in|on|using|with|through|from|inside|into|via) "
    rf"(?:(?:the|my|a|an|your|this|that|any|same|current|default|main|web|internet|normal) )*(?P<b>browser|web|internet|(?:{_BROWSER_WORDS})(?: browser)?)"
    r"|(?:in|on|using|with|from) (?:(?:the|my|a|your|this|same|current|default|web|internet) )*browser,? (?:please |just |now )*(?:open|go to|visit|show|start|launch)(?: up)? (?:the |my )?(?P<c>[\w.'&/:-]+(?: [\w.'&/:-]+){0,4}?)(?: (?:website|web ?site|site|page|web|app))*", re.IGNORECASE)


def _in_the_browser(t: str) -> Command | None:
    """'Open WhatsApp in the browser': the web page, not the app. A site I do not know is looked for."""
    m = _IN_THE_BROWSER.fullmatch(t)
    if m is None:
        return None
    name = (m["a"] or m["c"]).strip()
    if re.search(r"\b(?:tabs?|window|profile|account|and|then|it|this|that|browser|link|result|search|history|downloads?|settings|bookmarks?)\b", name, re.IGNORECASE) or apps.browser_key(name) and name.lower() != "google":
        return None
    browser = apps.browser_key(re.sub(r"(?i) browser$", "", m["b"])) if m["b"] and m["b"].lower() not in ("browser", "web", "internet") else None
    where = {"browser": browser} if browser else {}
    if url := apps.WEB_APPS.get(name.lower()):
        return Command("open_url", {"url": url, **where})
    if re.fullmatch(r"[\w-]+(?:\.[\w-]+)+(?:/\S*)?", name):
        return Command("open_url", {"url": name, **where})
    return Command("web_search", {"query": name, **where}) if m["c"] or (m["b"] or "").lower().endswith(("browser", "web", "internet")) else None


def _browser(t: str) -> Command | None:
    """Everything about which browser, which tab and which search result."""
    low = t.lower()
    if command := _in_the_browser(t):
        return command
    m = re.fullmatch(rf"(?:{_GO})\s+(?P<new>(?:a |another |one more )?new )?(?:the |my |a |an )?(?P<b>{_BROWSER_WORDS})"
                     r"(?: browser)?(?P<w> (?:in a )?new window| window| app)?", low)
    if m:
        new = bool(m["new"]) or "new" in (m["w"] or "")
        return Command("open_app", {"name": re.sub(r"(?i) browser$", "", t[m.start("b") : m.end("b")]), **({"new_window": True} if new else {})})
    m = re.fullmatch(rf"(?:{_GO})\s+(?:(?:a |the |my |another |one more )?(?:brand )?new|one more|1 more|a fresh) (?:web |internet )?browser(?: window)?|(?:{_GO})\s+(?:a |the |another )?(?:web )?browser in (?:a )?new window", low)
    if m:
        return Command("open_app", {"name": "browser", "new_window": True})
    m = re.fullmatch(rf"(?:{_GO})\s+(?:the |my |a |an |any )?(?P<which>default |main |web |internet |specific |particular |"
                     r"other |another |different |second )?(?:web )?browser(?: window)?", low)
    if m:
        ask = (m["which"] or "").strip() in ("specific", "particular", "other", "another", "different", "second")
        return Command("which_browser") if ask else Command("open_app", {"name": "browser"})

    m = re.fullmatch(rf"(?:{_GO}|visit)\s+(?:the |my )?(?P<site>{_SITE_NAMES})(?: website| site| page)?\s+"
                     rf"(?:in|on|using|with|through|from)\s+(?:the |my )?(?P<b>{_BROWSER_WORDS})(?: browser)?", low)
    m = m or re.fullmatch(rf"(?:in|on|using|with)\s+(?:the |my )?(?P<b>{_BROWSER_WORDS})(?: browser)?,?\s+"
                          rf"(?:{_GO}|visit)\s+(?:the |my )?(?P<site>{_SITE_NAMES})", low)
    m = m or re.fullmatch(rf"(?:{_GO})\s+(?:the |my )?(?P<b>{_BROWSER_WORDS})(?: browser)?\s+(?:and|then|and then)\s+"
                          rf"(?:{_GO}|visit)\s+(?:the |my )?(?P<site>{_SITE_NAMES})", low)
    if m:
        return Command("open_url", {"url": apps.WEB_APPS[m["site"]], "browser": apps.browser_key(m["b"])})

    if re.fullmatch(rf"{_CLOSE}\s+(?:all|every)(?: of)?(?: the| my| these)? (?:open |browser )?tabs?", low):
        return Command("close_app", {"name": "browser", "all_tabs": True})
    m = re.fullmatch(rf"{_CLOSE}\s+(?:the |my |this )?(?:(?:web )?(?P<any>browser)|(?P<b>{_BROWSER_WORDS})(?: browser)?)(?: window| app)?", low)
    if m:
        return Command("close_app", {"name": m["b"] or "browser"})
    if re.fullmatch(rf"(?:i can |you can )?{_CLOSE}(?: (?:this|that|it|this one|this thing|the front one|this app))?", low):
        return Command("close_app", {"name": ""})
    m = _IN_NEW_TAB.fullmatch(t)
    if m and not re.search(r"\b(?:and|then|it|this|that|search|link|file)\b", m["a"] or m["b"], re.IGNORECASE):
        return Command("open_tab", {"name": (m["a"] or m["b"]).strip(), **({"browser": key} if (key := apps.browser_key(m["browser"] or "")) else {})})
    if m := re.fullmatch(rf"(?:switch|change|choose|select)(?: the| my| to another| to a different| another)?(?: (?P<b>{_BROWSER_WORDS}|browser))? profile", low):
        return Command("choose_profile", {"browser": apps.browser_key(m["b"] or "") or ""})
    m = re.fullmatch(rf"(?:{_GO})\s+(?:the |my |an? |that )?(?:(?:same|existing|old|already open(?:ed)?|opened|previous|earlier)(?: browser| chrome)? )?(?P<name>[\w.'() -]{{2,40}}?) tab(?: (?:(?:which|that) (?:is|was) (?:already )?(?:open|opened|there)|again))?(?: (?:in|on) (?:the |my )?(?:{_BROWSER_WORDS}|browser))?", low)
    if m and " and " not in m["name"] and not re.fullmatch(rf"(?:{_NTH}|next|previous|new|other|another|one more|last|same|current|this|that|browser|chrome|\d+|(?:a |the )?new|right|left|closed|empty|incognito|private)(?: .*)?", m["name"]):
        return Command("tab", {"name": t[m.start("name") : m.end("name")]})
    if re.fullmatch(rf"{_CLOSE}\s+(?:the |my |this |that )?(?:pop[ -]?up|dialog)", low):  # a page has a button for it (onsite.py), and that is asked first
        return Command("press", {"keys": "escape"})
    m = re.fullmatch(rf"{_CLOSE}\s+(?:the |my )?(?:window|app|screen|page) (?:of |called |named )?(?P<name>[\w.+ -]{{2,30}})", low)
    if m and not re.search(r"\b(?:and|then|tab|this|that)\b", m["name"]):
        return Command("close_app", {"name": m["name"]})
    m = re.fullmatch(rf"{_CLOSE}\s+(?:the |my )?(?P<name>[\w.+ -]{{2,30}}?)(?: window| app| application)?", low)
    if m and not re.search(r"\b(tabs?|all|every|this|that|it|everything|window|down|file|document|page|popup|dialog|and|the|menu|session)\b", m["name"]):
        return Command("close_app", {"name": m["name"]})

    m = re.fullmatch(rf"(?:(?:{_GO}|go to|click(?: on)?)\s+)?(?:the )?(?P<n>{_NTH}) tab", low) or re.fullmatch(
        rf"(?:(?:{_GO}|go to|click(?: on)?)\s+)?(?:the )?tab (?:number )?(?P<n>[1-8]|{_NTH})", low)
    if m:
        return Command("press", {"keys": f"ctrl+{_ORDINALS.get(m['n']) or m['n']}"}, "browser")
    m = re.fullmatch(r"open (?P<n>two|three|four|five|six|[2-6]) (?:more )?(?:new |empty )?tabs", low)
    if m:
        return Command("press", {"keys": "ctrl+t", "times": _ORDINALS.get(m["n"]) or int(m["n"])}, "browser")
    m = re.fullmatch(rf"(?:{_GO}|click(?: on)?|press|choose)\s+(?:the )?(?P<n>{_NTH}) (?:search )?(?:result|link|website|site|option)"
                     r"(?: (?:in|on) (?:the |this )?(?:page|google|search|results|list|screen))?", low)
    if m and m["n"] != "last":
        return Command("open_result", {"n": _ORDINALS[m["n"]]}, "browser")
    return None


_THIS = re.compile(r"(?:(?:this|the|current|that|it|my)(?: current| active)?(?: (?:window|app|application|screen|page))?|window|it down|it up|)")
_WINDOW = [
    (re.compile(pattern), how)
    for pattern, how in (
        (r"(?:minimi[sz]ed?|minimum|hide)(?: down)?(?: (?P<n>.+))?", "minimize"), (r"put (?P<n>.+?) down", "minimize"), (r"(?:maximi[sz]ed?|enlarge)(?: (?P<n>.+))?", "maximize"),
        (r"make (?P<n>.+?) (?:full ?screen|bigger|big|full)", "maximize"), (r"(?:restore|un ?minimi[sz]e|unmaximi[sz]e)(?: (?P<n>.+))?", "restore"),
        *((rf"(?:put|move|snap|place|dock|show|open)(?: (?P<n>.+?))? (?:on|to|at|in|onto)(?: the)? {side}(?: (?:side|half|part))?(?: of (?:the |my )?(?:screen|monitor|display|desktop))?", side) for side in ("left", "right")),
    )
]  # fmt: skip
_ALL_WINDOWS = re.compile(r"(?:all|everything|every window|all (?:of )?(?:the |my |these )?(?:windows|apps|tabs|screens?))(?: down)?")
_VOLUME = re.compile(
    r"(?:(?:set|put|make|change|turn|increase|decrease|reduce|raise|lower|keep)\s+)?(?:the\s+|my\s+)?(?:volume|sound)\s+(?:to|at|up to|down to)?\s*(?P<p>\d{1,3})(?:\s*(?:%|percent|percentage))?"
)
_LOUDER = re.compile(r"(?:(?:increase|raise|turn up|make|up)(?: the| my)? (?:volume|sound)(?: up| louder| higher)?|turn(?: the| my)? (?:volume|sound) up|(?:make it |a little |little )?louder|(?:volume|sound) (?:up|high|higher))(?P<much> a (?:lot|bit|little))?")
_QUIETER = re.compile(r"(?:(?:decrease|reduce|lower|turn down|make|down)(?: the| my)? (?:volume|sound)(?: down| lower| quieter)?|turn(?: the| my)? (?:volume|sound) down|(?:make it |a little |little )?(?:quieter|softer)|(?:volume|sound) (?:down|low|lower))(?P<much> a (?:lot|bit|little))?")
_TELL = {
    "time": re.compile(r"(?:what(?:'s| is)? (?:the )?(?:current )?time(?: is it)?(?: now)?|what time is it(?: now)?|tell me the time|time please)"),
    "date": re.compile(r"(?:what(?:'s| is)? (?:the |today'?s )?(?:date|day)(?: is it)?(?: today)?|what day is (?:it|today)|tell me the date|today'?s date)"),
    "battery": re.compile(r"(?:what(?:'s| is)? (?:the |my )?battery(?: level| percentage| status)?|how much (?:battery|charge|power)(?: life)?(?: is(?: there)?| do i have| have i got| have i)?(?: still)?(?: left| remaining)?(?: (?:on|in) (?:my|the|this) (?:laptop|computer|pc|battery))?|is my (?:laptop|battery) charging|(?:check (?:the |my )?)?battery(?: level| percentage| status)?)"),
}  # fmt: skip
_FOLDER_NAMES = "|".join(sorted(map(re.escape, apps.FOLDERS), key=len, reverse=True))
_PAGE_NAMES = "|".join(sorted(map(re.escape, apps.SETTINGS_PAGES), key=len, reverse=True))


def _windows(t: str) -> Command | None:
    """Windows, sound, folders, settings pages and the clock: nothing here needs the AI."""
    low = re.sub(r"[-_]", " ", t.lower())
    for pattern, how in _WINDOW:
        if m := pattern.fullmatch(low):
            name = (m["n"] or "").strip()
            if _ALL_WINDOWS.fullmatch(name):
                return Command("press", {"keys": "win+d"}) if how == "minimize" else None
            if how == "minimize" and re.search(r"\b(?:volume|sound|brightness|risk|cost|font|text|size|number)\b", name):
                return None
            if len(name.split()) > 6 or re.search(r"\b(?:and|then|if|when|so that)\b", name):
                return None
            if how in ("left", "right") and (re.search(r"\b(?:mouse|cursor|pointer|text|cell|slider|column|piece|file|image|picture|it here)\b", name) or low.startswith("open")):
                return None
            name = "" if _THIS.fullmatch(name) else _SCREEN_WORD.sub("", t[m.start("n") : m.end("n")].strip())
            return Command("window", {"do": how, "name": name})
    if m := _VOLUME.fullmatch(low):
        return Command("volume", {"percent": min(int(m["p"]), 100)})
    for pattern, key in ((_LOUDER, "volumeup"), (_QUIETER, "volumedown")):
        if m := pattern.fullmatch(low):
            return Command("press", {"keys": key, "times": 10 if "lot" in (m["much"] or "") else 5})
    for what, pattern in _TELL.items():
        if pattern.fullmatch(low):
            return Command("tell", {"what": what})
    m = re.fullmatch(rf"(?:{_GO}|go to|click(?: on)?)\s+(?:the |my )?(?P<n>(?:{_FOLDER_NAMES})(?: folder)?|(?:{_PAGE_NAMES}) settings?)(?: page)?", low)
    return Command("open_folder", {"name": m["n"]}) if m else None


_ON_PROFILE = re.compile(
    rf"(?:{_GO}|click(?: on)?|choose|login to|log in to)\s+(?:the |my |a )?(?P<n>[\w.'@ -]{{2,40}}?)(?:\s+(?:profile|account|user|id|one))?\s+(?:in|on|from|of|using|with)\s+(?:the |my )?(?P<b>{_BROWSER_WORDS})(?: browser)?", re.IGNORECASE)
_WITH_PROFILE = re.compile(
    rf"(?:{_GO}|click(?: on)?)\s+(?:the |my |a )?(?:new )?(?P<b>{_BROWSER_WORDS})(?: browser)?,?\s+(?:with|as|using|in|on|of|for|and (?:choose|select|click(?: on)?|go to|use|pick|open))\s+(?:the |my )?(?P<n>[\w.'@ -]{{2,40}}?)\s+(?:profile|account|user|id)", re.IGNORECASE)
_WITH_NAME = re.compile(
    rf"(?:{_GO}|click(?: on)?)\s+(?P<more>(?:the |my |a |another |one more |1 more )?(?:new )?)(?P<b>{_BROWSER_WORDS}|(?:web )?browser)(?: browser)?(?: window)?\s+(?:with|as|using|of|for)\s+(?:the |my )?(?P<n>[\w.'@-]{{2,30}}(?: [\w.'@-]{{1,20}})?)", re.IGNORECASE)
_PROFILE = re.compile(rf"(?:{_GO}|click(?: on)?|choose)\s+(?:the |my )?(?P<n>[\w.'@ -]{{2,40}}?)\s+(?:browser )?(?:profile|account)", re.IGNORECASE)


def _profile(t: str) -> Command | None:
    """'Open Chrome with Hitesh', 'open Bolluer in Comet', 'switch to the college profile'."""
    for pattern in (_WITH_PROFILE, _ON_PROFILE, _WITH_NAME, _PROFILE):
        if m := pattern.fullmatch(t):
            name = m["n"].strip()
            if re.search(r"\b(?:and|then|tabs?|window|search|new|page|video|link|result|settings?|website|site|this|that|it|another|other|different|my|your|the)\b|\.(?:com|in|org|net)\b", name, re.IGNORECASE) or name.lower() in apps.WEB_APPS:
                return None
            more = {"new_window": True} if re.match(r"another|one more|1 more|.*\bnew\b", m.groupdict().get("more") or "", re.IGNORECASE) else {}
            return Command("open_profile", {"name": name, "browser": apps.browser_key(m.groupdict().get("b") or "") or "", **more})
    return None


_SIDE = r"(?:the )?(?P<side>left|right|middle|center|centre)(?: hand)?(?: side| panel| pane| part| column| sidebar| section| corner)?(?: of (?:the |this )?(?:screen|page|window))?"
_LITTLE = r"\b(?:just )?(?:a |very )?(?:little(?: bit)?|bit|slightly|small)(?: more)?\b"
_LOT = r"\b(?:(?:a )?lot(?: more)?|more|much|far|fast|faster|quickly|further|long way)\b"
_KEEP = (r"\b(?:keep(?: on)?|continue|continuously|continuous|slowly|non ?stop|automatically|auto|"
         r"start(?= scrolling)|(?:until|till) i (?:say|tell)(?: you)?(?: to)? stop)\b")
_TO_END = (r"\b(?:(?:all the way|completely|fully)(?: (?:to|till) the (?:very )?(?P<e1>top|bottom|end|start|beginning))?|"
           r"(?:to|till|until|upto|up to|at) (?:the )?(?:very |page |last )?(?P<e2>top|bottom|end|start|beginning|last)(?: of (?:the |this )?(?:page|document|screen|website|chat|list|file))?)\b")
_ONLY_NTH = re.compile(r"(?:the |that )?(?P<n>first|second|third|fourth|fifth|sixth|last) (?P<what>one|video|link|result|option|item|picture|image)")
_SECTION = re.compile(r"(?:go|move|switch|change|jump|come|take me)(?: over| back)? (?:in)?to (?:the |my )?(?P<name>(?!next|previous|last|first|other|top|bottom|left|right|middle|cent)[\w&'-]+(?: [\w&'-]+){0,2}) (?:section|category|heading)|"
                      r"(?:open|show|select|choose)(?: me)? (?:the |my )?(?P<name2>(?!next|previous|last|first|other|top|bottom|left|right|middle|cent|new)[\w&'-]+(?: [\w&'-]+){0,2}) (?:section|category)", re.IGNORECASE)
_EMPTY_WORDS = r"\b(?:the|this|that|page|screen|website|site|window|here|again|once|please|of|it|to|and|my|on|in|at|side|wards?|direction|by|only|now|for|me|some)\b"


def _scroll(low: str) -> Command | None:
    """Any way of asking to scroll: how far, which way, in which part of the window."""
    low = re.sub(r"^(?:the|to|a|it's|is) (?=scroll)", "", low)  # a breath before the word is heard as a small one
    if re.fullmatch(r"(?:further |more |little )?(?:up|down)(?: more| again| further)?", low):
        low = "scroll " + low
    m = re.fullmatch(r"(?:go|move|look|jump|(?:take|bring|get) me) (?:back )?(?:to )?(?:the )?(?:very )?(top|bottom|end|beginning)(?: of (?:the |this )?(?:page|document|screen|website))?", low)
    if m:
        return Command("scroll", {"direction": "up" if m[1] in ("top", "beginning") else "down", "to_end": True})
    m = re.fullmatch(rf"(?:go|move|look|come)(?: over)? (?:to|on|at) {_SIDE}", low)
    if m:
        return Command("look_at", {"where": _side(m["side"])})
    moving = re.fullmatch(r"(?:half a|half|a|one|two|three|\d) (?:page|screen)s? (?:up|down)", low) or re.match(r"(?:keep |start |continue )?(?:go|going|move|moving|page) (?:\w+ ){0,3}?(?:up|down)\b", low)
    if not re.search(r"\bscroll(?:ing)?\b", low) and not moving:
        return None
    rest = f" {re.sub(r'[,;:]', ' ', low)} "
    args: dict[str, object] = {}

    def take(pattern: str) -> re.Match[str] | None:
        nonlocal rest
        found = re.search(pattern, rest)
        if found:
            rest = f"{rest[: found.start()]} {rest[found.end() :]}"
        return found

    while take(_KEEP):
        args["keep"] = True
    if m := take(_TO_END):
        args["to_end"] = True
        end = m["e1"] or m["e2"]
        if end in ("top", "start", "beginning"):
            args["direction"] = "up"
        elif end:
            args["direction"] = "down"
    if (m := take(rf"\b(?:in|on|to|at|from)(?: the)? {_SIDE}(?= )")) or (m := take(r"\b(?:the )?(?P<side>left|right|middle|center|centre)(?: hand)? (?:side|panel|pane|column|sidebar|section|part)\b")):
        args["where"] = _side(m["side"])
    if m := take(r"\b(?P<n>half|half a|a|one|two|three|four|five|\d{1,2}) (?P<what>pages?|screens?|times?)\b"):
        count = 0.5 if m["n"].startswith("half") else 1 if m["n"] == "a" else _ORDINALS.get(m["n"]) or int(m["n"])
        args["pages"] = min(count, 20)
    elif take(_LITTLE):
        args["amount"] = 2
    elif take(_LOT):
        args["amount"] = 10
    if m := take(r"\b(up|down|left|right)(?:wards?)?\b"):
        args.setdefault("direction", m[1])
    rest = re.sub(r"\b(?:scroll|scrolling|go|going|move|moving|page)\b", " ", rest, count=1)
    if re.sub(_EMPTY_WORDS, " ", rest).strip():
        # What is left may name a part of the window: "scroll the chat list down".
        m = re.fullmatch(r"\s*(?:(?:in|on|through|to|at) )?(?:the |this |my )?(?P<name>[\w' -]{2,40}?)\s*(?: (?:in|on|at))?\s*", rest)
        if not m or moving or args.get("where") or len(m["name"].split()) > 4 or _CHAINED.search(rest) or re.search(
            r"\b(?:and|then|until|till|find|see|when|if|you|i|we|with|what|where|open|click|read|next|previous|out|off)\b", m["name"]
        ):
            return None
        args["where"] = m["name"].strip()
    args.setdefault("direction", "down")
    if args.get("keep") and args.get("to_end"):
        del args["to_end"]  # "keep scrolling to the end": slowly, and it stops there anyway
    return Command("scroll", args)


def _side(word: str) -> str:
    return "middle" if word in ("center", "centre") else word


_NOTEBOOK = (r"(?:\s*(?:,|and|then|and then)\s+(?:open (?:a |the |my )?(?:new )?(?:notepad|notebook|note pad)"
             r"(?: and\s+(?:write|note|put|save|type|collect|store|add)\b[^.]{0,60}?\b(?:in|into|on|to) (?:that|it|there|this)(?: notepad| notebook)?|(?= and)| and\s+(?=\w))"
             r")?(?:"
             r"(?:write|note|put|save|type|collect|store|add)\b[^.]{0,60}?\b(?:notepad|notebook|note pad|notes?)(?: file| app)?(?: there)?)?)?")
_RESEARCH = re.compile(
    r"(?:open (?:a |the )?(?:new )?tab and\s+)?(?:use my browser and\s+)?"
    r"(?:(?:do|make|run|perform|conduct|carry out|start|give me)\s+)?(?:a |an |some |the )?"
    r"(?P<depth>(?:deep|detailed|thorough|in[- ]depth|proper|full|quick|brief|short|simple)\s+)?(?:web |internet |online |browser )?"
    r"(?P<verb>research|search)\s+(?:on|about|over|into|regarding|for|of)\s+(?P<topic>.+?)" + _NOTEBOOK,
    re.IGNORECASE | re.DOTALL,
)


def _research(t: str) -> Command | None:
    m = _RESEARCH.fullmatch(t)
    if not m or (m["verb"].lower() == "search" and not m["depth"]):
        return None
    topic, browser = m["topic"].strip(" ,"), None
    topic = re.sub(r"^(?:a |the |this )?(?:topic|subject)(?: (?:of|on|about|called|named|is))? ", "", topic, flags=re.IGNORECASE)
    if b := re.search(rf"\s+(?:in|on|using|with|from)\s+(?:the |my )?({_BROWSER_WORDS}|browser)(?: browser)?$", topic, re.IGNORECASE):
        topic, browser = topic[: b.start()], apps.browser_key(b[1])
    # Anything with a further step in it is for the planner.
    if len(topic) < 3 or re.search(r"\b(?:then|and (?:write|send|open|email|mail|make|create|put|save|note|type|play|message|share|tell))\b|[.;]\s", topic, re.IGNORECASE):
        return None
    return Command("research", {"topic": topic, "depth": (m["depth"] or "").strip().lower(), "browser": browser})


def _letter(text: str) -> Command | None:
    """A chat message or an email. Only the politeness before it goes: its own words are kept."""
    while (shorter := _POLITE.sub("", text.strip())) != text:
        text = shorter
    if re.fullmatch(r"(?:yes )?send (?:it|this|that|(?:the|this|my) (?:message|mail|e-?mail|draft|text|reply))(?: now| please)?[.!?]?|send(?: now| please)?[.!?]?", text, re.IGNORECASE):
        return Command("send")
    if re.fullmatch(r"(?:yes )?(?:post|share|publish|tweet) (?:it|this|that|(?:the|this|my) (?:post|photo|picture|image|video|story|reel|tweet))(?: now| please)?[.!?]?|(?:post|publish)(?: now| please)[.!?]?", text, re.IGNORECASE):
        return Command("send", {"how": "post"})
    if mail := letters.email(text):
        return Command("email", {"to": mail.to, "subject": mail.subject, "body": mail.body, "exact": mail.exact, "app": mail.app, **({"told": True} if mail.told else {})})
    if note := letters.message(text):
        if not note.text:  # "open the channel general in Discord", "open the chat with Ravi in WhatsApp"
            note = replace(note, person=re.sub(r"^(?:(?:chat|conversation)s? (?:with|of)|channel|group|server)(?: (?:called|named))? (?=\S)", "", note.person, flags=re.IGNORECASE))
        if re.match(r"(?:me|us)\b(?: (?:back|to|home|there|over)\b|$)", note.text, re.IGNORECASE):
            return None  # "send me back to the list": the user wants to go there
        return Command("message", {"person": note.person, "text": note.text, "app": note.app, "ask_text": note.ask_text})
    return None


# Names in double quotes come from sense.py: they are the real names of things that are there.
_QUOTED = tuple((re.compile(pattern, re.IGNORECASE | re.DOTALL), action) for pattern, action in (
    (r'(?:(?P<button>right|double) )?click "(?P<name>[^"]+)"', "click_name"), (r'go to the "(?P<name>[^"]+)" tab', "tab"), (r'switch to "(?P<title>[^"]+)"', "switch_window"),
    (r'close "(?P<name>[^"]+)"', "close_app"), (r'(?P<do>minimize|maximize|restore) "(?P<name>[^"]+)"', "window"),
    (r'where is "(?P<name>[^"]+)"', "show_where"), (r'go to the "(?P<name>[^"]+)" field', "focus_field"), (r'clear (?P<mine>what you typed in )?the "(?P<field>[^"]+)" field', "clear_field"), (r'choose "(?P<text>[^"]+)" in the "(?P<field>[^"]+)" list', "choose_in"), (r'type "(?P<text>.+)" in the "(?P<field>[^"]+)" field', "type_in"), (r'write "(?P<text>.+)" over the "(?P<field>[^"]+)" field', "write_over"), (r'turn (?P<on>on|off) "(?P<name>[^"]+)"', "turn"),
))  # fmt: skip
_FIELD = r"(?:the |my |this )?(?P<field>[\w' -]{2,40}?) (?:field|box|bar|column|cell|input|textbox|text box|area|section|line)s?"
_LINES = r"(?:subject(?: line)?|recipients?|receivers?|cc|bcc|message body|body)"  # the lines of an email need no "field" behind them
_BOXES = r"(?:(?:first |last |full |user ?|company |middle )?name|surname|(?:phone|mobile)(?: number)?|e-?mail(?: address| id)?|city|town|street|zip(?: code)?|pin ?code|company|message|search|(?:to|two)(?= (?:just|please|type|write|put|enter|add)\b))"  # and what most forms have
_PLEASE = r",?\s+(?:(?:please|just|kindly|now|i (?:want|need) you to|can you|could you|would you)\s+)*"
_FILL = (
    re.compile(rf"(?:type|write|enter|put|fill|fill in|insert|add)\s+(?P<text>.+?)\s+(?:in|into|inside|on|to)\s+{_FIELD}", re.IGNORECASE | re.DOTALL),
    re.compile(rf"(?:in|into|on|under|as)\s+{_FIELD}{_PLEASE}(?:type|write|enter|put|fill in|insert|add)\s+(?P<text>.+)", re.IGNORECASE | re.DOTALL),
    re.compile(rf"(?:in|into|on|under|as)\s+(?:the |my )?(?P<field>{_LINES}){_PLEASE}(?:type|write|enter|put|fill in|insert|add)\s+(?P<text>.+)", re.IGNORECASE | re.DOTALL),
    re.compile(rf"(?:type|write|enter|put|fill in|insert|add)\s+(?P<text>.+?)\s+(?:in|into|under|as|to|on)\s+(?:the |my )?(?P<field>{_LINES})", re.IGNORECASE | re.DOTALL),
    re.compile(r"(?:type|write|enter|put|add|insert)\s+(?P<text>\S+(?: \S+){0,7}?)\s+(?:in|into|to|on)\s+the (?P<field>to|two|too)", re.IGNORECASE),
    re.compile(rf"(?:in|into|under)\s+(?:the |my )?(?P<field>{_BOXES}){_PLEASE}(?:type|write|enter|put|fill in|insert|add)\s+(?P<text>.+)", re.IGNORECASE | re.DOTALL),
    re.compile(r"fill(?: in)?\s+(?:the |my )?(?P<field>[\w' -]{2,40}?)(?: field| box)?\s+(?:with|as)\s+(?P<text>.+)", re.IGNORECASE | re.DOTALL),
    re.compile(r"(?:set|change)\s+(?:the |my )?(?P<field>[\w' -]{2,40}?)(?: field| box)\s+to\s+(?P<text>.+)", re.IGNORECASE | re.DOTALL),
    re.compile(r"enter\s+(?P<text>.+?)\s+as\s+(?:the |my )?(?P<field>[\w' -]{2,40}?)", re.IGNORECASE | re.DOTALL),
)
_ITEM = "one|link|video|item|chat|conversation|message|result|mail|email|option|button|photo|picture|image|file|folder|product|song|post|row|card|story|article|news|contact|person|name|line|entry|suggestion|app|icon"
_NTH_ITEM = re.compile(rf"(?:click|tap|press|open|play|select|choose|pick|go to|show|read|watch|start)(?: on| over| at| me)?\s+(?:the |that )?(?P<n>{_NTH}|\d+(?:st|nd|rd|th))(?:\s+(?:\w+\s+)?(?P<what>{_ITEM})s?|\s+(?P<other>[a-z]{{3,}}))?(?: (?:in|on|from) (?:the |this |my )?(?:list|page|screen|results?|left|right))?", re.IGNORECASE)
_TURN = re.compile(r"(?:turn|switch|put)\s+(?P<on>on|off)\s+(?:the |my )?(?P<name>[\w' /-]{2,40})|(?:turn|switch|put)\s+(?:the |my )?(?P<name2>[\w' /-]{2,40}?)\s+(?P<on2>on|off)|(?P<do>enable|disable|uncheck|tick|untick|check(?= .*\b(?:checkbox|check box|box|option|switch)$))\s+(?!(?:if|whether|for|how|what|when|where|who|why|with)\b)(?:the |my )?(?P<name3>[\w' /-]{2,40}?)(?: (?:checkbox|check box|box|option|switch))?", re.IGNORECASE)
_CHECK_SITE = re.compile(rf"(?:check|see|view|look at|get|have a look at|go through)(?: on)? (?:(?:my|the|all|new|latest|any) )*(?P<n>e-?mails?|mails?|inbox|{_SITE_NAMES})(?: (?:messages?|chats?|inbox|feed|page|account|website|site|app))?", re.IGNORECASE)
_SNAP = re.compile(r"(?:drag|move|snap|put|push|shift)\s+(?:the |this |that |my )?(?:window|app|screen|it)\s+(?:to|on|towards)?\s*(?:the )?(?P<side>left|right)(?: hand)?(?: side| half| corner)?(?: of (?:the |my )?screen)?", re.IGNORECASE)
_RENAME = re.compile(r"rename\s+(?:this|that|it|the)?(?:\s*(?:selected )?(?:file|folder|item|document))?\s*(?:to|as)\s+(?P<text>.+)", re.IGNORECASE)
_OTHER_CLICK = re.compile(r"(?P<button>right|double)[ -]click(?: on)?\s+(?:the |this |that |my )?(?P<name>[^\"]{2,60})", re.IGNORECASE)


_NUDGE = re.compile(
    r"(?:no,? )?(?:(?:click|tap|press)(?: on)?(?: the (?:one|thing))? (?:(?:just )?(?:a )?(?:little|bit|little bit|slightly) )?(?P<a>lower|higher|below|above|(?:further |more )?(?:down|up)|(?:more )?(?:to|on) the (?:left|right)|under)(?: (?:it|that|this|of it|of that))?"
    r"|(?:a )?(?:little|bit|little bit|slightly) (?P<b>lower|higher|(?:more )?to the (?:left|right)))")
_FORMATS = {
    "center": r"cent(?:er|re)", "bullets": r"bullet", "numbers": r"number", "heading 1": r"(?:heading|headline|title)(?: (?:one|1))?$", "heading 2": r"heading (?:two|2)|sub ?heading|subtitle", "heading 3": r"heading (?:three|3)",
    "normal": r"normal|plain", "double spacing": r"double", "wide spacing": r"1\.5|one (?:and a half|point five)", "single spacing": r"single", "justify": r"justif", "left": r"left", "right": r"right", "bigger": r"bigger|larger", "smaller": r"smaller",
}  # fmt: skip
_FORMAT = re.compile(
    r"(?:(?:make|turn|format|set|change|align|put) (?:it|this|that|the (?:text|selection|line|paragraph|title|words?|(?:line )?spacing))(?: (?:into|to|as|in|the))*(?: (?:a|an|the))? )?"
    r"(?P<how>(?:align(?:ed)? )?cent(?:er|re)(?:ed)?(?: aligned)?|(?:cent(?:er|re)|justify) (?:it|this|that|the text)|bullet(?: ?points?| list|ed list)|number(?:ed list| list)|(?:main )?(?:heading|headline)(?: (?:one|two|three|[123]))?|sub ?heading|normal text|plain text|"
    r"(?:double|single|1\.5|one point five|one and a half) (?:line )?spac(?:ing|ed)|(?:line )?spacing (?:to )?(?:double|single|1\.5)|double|single|1\.5|justified|left aligned|right aligned|align(?:ed)? (?:left|right)|(?:bigger|larger|smaller) text)")


_LABEL = r"(?P<field>caption|title|headline|description|bio|tagline|hashtags?|tags|location|comment)"
_SAYS = r"(?:[:,]| as| to| that says| which says| saying| with the (?:words|text))"
_LABELLED = tuple(re.compile(p, re.IGNORECASE | re.DOTALL) for p in (
    rf"(?:write|type|add|put|enter|give it|set|make)(?: down| in)? (?:the|my) {_LABEL}{_SAYS}? (?P<text>.+)",
    rf"(?:write|type|add|put|enter|give it|set) an? {_LABEL}(?:[:,]| that says| which says| saying| with the (?:words|text)) (?P<text>.+)",
    rf"(?:the|my) {_LABEL} (?:should|must|shall|has to|needs to|will) (?:be|say|read):? (?P<text>.+)"))
_NO_WORDS = re.compile(r"(?:about|for|of|in|into|on|under|with|from|by|and|so|then|there|here|please|now|again|yourself|field|box|too|bigger|smaller|bold|short(?:er)?|long(?:er)?|wrong|missing|not|too)\b"
                       r"|.*\b(?:and|then) (?:please )?(?:post|share|send|publish|save|submit|click|press)\b", re.IGNORECASE | re.DOTALL)


def labelled(text: str) -> tuple[str, str] | None:
    """"Write the caption Good morning": the box and the exact words for it. None if the words are only described ("a caption about rain")."""
    t = re.sub(r"^(?:(?:please|now|okay|ok|and|then|just|later)[, ]+)+", "", text.strip().rstrip("."), flags=re.IGNORECASE)
    m = next((m for p in _LABELLED if (m := p.fullmatch(t))), None)
    if m is None or _NO_WORDS.match(m["text"]):
        return None
    return m["field"].lower(), m["text"].strip().strip('"“”')


def _field_name(said: str) -> str:
    """The "To" line of an email is heard as "two" or "tool"."""
    low = " ".join(said.lower().split())
    if re.fullmatch(r"to|two|too|tool|2|(?:the )?(?:recipients?|receivers?)", low):
        return "To"
    return {"subject line": "Subject", "subject": "Subject", "cc": "Cc", "bcc": "Bcc", "body": "Message Body", "message body": "Message Body", "title of the email": "Subject", "title of the mail": "Subject"}.get(low, said.strip())


_DESTINATION = re.compile(
    rf"(?:in|into|on)\s+(?:the |my )?(?P<field>terminal|(?:to|too|two|2|tool|cc|bcc|recipients?)(?: section| line| field| box)?)"
    rf"{_PLEASE}(?:type|write|put|enter|add|insert)(?:[.,:]?\s+(?P<text>.+))?", re.IGNORECASE | re.DOTALL)
_OLDER_TAB = re.compile(
    r"(?:(?:hold|old) )?(?:open|show|find|go to|switch to|go back to) (?:the |an? |my )?"
    r"(?:(?:older|old|existing|already open|earlier) tabs?|tabs? in (?:the )?(?:same|current) browser)"
    r"(?: in (?:the )?(?:same|current) browser)?(?:[ ,.]+(?:a )?(?:called|call|named)(?: as| is)? (?P<name>.+))?", re.IGNORECASE)


_COMPOSE = re.compile(
    r"(?:(?:here|too|to|two|in the to (?:field|section))[, ]+)*(?:i(?:'m| am|’m) writing|open|compose|draft|start|write)"
    r" (?:a |an |the )?(?:new )?(?:email|e-mail|mail)(?: draft)?"
    r"(?:[, ]+(?:(?:and |then )?(?:write |type )?(?:in|into) (?:the )?(?:to|two) (?:section|field)[, ]+"
    r"(?:(?:you need to |i want you to )?(?:type|put|write) )?(?:to )?|to |and (?:type|write) (?:to )?)(?P<to>.+))?",
    re.I)


_POLITE_START = re.compile(r"^(?:(?:can|could|will|would) you |please |just |now |i want you to |i want to (?=watch|listen))+", re.IGNORECASE)


def _workflow(t: str) -> Command | None:
    low = " ".join(t.lower().split())
    if trip := travel.interpret(t):
        return Command(*trip)
    if music := media.interpret(_POLITE_START.sub("", t)):
        return Command(*music)
    if re.fullmatch(r"click (?:on )?g ?mail", low):
        return Command("click_name", {"name": "Gmail", "kind": ""})
    if m := re.fullmatch(r"(?:fill(?: in| out)?|complete) (?:the |this )?(?:visible fields|form)(?: with (.+))?", t, re.I):
        values = {}
        if m[1]:
            for piece in re.split(r",\s*(?:and )?|\s+and\s+", m[1], flags=re.I):
                pair = re.fullmatch(r"([\w -]{1,40}?)\s*(?:=|:| as | is )\s*(.{1,250})", piece, re.I)
                if not pair or pair[1].casefold() in values:
                    return None
                values[pair[1].casefold()] = pair[2]
        return Command("form", {"values": values})
    if re.fullmatch(r"(?:again[, ]+)?(?:reopen|restore|open|bring back|go back to) (?:the |that )?same browser(?: window)?(?: again)?", low):
        return Command("restore_browser")
    if m := re.fullmatch(r"scroll (?:a )?(?:go )+(up|down|left|right)", low):
        return _scroll("scroll " + m[1])
    if re.fullmatch(r"(?:in |and )?(?:go to|move to|focus|click on|go back to) (?:the )?subject(?: (?:line|field|box|section))?(?:[, ]+(?:the )?(?:second|2nd) (?:row|column|field))?", low):
        return Command("focus_field", {"name": "Subject"})
    if re.fullmatch(r"(?:(?:go to|focus|click on) )?(?:the )?(?:second|2nd) (?:row|column)", low):
        return Command("draft_second")
    if m := _COMPOSE.fullmatch(t):
        to = (m["to"] or "").strip(" ,.")
        if not re.search(r"\b(?:saying|about|regarding|subject|body|message|says|sends?|telling|asking|that|with|and|then|for)\b", to, re.I) and len(to.split()) <= 16:
            return Command("compose", {"to": to})
    if re.match(r"^(?:(?:schedule|create|add|set up|setup|book|plan|make) (?:a |an |the |my )?(?:(?:google )?calendar(?: event| appointment| meeting)?|event|meeting|appointment|reminder in (?:my )?calendar)\b|schedule .+ (?:on|in) (?:my |the )?(?:google )?calendar\b)", low):
        return Command("calendar_event", {"text": t})
    if goal := question_intent.interpret(t):
        return Command(*goal)
    return None


def directed(text: str) -> Command | None:
    """Keep a named destination and its payload together before spelling or fuzzy matching."""
    t = _clean(text)
    if workflow := _workflow(t):
        return workflow
    if m := _OLDER_TAB.fullmatch(t):
        return Command("tab", {"name": m["name"] or "", "current_only": True})
    if m := _DESTINATION.fullmatch(t):
        field_name = re.sub(r" (?:section|field|line|box)$", "", m["field"], flags=re.IGNORECASE)
        words = (m["text"] or "").strip()
        if field_name.lower() == "terminal":
            return Command("type_in", {"field": "Terminal", "text": words})
        words = re.sub(r"^(?:(?:uh|um|er)[, ]+)*(?:(?:it )?to\s+)?", "", words, flags=re.IGNORECASE)
        return Command("type_in", {"field": _field_name(field_name), "text": words})
    if m := re.fullmatch(r"(?:type|write|put) (.+?) (?:in|into) (?:the |my )?terminal", t, re.IGNORECASE | re.DOTALL):
        return Command("type_in", {"field": "Terminal", "text": m[1]})
    return None


def _general(t: str) -> Command | None:
    """Actions that work in every program: a named field, a switch, the third of something, the other mouse button."""
    for pattern, action in _QUOTED:
        if m := pattern.fullmatch(t):
            args: dict[str, object] = {k: v for k, v in m.groupdict().items() if v}
            if "on" in args:
                args["on"] = str(args["on"]).lower() == "on"
            return Command(action, args)
    if re.fullmatch(r"(?:show|put|display|give)(?: me)?(?: the)? numbers?(?: on (?:the |my )?(?:screen|everything|it))?|numbers|what can i click(?: here)?|number everything", t, re.IGNORECASE):
        return Command("numbers")
    if m := re.fullmatch(r"(?:click|tap|press|open|choose|select)?(?: on)?\s*(?:the )?number (?P<n>\d{1,2}|\w+)|(?:click|tap|choose|select)(?: on)? (?P<n2>\d{1,2})", t, re.IGNORECASE):
        n = m["n"] or m["n2"]
        if n.isdigit() or n.lower() in _ORDINALS:
            return Command("click_number", {"n": int(n) if n.isdigit() else _ORDINALS[n.lower()]})
    low = t.lower()
    if re.fullmatch(r"(?:no |wait |oops )?go back,? (?:and |then )?(?:delete|erase|remove|clear) (?:everything|all|it|that|all of it)", low):
        return Command("clear_draft", {"ask": True, "mine": True})  # it takes words back; it must not leave the page they are on
    if m := _CANCEL_DRAFT.fullmatch(low):
        return Command("cancel_draft", {"verb": m["verb"], "app": m["what"] if m["verb"] == "close" and not m["draft"] else ""})
    if m := _REMOVE_PERSON.fullmatch(t):
        return Command("remove_person", {"name": m["name"].strip(" \"“”'"), "line": _field_name(m["line"] or "") if m["line"] else ""})
    if m := _WRITE_OVER.fullmatch(t):
        return Command("write_over", {"text": m["text"].strip(" \"“”'"), "field": _field_name(m["line"])})
    if re.fullmatch(r"(?:clear|empty|erase|wipe)(?: out)? (?:the |my |this )?(?:message|e-?mail|mail)(?: text| body)?", low):
        return Command("clear_field", {"field": "Message Body", "mine": False})
    if m := _CLEAR_FIELD.fullmatch(t):
        said = (m["line"] or m["field"]).strip()
        if m["line"] or _field_name(said) == "To" or not re.search(rf"\b(?:{_NTH}|this|that|whole|entire|every|all|text|message|current|chat|type|typing|input|writing)\b", said, re.IGNORECASE):
            return Command("clear_field", {"field": _field_name(said), "mine": bool(m["who"])})
    if re.fullmatch(r"(?:yes )?(?:do (?:it|that)|go ahead|(?:click|press|open|select|tap|choose)(?: on)? (?:it|that|that one|that thing))", low):
        return Command("do_shown")
    if m := _NUDGE.fullmatch(low):
        where = m["a"] or m["b"]
        side = next(s for s, words in (("down", "low|below|down|under"), ("up", "high|above|up|over"), ("left", "left"), ("right", "right")) if re.search(words, where))
        return Command("nudge", {"side": side, "little": bool(re.search(r"\b(?:bit|little|slightly)\b", low))})
    if m := _FORMAT.fullmatch(low):
        return Command("format", {"how": next(how for how, pattern in _FORMATS.items() if re.search(pattern, m["how"]))})
    if _TAKE_BACK.fullmatch(low):
        return Command("take_back")
    if m := _CLEAR_DRAFT.fullmatch(low):
        return Command("clear_draft", {"mine": True} if m["who"] else {})
    if m := _DELETE_FOR.fullmatch(low) or _DELETE_MESSAGE.fullmatch(low):
        scope = m["scope"] or ""
        return Command("delete_message", {"scope": "me" if scope in ("me", "myself") else "everyone"} if scope else {})
    if re.fullmatch(r"(?:delete|remove)(?: (?:it|that|this|that one|this one))?", low):
        return Command("delete_what")
    if m := _SECTION.fullmatch(t):
        return Command("click_name", {"name": m["name"] or m["name2"], "kind": ""})
    if (m := _FOCUS_FIELD.fullmatch(t)) and (_field_name(m["field"] or m["line"]) == "To" or not _NOT_A_NAME.search(m["field"] or m["line"])):
        return Command("focus_field", {"name": _field_name(m["field"] or m["line"])})
    if m := _WRITE_IT_THERE.fullmatch(t):
        text = _POLITE.sub("", m["text"].strip())
        said = m["field"] or m["line"]
        return Command("type_in", {"text": text, "field": _field_name(said)}) if said else Command("type", {"text": text})
    if m := _GO_BACK.fullmatch(low):
        return Command("go_back", {"what": "tab" if "tab" in (m["what"] or m["what2"] or "") else "window"})
    if m := _REDRAFT.fullmatch(t):
        return Command("redraft", {"text": (m["text"] or m["text2"]).strip(" \"“”")})
    if m := re.fullmatch(r"replace that with (.+)", t, re.IGNORECASE | re.DOTALL):
        return Command("retype", {"text": m[1]})
    if (m := _OTHER_CLICK.fullmatch(t)) and t.lower() not in _CLICK_HERE and not _AT_THE_POINTER.fullmatch(t):
        return Command("click_name", {"name": m["name"], "button": m["button"].lower()})
    for pattern in _FILL:
        if (m := pattern.fullmatch(t)) and not _CHAINED.search(m["text"].lower()) and not re.search(r"\b(?:form|details|this|everything|application)\b|^(?:the|that|my|a)$", m["field"], re.IGNORECASE):
            return Command("type_in", {"text": m["text"].strip(" \"'“”"), "field": _field_name(m["field"])})
    if (m := _NTH_ITEM.fullmatch(t)) and not re.search(r"\btabs?\b", t, re.IGNORECASE) and not (m["other"] and m["n"].lower() in ("one", "two", "three", "four", "five", "six", "seven", "eight", "top")) and (m["what"] or not re.match(r"go to|show|read|start|play|watch" if m["other"] else r"go to|show|read|start", t, re.IGNORECASE)):
        n = m["n"].lower()
        what = (m["what"] or "").lower()
        if not (what in ("link", "result", "option") and n in _ORDINALS and _browser(t)):  # those of a search page
            return Command("click_nth", {"n": -1 if n == "last" else _ORDINALS.get(n) or int(re.sub(r"\D", "", n)), "what": "" if what == "one" else what})
    if (m := _ROW_FROM.fullmatch(t)) and not re.search(r"\b(?:and|then)\b", m["who"], re.IGNORECASE):
        return Command("open_row", {"what": m["what"].lower(), "who": re.sub(r"(?:,.*| for me| please| would you| now)+$", "", m["who"], flags=re.IGNORECASE).strip(" \"“”'")})
    if m := _SNAP.fullmatch(t):
        return Command("press", {"keys": f"win+{m['side'].lower()}"})
    if m := _RENAME.fullmatch(t):
        return Command("rename", {"text": m["text"].strip(" \"'“”.")})
    if m := _CHECK_SITE.fullmatch(t):
        return Command("open_app", {"name": "email" if re.match(r"(?:e-?)?mail|inbox", m["n"], re.IGNORECASE) else m["n"]})
    if (m := _TURN.fullmatch(t)) and not re.search(r"\b(?:volume|sound|and|then|laptop|computer|pc)\b|^put on (?:some|a|the|any)?\s*(?:\w+ )?(?:music|songs?|videos?|movies?|playlist)\b", t, re.IGNORECASE):
        on = (m["on"] or m["on2"] or "").lower() == "on" or (m["do"] or "").lower() in ("enable", "check", "tick")
        return Command("turn", {"name": (m["name"] or m["name2"] or m["name3"]).strip(), "on": on})
    return None


# The words that were typed and not sent yet. "Clear the chat" is something else, and never done.
_DRAFT = r"(?:unsent |typed |whole |entire |current )*(?:text|draft|words|message box|text box|box|field|input|typing)"
_CLEAR_DRAFT = re.compile(
    rf"(?:erase|clear|delete|remove|wipe|empty)(?: out)? (?:everything|(?:all(?: of)? )?(?:the |my |this |that )?{_DRAFT}|it all|all(?: of (?:it|this|that))?|"
    rf"(?:everything |all |what(?:ever)? |the (?:words|text) )?(?:that )?(?P<who>i|you|i've|you've|we) (?:have )?(?:just )?(?:wrote|written|write|typed|type|entered|put|added)|everything (?:from |in )(?:here|there|the {_DRAFT}))(?: (?:again|completely|here|there))?|(?:erase|clear|empty)(?: (?:it|this|that))?|discard (?:the |my |this )?(?:draft|text)"
)
_WROTE = r"(?:that |which )?(?P<who>(?:you|i|we)(?: have| had|'ve)?(?: just)? (?:wrote|written|write|typed|type|entered|put|added|filled)(?: in)?) "
_CLEAR_FIELD = re.compile(
    rf"(?:erase|clear|delete|remove|wipe|empty)(?: out)? (?:(?:everything|all|anything|whatever|what|the (?:text|words?|names?|address(?:es)?|people|recipients?))(?: of it)? )?(?:{_WROTE})?"
    rf"(?:(?:is |are )?(?:in|into|from|inside|on) )?(?:the |my )?(?:(?P<line>{_LINES})|(?P<field>[\w' -]{{2,30}}?) (?:field|box|section)s?)(?: (?:of|in) (?:the |this )?(?:e-?mail|mail|form|page))?", re.IGNORECASE)
_CANCEL_DRAFT = re.compile(r"(?P<verb>cancel|discard|close|abandon|throw away|delete)(?: (?:the|this|that|my))?(?: (?:new|current|whole))? (?:(?P<draft>draft(?: e-?mail| mail)?|(?:e-?mail|mail) draft|compose window|(?:new )?email i am writing)|(?P<what>e-?mail|mail))(?: window)?")
_TAKE_BACK = re.compile(r"undo (?:(?:what|everything|whatever) (?:you|i) (?:have |'ve )?(?:just )?(?:did|done|typed|wrote|written|entered|added)|(?:your|the|my) last (?:change|action|step|thing))|take (?:that|it) back|remove what (?:you|i) (?:have )?(?:just )?(?:added|entered)")
_REMOVE_PERSON = re.compile(
    r"(?:remove|delete|take(?: out)?|erase|drop) (?!(?:everything|all|anything|whatever|what|the (?:text|words?|names?|address(?:es)?|people|recipients?)|this|that|it|him|her|them)\b)(?P<name>[^\s].{1,60}?)(?: out)? (?:from|of|in) (?:the |your |my )?"
    r"(?:(?P<line>to|two|cc|bcc|recipients?)(?: (?:line|field|section|list|box))?|(?:this |my )?(?:e-?mail|mail|draft))", re.IGNORECASE)
_WRITE_OVER = re.compile(r"(?:change|set|make|update|replace|rewrite|correct) (?:the |my )?(?P<line>subject(?: line)?|message body|body|title of (?:the )?(?:e-?mail|mail))(?: (?:to|as|with|into))? (?P<text>.+)", re.IGNORECASE)
_ROW_FROM = re.compile(  # one line of a list, told by who it is from or what it is about
    r"(?:open|click(?: on)?|show(?: me)?|go to|select|tap(?: on)?)(?: up)? (?:the |that |my )?(?:(?:last|latest|newest|new|unread|first) )?(?P<what>e-?mail|mail|message|conversation|thread)s? (?:(?:that (?:is|came) |which (?:is|came) |i got )?(?:from|by)|about|called|titled|with the subject) (?:the |my )?(?P<who>.{2,60})", re.IGNORECASE)
_FOCUS_FIELD = re.compile(
    rf"(?:go|come|move|get|jump|switch|return)(?: back| over)? (?:to|into|in) (?:the |my )?(?:(?P<field>[\w' -]{{2,30}}?) (?:field|box|section|input|line)|(?P<line>{_LINES}))(?: (?:of|in) (?:the |this |my )?(?:e-?mail|mail|form|page|message|draft))?", re.IGNORECASE)
_WRITE_IT_THERE = re.compile(  # first the words, then what to do with them
    rf"(?P<text>\S+(?: \S+){{2,}}?)[.,;!]\s+(?:and |then |so |now |please |just )*(?:type|write|put|enter|note) (?:it|this|that)(?: down)? (?:there|here|in(?:to)? there|(?:in|into|as) (?:the |my )?(?:(?P<line>{_LINES})|(?P<field>[\w' -]{{2,30}}?) (?:field|box|section)))", re.IGNORECASE | re.DOTALL)
_FOR = r"(?: for (?P<scope>me|myself|everyone|everybody|all|both of us))"
_DELETE_FOR = re.compile(rf"(?:delete|remove|unsend) (?:it|that|this|that one|this one){_FOR}")
_DELETE_MESSAGE = re.compile(
    r"(?:delete|remove|unsend|take back|undo sending)(?: (?:the|my|that|this))?(?: (?:last|latest|previous|recent))?(?: (?:sent|outgoing))? message(?: (?:i|you|we)(?: have|'ve)? (?:just )?sent)?(?: from (?:the |this )?chat)?" + _FOR + r"?|unsend (?:it|that|this)|take back (?:it|that|this)"
)
_WHERE_WAS = r"(?: (?:where|that|which)? ?(?:i|we|you) (?:was|were|had|opened)(?: (?:in|on|at|using|open|before|just now|earlier))*)?(?: (?:before|again|please))?"
_GO_BACK = re.compile(
    rf"(?:(?:go|come|switch|move|get|take me|bring me|return|jump) (?:back )?(?:to )?|back to |open )(?:the |my |that )?(?:very )?(?:same|previous|earlier|last|original|old|other)(?: (?:one|browser|chrome|web|opened|open))* (?P<what>tab|window|app|screen|program){_WHERE_WAS}"
    rf"|(?:go|come|switch|take me|bring me|get) (?:back )?to (?:the |my )?(?P<what2>tab|window)(?= ).*\b(?:was|were|had)\b.*"
    r"|(?:go|take me|bring me|get) back(?: to)? where (?:i|we) (?:was|were)(?: before)?", re.IGNORECASE)
_REDRAFT = re.compile(
    r"(?:change|correct|edit|rewrite|replace(?! that\b)) (?:it|that|the (?:text|draft|message|words))(?: (?:to|with|into|as)) (?P<text>.+)|make (?:the (?:text|draft|message)) (?P<text2>.+)", re.IGNORECASE | re.DOTALL)
_HANDS = re.compile(r"\W*(?:please )?(?:double |right )?(?:click|tap|press|tick|select|choose)\b", re.IGNORECASE)


def _one(text: str) -> Command | None:
    if said := sayings.meant(_clean(text)):
        return Command(said[0].rstrip("!"), said[1], "browser" if said[0].endswith("!") else "")
    if target := directed(text):
        return target
    if not _HANDS.match(text) and not text.startswith(("click \"", "type \"")) and (found := _letter(text)):
        return found
    if _OKAY.fullmatch(text):  # here "okay" is no politeness, but the button
        return Command("click_name", {"name": "OK", "kind": ""})
    t = text.strip(" .!?") if text.lower().strip(" .!?") in _KEY_NAMES else _clean(text)  # "search now": here "now" belongs to it
    low = t.lower()
    if low not in _KEY_NAMES and (key := key_wish(t)):
        return key
    if m := _ONLY_NTH.fullmatch(low) or _ONLY_NTH.fullmatch(text.lower().strip(" .!?")):  # "first one", after the list was looked at
        return Command("click_nth", {"n": -1 if m["n"] == "last" else _ORDINALS[m["n"]], "what": "" if m["what"] == "one" else m["what"]})
    if m := _NEXT_BUTTON.fullmatch(t):
        return Command("click_name", {"name": (m["name"] or m["alone"]).lower(), "kind": (m["kind"] or "").strip().replace("option", "")})
    if _COMBINATION.fullmatch(t):
        return Command("press", {"keys": "+".join(low.replace("control", "ctrl").split())})
    if low not in _KEY_NAMES and low not in _BROWSER_KEYS and (found := _general(t)):
        return found
    if not re.match(r"type\b", low) and (found := _windows(t) or _browser(t) or _profile(t) or _scroll(low) or _research(t)):
        return found

    if low in _KEY_NAMES:
        return Command("press", {"keys": _KEY_NAMES[low]})
    if low in _BROWSER_KEYS:
        return Command("press", {"keys": _BROWSER_KEYS[low]}, "browser")
    if low in _CLICK_HERE:
        return Command("click_here", {"button": _CLICK_HERE[low]})
    if m := _AT_THE_POINTER.fullmatch(t):
        how = (m["how"] or "").strip().lower()
        return Command("click_here", {"button": "right" if how == "right" else "double" if how == "double" or (m["n"] or "") in ("twice", "two times") else "left"})
    if low in _AGAIN:
        return Command("again", {"how": _AGAIN[low]})

    m = re.fullmatch(r"press\s+([\w+\- ]{1,40})(?:\s+(\d+)\s+times)?", low)
    if m:
        keys = m[1].strip()
        if keys.replace(" ", "") in VK:
            keys = keys.replace(" ", "")  # "page down" -> "pagedown"
        elif "+" not in keys:
            keys = "+".join(keys.split())  # "ctrl shift t" -> "ctrl+shift+t"
        if all(k.strip() in VK for k in keys.split("+")):
            return Command("press", {"keys": keys, "times": int(m[2] or 1)})

    m = _CLICK_NAME.fullmatch(t)
    # "open" and "go to" mean apps and sites, unless the words say it is a tab or a menu.
    if m and (m["kind"] or not re.match(r"open|go to|select|choose", low)):
        name = m["name"].strip()
        if len(name.split()) <= 5 and not _NOT_A_NAME.search(name):
            return Command("click_name", {"name": name, "kind": (m["kind"] or "").lower().replace(" ", "")})

    m = re.fullmatch(r"type\s+(.+)", t, re.IGNORECASE | re.DOTALL)
    if m and m[1][0] not in "\"'" and _CHAINED.search(low):
        return None  # "type hello and press enter" is two steps
    if m:
        words = m[1].strip()
        if len(words) > 1 and words[0] == words[-1] and words[0] in "\"'" and words[0] not in words[1:-1]:
            words = words[1:-1]  # type "hello" -> hello; quotes inside the text stay
        return Command("type", {"text": words})

    m = re.fullmatch(
        rf"(?:open|go to)\s+(?P<site>{_SITES})\s+and\s+(?:search|look up|find)\s+(?:for\s+)?(?P<q>.+?)(?:\s+there)?",
        low,
    ) or re.fullmatch(
        rf"(?:search|look up|find)\s+(?:for\s+)?(?P<q>.+?)\s+(?:on|in)\s+(?P<site>{_SITES})", low
    )
    if m and not _CHAINED.search(m["q"]):
        query = urllib.parse.quote_plus(t[m.start("q") : m.end("q")])
        return Command("open_url", {"url": _SITE_SEARCH[m["site"]] + query, "browser": None})

    m = re.fullmatch(rf"open\s+({_BROWSER_WORDS})\s+and\s+(?:search|google|look up)\s+(?:for\s+)?(.+)", low)
    if m and not _CHAINED.search(m[2]):
        return Command("web_search", {"query": t[m.start(2):].strip(), "browser": apps.browser_key(m[1])})

    m = re.fullmatch(
        rf"(?:search|google|look up)\s+(?:(?:on|in) google\s+)?(?:for\s+)?(.+?)(?:\s+(?:on|in)\s+({_BROWSER_WORDS}|google))?",
        low,
    )
    if m and not _CHAINED.search(m[1]):
        browser = apps.browser_key(m[2]) if m[2] and m[2] != "google" else None
        query = t[m.start(1):m.end(1)].strip().strip('"')
        return Command("web_search", {"query": query, "browser": browser})

    m = re.fullmatch(
        rf"(?:open|go to|visit)\s+(\S+\.[a-z]{{2,}}\S*)(?:\s+(?:on|in)\s+({_BROWSER_WORDS}))?", low
    )
    if m:
        url = t[m.start(1) : m.end(1)]
        return Command("open_url", {"url": url, "browser": apps.browser_key(m[2]) if m[2] else None})

    m = re.fullmatch(r"(?:switch to|go to|focus)\s+(?:the\s+)?(.+?)(?:\s+window)?", low)
    if m and not re.search(r"\b(and|then|tab)\b", m[1]):
        return Command("switch_window", {"title": t[m.start(1):m.end(1)]})

    m = re.fullmatch(
        r"(?:open|launch|start|run)\s+(?:the\s+|a\s+|an\s+|my\s+)?(.+?)"
        r"(?:\s+(?:app|application|browser))?",
        low,
    )
    if m and len(m[1].split()) <= 4 and not re.search(r"\b(and|then|search|with|in|on|to|for)\b", m[1]):
        return Command("open_app", {"name": t[m.start(1):m.end(1)]})
    return None


_TAB_OF = re.compile(rf"(?P<what>(?:{_GO}|click(?: on)?|close) (?:the |my |a )?(?:[\w.'-]+ ){{1,4}}tab) (?:of|in|on|from) (?:the |my )?(?P<browser>{_BROWSER_WORDS})(?: browser)?", re.IGNORECASE)
# "In the fifth chat, click on fifth chat": who thinks aloud says the place twice
_WHERE_FIRST = re.compile(r"(?:in|on|at|from|to) (?:the |my |that )?(?P<where>[\w' -]{2,40}?),? (?P<what>(?:(?:please|just) )?(?:click|tap|open|press|select|choose|go to|play|close|show)\b.+)", re.IGNORECASE)


def said_once(text: str) -> str:
    """"In the fifth chat, click on fifth chat" is "click on fifth chat"."""
    m = _WHERE_FIRST.fullmatch(_clean(text))
    return m["what"] if m and set(names.plain(m["where"]).split()) <= set(names.plain(m["what"]).split()) else text


_TYPES_UH = re.compile(r"^(\W*(?:(?:please|now|okay|ok|just|so|and|then|yeah)\b[\s,]*)*(?:type|write)(?: in| down)?),? (?!uh,? (?:oh|huh)\b)(?:(?:u+h+m*|u+m+|erm+|hmm+)\b[\s,.]*)+(?=\w)", re.IGNORECASE)


def parse(text: str) -> list[Command] | None:
    """Return the commands if every part of the request is an instant command."""
    found = _parsed(text)
    if found and found[-1].action == "type" and re.search(r"\?[\s\"”]*$", text) and len(words := str(found[-1].args.get("text") or "").split()) > 2 and names.plain(text).endswith(names.plain(" ".join(words))):
        found[-1] = Command("type", {**found[-1].args, "text": f"{found[-1].args['text']}?"}, found[-1].only_in)  # who dictates a question wants its mark too
    return found


def _parsed(text: str) -> list[Command] | None:
    text = sayings.plainer(_TYPES_UH.sub(r"\1 ", text))
    if (praised := sayings.without_praise(text)) != text and (found := _parse(praised)):  # "okay good, scroll down a bit"
        return found
    if (found := _parse(text)) is None and names.plain(ordered := sayings.straight(text)) != names.plain(text):
        found = _parse(ordered)
    elif found and len(found) == 2 and (ordered := sayings.straight(text)) != text and len(once := _parse(ordered) or []) == 1:  # "the third video, play that one" is not two videos
        found = once
    if found is None or len(found) == 1 or len(found) == 2 and found[0].action == found[1].action:
        if said := _corrected(text):
            return _parse(said)
    if found is None:
        for before, after in sayings.halves(text):  # two orders without a pause between them
            if (first := _parse(before)) and all(_everywhere(c) for c in first) and (second := parse(after)):
                return first + second
    if _new_tab_once(text):
        found = found[:1] if found else found
    return (_parse(behind) if (behind := _without_remark(text)) else None) or found


def _without_remark(text: str) -> str:
    """The order in "that's the wrong page, go back". Only what is the same everywhere: with a thing of a page in it ("hide them", "the red
    layer") the remark says what is meant, and is needed."""
    said = sayings.plainer(behind) if (behind := sayings.without_remark(text)) else ""
    if not said or re.search(r"\b(?:it|them|that|those|these|this|there|he|she)\b", re.sub(r"^(?:please |just )*(?:undo|close) (?:it|that|this)$|\bthis (?:tab|window|page)\b|(?<=make )it(?= (?:loud|quiet|soft|big|small|bright|dark))|^(?:turn it (?:up|down)|(?:refresh|reload|mute|unmute|pause|skip|save|print|lock) it)\b|^take (?:it|that) back$", "", said, flags=re.IGNORECASE), re.IGNORECASE):
        return ""
    commands = _parse(sayings.plainer(said)) or []
    if any(c.action in ("play", "web_search") for c in commands) and names.plain(text).startswith(names.plain(said)):
        return ""  # "play Rain, it is falling": the rest may belong to the title
    return said if commands and all(_everywhere(c) for c in commands) else ""


def _everywhere(command: Command) -> bool:
    name = str(command.args.get("name") or "")
    if command.action in ("open_app", "close_app", "window"):
        return not name and command.action != "open_app" or sayings.known(name)
    return command.action in ("take_back", "press", "scroll", "volume", "mute", "brightness", "media", "play", "web_search", "open_url", "open_folder", "open_tab", "click_nth", "tab")


def _corrected(text: str) -> str:
    """"Open Word, no wait, open Excel", "scroll down, no, up", "open YouTube, sorry, I mean Gmail": what was said last counts. "" if nothing was taken back."""
    if not (said := sayings.corrected(text)):
        return ""
    before, after = said
    first = _parse(before)
    if (not first and len(before.split()) < 6 or first and len(first) == 1) and (verb := re.match(r"(?:(?:please|can you|could you) )*(?:go to|switch to|search for|look for|click on|[a-z]+)(?: the| my| a)? (?=\w)", before.strip(), re.IGNORECASE)):
        meant = _parse(short := verb[0] + re.sub(r"^(?:the|my|a) ", "", after, flags=re.IGNORECASE))
        if meant and len(meant) == 1 and (not first or first[0].action in ("click_nth", "switch_window", meant[0].action)) and not re.match(rf"(?:{'|'.join(_VERBS_THAT_BEGIN)})\b", after, re.IGNORECASE):
            return short
    return after if _parse(after) and re.match(rf"(?:please )?(?:{'|'.join(_VERBS_THAT_BEGIN)})\b", after, re.IGNORECASE) else ""


_VERBS_THAT_BEGIN = ("open", "close", "go", "click", "scroll", "search", "play", "press", "minimi[sz]e", "maximi[sz]e", "switch", "start", "show", "copy", "paste", "undo", "select", "type", "make", "set", "turn", "mute", "stop", "pause")


def _new_tab_once(text: str) -> str:
    """"New tab, open a new tab": the same wish, said twice."""
    return m[1] if (m := re.fullmatch(r"\W*(?:a )?new tab[\s,.]+((?:please |just )*(?:open|give me|make) (?:a|one) new tab)\W*", text, re.IGNORECASE)) else ""


_WRITES = r"(?:type|write|put|enter|add|insert)"
_LINE = r"(?:the |my )?(?:to|two|too|cc|bcc|subject(?: line)?|(?:message |mail |email )?(?:body|message)|recipients?)(?: (?:field|box|line|section))?"
_NEXT_LINE = re.compile(rf"(?:[.,;]\s*(?:(?:and|then)\s+)*|\s+(?:(?:and|then)\s+)+)(?=(?:in|into|on|under)\s+{_LINE}[, ]+(?:(?:please|just|you can)\s+)*{_WRITES}\b)", re.IGNORECASE)
_LINE_BEHIND = re.compile(rf"(?:{_WRITES}\s+)?(?P<text>\S.*?)\s+(?:in|into|to|on|under|as)\s+(?P<field>{_LINE})(?:[.,;]?\s*(?:(?:and|then)\s+)*(?=\S)|$)", re.IGNORECASE)


def lines_in_a_row(text: str) -> str:
    """Several lines of one email in one breath: "write maple@example.com in the to and lunch in the subject". "" if it is not that."""
    t = _clean(text)
    if '"' in t:
        return ""
    parts = [p for p in _NEXT_LINE.split(t) if p.strip()]
    if len(parts) > 1:
        done = [parse_one[0] for p in parts if (parse_one := _parse(p)) and len(parse_one) == 1]
        if len(done) == len(parts) and all(c.action in ("type_in", "compose") for c in done):
            return " then ".join(p if c.action == "compose" else f'type "{c.args["text"]}" in the "{c.args["field"]}" field' for p, c in zip(parts, done))
        return ""
    if not re.match(rf"{_WRITES}\b", t, re.IGNORECASE):
        return ""
    found, at = [], 0
    while m := _LINE_BEHIND.match(t, at):
        found.append((m["text"], _field_name(re.sub(r"^(?:the|my) | (?:field|box|line|section)$", "", m["field"], flags=re.IGNORECASE))))
        at = m.end()
    fields = [f for _, f in found]
    if at < len(t) or len(found) < 2 or len(set(fields)) < len(fields) or any(len(x) > 300 for x, _ in found):
        return ""
    return " then ".join(f'type "{x}" in the "{f}" field' for x, f in found)


def in_order(text: str) -> str:
    """The order in the words Sky uses itself, if people said it in another way: without praise before it, a word said twice or "again" behind it."""
    if not re.search(r"[\"“”]", text):
        if row := lines_in_a_row(text):
            return row
        for said in (_new_tab_once(text), _corrected(text), sayings.without_praise(text), sayings.straight(sayings.plainer(text)), _without_remark(text)):
            if said and names.plain(said) != names.plain(text) and _parse(said):
                return said
    return text


_THESE_TWO = re.compile(r"(?:put|show|arrange|place|set) (?:these|the|both|my)(?: last)?(?: two| 2)? (?:windows|programs|apps) (?:side by side|next to each other|beside each other)|split(?: the)? screen", re.IGNORECASE)


def _parse(text: str) -> list[Command] | None:
    if several := keys_wish(_clean(text)):
        return several
    if re.search(r"\b(?:to|two|too|cc|bcc|subject|body|message)\b", text, re.IGNORECASE) and (row := lines_in_a_row(text)):
        return _parse(row)
    # Split an explicit hand-off before a destination field can swallow the next instruction.
    if not re.match(r"(?:type|dictate|message|email)\b", _clean(text), re.I):
        pair = re.split(r"[, ]+(?:and then|then|and) (?=(?:go to|focus|move to) (?:the )?subject\b)", text, maxsplit=1, flags=re.I)
        if len(pair) == 2 and (first := directed(pair[0])) and (last := directed(pair[1])):
            if first.action == "compose" or first.args.get("field") == "To":
                return [first, last]
    if target := directed(text):
        return [target]
    if media.elsewhere(text):
        return None  # "open Netflix and play a comedy movie" is not opening Netflix and playing something on YouTube
    if (m := _THEN_ENTER.fullmatch(text.strip())) and (typed := parse(m["what"])):  # "type hello and enter": nobody dictates that word at the end
        return [*typed, Command("press", {"keys": "enter"})]
    text = names.unspell(text)
    if _UH.search(text) and not re.match(r"type\b", _clean(text), re.IGNORECASE):
        text = " ".join(_UH.sub(" ", text).split())
    if (m := _TAB_OF.fullmatch(_clean(text))) and (inside := parse(m["what"])) and len(inside) == 1:
        return [Command("open_app", {"name": m["browser"]}), *inside]
    if (short := said_once(text)) != text and (inside := parse(short)):
        return inside
    if _THESE_TWO.fullmatch(_clean(text)):
        return [Command("side_by_side", {"left": "", "right": ""})]
    if two := sayings.beside(_clean(text)):
        return [Command("side_by_side", {"left": two[0], "right": two[1]})]
    text = sayings.spread(_clean(text)) or text
    if m := re.match(r'(type ".+?" in the "[^"]+" field) then (.+)', text, re.IGNORECASE | re.DOTALL):  # already in clear words: the quotes end what is typed
        first, rest = _one(m[1]), parse(m[2])
        return [first, *rest] if first and rest else None
    text = _last_place(text) or text
    text = re.sub(r"\bscroll (up|down) (?:or )?(up|down)\b", r"scroll \1 and scroll \2", text.strip(), flags=re.IGNORECASE)
    for splitter in (None, _THEN, _AND, _SENTENCE, _ANY):
        parts = [p for p in (splitter.split(text) if splitter else [text]) if p.strip() and not _FILLER.fullmatch(p)]
        if not parts or len(parts) > 5:
            continue
        commands = [_one(part) for part in parts]
        if any(c and sayings.runs_on(str(c.args.get("name") or c.args.get("title") or "")) for c in commands):
            continue  # no program is called "Notepad, close this tab"
        if all(c is not None for c in commands):
            return _fresh_window_for_typing(_one_opening(media.on_its_site([c for c in commands if c is not None])))
    if wish := sayings.wish_behind(text):
        return parse(wish)
    if (m := _TAKES_BACK.match(text)) and text[m.end() :].strip():
        return parse(text[m.end() :])
    if (m := _THE_NTH.fullmatch(_clean(text))) and not _CHAINED.search(m[0].lower()):
        return parse(f"{m['verb']} {m['nth']}")
    return None


_MOVES = re.compile(rf"(?P<verb>(?:please )?(?:{_GO}))\s+", re.IGNORECASE)
_RATHER = re.compile(r"\s*(?:[,.;]\s*(?:(?:no|sorry|i mean|i meant|actually|rather|or|the|a)\b[\s,]*)*|\s(?:no,|sorry|i mean|i meant|actually|rather)\b[\s,]*)", re.IGNORECASE)


def _last_place(text: str) -> str:
    """"Go back to the same ro..., a tab, WhatsApp tab": who corrects himself means the place named last."""
    t = _clean(text)
    m = _MOVES.match(t)
    parts = [p.strip(" .,") for p in _RATHER.split(t[m.end() :]) if p and p.strip(" .,")] if m else []
    if not m or not 2 <= len(parts) <= 4:
        return ""
    last = re.sub(r"^(?:the|a|my)\s+", "", parts[-1], flags=re.IGNORECASE)
    first, meant = _one(f"{m['verb']} {parts[0]}"), _one(f"go to the {last}")
    corrects = re.search(r"\b(?:no|sorry|i mean|i meant|actually|rather)\b", t, re.IGNORECASE)
    if meant is None or len(last.split()) > 5 or not corrects and not (meant.action == "tab" and (first is None or first.action in ("tab", "go_back"))):
        return ""
    return f"go to the {last}"


def _one_opening(commands: list[Command]) -> list[Command]:
    """'open Chrome and open the Hitesh profile' is one window, not an empty one and then the profile's."""
    result: list[Command] = []
    for command in commands:
        before = result[-1] if result else None
        if command.action == "open_profile" and before and before.action in ("open_app", "click_name"):
            opened, wanted = apps.browser_key(str(before.args.get("name"))), str(command.args.get("browser") or "")
            if opened and wanted in ("", opened):
                result.pop()
                command = Command("open_profile", {**command.args, "browser": opened, **({"new_window": True} if before.args.get("new_window") else {})})
        if before and before.action == "press":
            name = str(command.args.get("name") or "")
            if before.args.get("keys") == "ctrl+t" and int(str(before.args.get("times") or 1)) == 1:  # "open a new tab and open WhatsApp" is one tab
                if command.action == "open_app" and apps.site_name(name) or command.action == "open_url":
                    result.pop()
                    command = Command("open_tab", {"name": name or str(command.args.get("url"))})
                elif command.action == "web_search":
                    result.pop()
            elif before.args.get("keys") == "alt+left" and command.action in ("clear_draft", "delete_what", "take_back", "clear_field"):
                result.pop()  # "go back, delete everything" takes words back; it must not leave the page they are on
                command = Command("clear_draft", {"ask": True, "mine": True}) if command.action != "clear_field" else command
        result.append(command)
    return result


def _fresh_window_for_typing(commands: list[Command]) -> list[Command]:
    """'open notepad and type hi' must not type into a document that is already open."""
    result = list(commands)
    for i, command in enumerate(result[:-1]):
        if command.action == "open_app" and result[i + 1].action == "type":
            browser = str(command.args.get("name")).lower() == "browser" or apps.browser_key(str(command.args.get("name")))
            result[i] = Command("open_app", {**command.args, **({"new_tab": True} if browser and not command.args.get("new_window") else {"new_window": True})})
    return result


# "open notepad and type hi" is two commands, but "search salt and pepper" is one:
# splitting on "and" is only accepted when every part is a command by itself.
_AND = re.compile(r"\s+and\s+", re.IGNORECASE)
_SENTENCE = re.compile(r"[.;,]\s+(?:and\s+)?(?:then\s+)?", re.IGNORECASE)
_ANY = re.compile(r"[.;,]\s+(?:and\s+)?(?:then\s+)?|\s+and\s+(?:then\s+)?|\s+then\s+", re.IGNORECASE)


_NO_ANSWER = frozenset(["scroll", "window", "open_app", "open_profile", "open_url", "open_tab", "open_folder", "close_app", "volume", "media", "mute", "brightness", "play", "screenshot", "type_in", "side_by_side"])  # what nobody says to answer a question. "The first one" and "enter" may be meant for it


def instead(answer: str, work: Callable[[str], bool] = lambda _: False, of_these: bool = False) -> str:
    """Another instruction in place of an answer: "no, no, minimize this and open one more browser", "scroll down". "" if it is an answer.
    Who says something new has moved on: that is done, and the question goes away. ``of_these``: "no, open the second one" is about the things that were listed."""
    denied = _TAKES_BACK.match(answer)
    rest = answer[denied.end() :].strip() if denied else answer.strip()
    if len(rest.split()) < (1 if denied else 2):
        return ""
    commands = parse(rest)
    if of_these and commands and commands[0].action == "click_nth":
        return ""
    if commands and (denied or any(c.action in _NO_ANSWER or c.args.get("keys") in _AT_ONCE for c in commands)):
        return rest
    if not of_these and commands and commands[0].action in ("switch_window", "tab", "click_nth", "open_result") and re.match(rf"(?:{_GO}|click|tap)\b", _clean(rest), re.IGNORECASE):
        return rest  # "go to WhatsApp" is no yes and no no
    if not of_these and _AN_ORDER.match(plain := _clean(_UH.sub(" ", rest))) and (len(plain.split()) > 3 or commands):
        return rest  # "close this tab", also if the rest of it was not heard well
    return rest if len(rest.split()) > 3 and work(rest) else ""


_AN_ORDER = re.compile(r"(?:close|minimi[sz]e|maximi[sz]e|scroll|go (?:back )?to|go back|switch to|open|click on|copy|paste|undo|delete|remove|search (?:for|google)|show me) (?=\w)", re.IGNORECASE)


# ---------------------------------------------------- commands understood before the sentence is over

_AT_ONCE = frozenset(
    ["volumeup", "volumedown", "volumemute", "playpause", "nexttrack", "prevtrack", "win+d", "alt+left", "alt+right", "f5", "ctrl+t", "ctrl+tab", "ctrl+shift+tab", "pageup", "pagedown", "ctrl+plus", "ctrl+minus", "ctrl+0", "alt+tab", "win+shift+s"]
)  # fmt: skip


def certain(text: str, known: Callable[[Command], bool]) -> str:
    """How sure it is that ``text`` is a whole, harmless command: "now", "soon" (after a short wait) or "".

    Used on the quick, less exact recognition on this PC, so nothing that types, sends, searches or
    closes counts, and a name has to be one that exists here (``known``).
    """
    commands = parse(text)
    if not commands or len(commands) > 2:
        return ""
    sure = "now"
    for c in commands:
        if c.action == "press" and c.args.get("keys") in _AT_ONCE or c.action in ("tell", "volume", "look_at", "media", "mute", "brightness", "screenshot"):
            continue
        if c.action == "scroll" and c.args.get("where", "") in ("", "left", "right", "middle"):
            continue
        if c.action == "click_here" or c.action == "press" and c.args.get("keys") in ("enter", "escape", "tab") or c.action == "close_app" and c.args.get("name") == "browser":
            if c.action != "click_here" or len(_clean(text).split()) < 2:
                sure = "soon"  # "click ... on Search", "enter ... the name"
            continue
        if c.action == "window" and (not c.args["name"] or known(c)):
            continue
        if c.action in ("open_folder", "open_result") or c.args.get("keys") == "ctrl+w" or (
            c.action in ("open_app", "open_profile", "switch_window", "click_name", "turn", "tab") and not c.args.get("kind") and known(c)
        ) or c.action == "click_nth":
            sure = "soon"  # "open Chrome" may go on: "... with the Hitesh profile"
            continue
        return ""
    return sure
