"""Instructions that no rule understands: the AI on this PC says them in simpler words, and the rules check that.

The model only suggests. A suggestion counts if the rules know it, if it is an action that can do no harm, and if its
names and its direction are in what the user said. Everything else is asked first: "Shall I open Gmail?" What the
user agrees to is remembered, so the same words are understood at once the next time.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import apps, instant
from .names import likeness

if TYPE_CHECKING:
    from .brain import Brain

_PROMPT = """Rewrite what the user said as short commands for a computer, one per line. Use only these forms, and only names and words the user said:
open <app or website>
open <website> in <browser>
search for <words>
search for <words> on <website>
click <name>
scroll down
scroll up
go back
close <app>
close this tab
new tab
switch to <app>
minimize <app>
maximize <app>
volume up
volume down
mute
zoom in
zoom out
refresh
none
Write none if it is not a command, or if no form fits."""
_SHOTS = (
    ("could you bring up the calculator for me", "open calculator"), ("I want to see some cricket videos on youtube", "search for cricket videos on youtube"), ("how was your day", "none"),
    ("get rid of this tab and fire up gmail", "close this tab\nopen gmail"), ("the page is too high go lower", "scroll down"), ("put the notepad in front", "switch to notepad"),
    ("tell Ravi that I am late", "none"), ("the letters are too small", "zoom in"), ("make the photo brighter", "none"),
)  # fmt: skip

_HARMLESS = frozenset(["open_app", "open_url", "open_folder", "open_tab", "web_search", "scroll", "switch_window", "tab", "volume", "window"])
_KEYS = frozenset(["volumeup", "volumedown", "volumemute", "ctrl+plus", "ctrl+minus", "ctrl+t", "alt+left", "alt+right", "f5", "win+d", "playpause", "nexttrack", "prevtrack"])
_ASKED = frozenset(["click_name", "close_app", "open_profile"])
# Words of the user that speak for an action without a name of its own. Without one of them it is asked first.
_SIGNS = {
    "scroll down": r"down|below|lower|further|more|next|under|bottom|rest", "scroll up": r"up|above|higher|top|earlier|start|beginning",
    "volumeup": r"loud(?:er)?|up|increase|raise|hear|quiet|low|more", "volumedown": r"loud|noisy|quiet(?:er)?|soft(?:er)?|low(?:er)?|down|less|reduce|decrease", "volumemute": r"mute|unmute|silent|silence|sound|quiet|shut",
    "ctrl+plus": r"zoom|big(?:ger)?|small|larger?|tiny|read", "ctrl+minus": r"zoom|small(?:er)?|big|large|huge", "ctrl+t": r"tab", "alt+left": r"back|last|previous|before|earlier", "alt+right": r"forward|next|ahead",
    "f5": r"refresh|reload|update|again|load", "win+d": r"desktop|everything|all", "playpause": r"play|pause|stop|resume|continue|music|song|video", "nexttrack": r"next|skip|another|change", "prevtrack": r"previous|last|back|before", "ctrl+w": r"tab",
}  # fmt: skip
_AWAY = re.compile(r"\b(?:close|quit|exit|kill|end|shut|done|finished|get rid|remove|stop using|no longer|don'?t need|not need)\b", re.IGNORECASE)
_DOWN = re.compile(r"\b(?:minimi[sz]e|hide|away|down|aside|out of)\b", re.IGNORECASE)
_NOT = re.compile(r"\b(?:don'?t|do not|never|not)\b(?! (?:need|hear|see|read|want .* any ?more))", re.IGNORECASE)
_SMALL = frozenset("the a an my your this that some for of to in on at and or with me please any app website site page web browser".split())


@dataclass(frozen=True, slots=True)
class Suggestion:
    lines: tuple[str, ...]
    sure: bool  # everything in it is in the user's words, and it can do no harm

    @property
    def text(self) -> str:
        return " then ".join(self.lines)


def suggest(brain: Brain, words: str, cancelled: Callable[[], bool]) -> Suggestion | None:
    messages = [{"role": "system", "content": _PROMPT}]
    for said, commands in _SHOTS:
        messages += [{"role": "user", "content": said}, {"role": "assistant", "content": commands}]
    messages.append({"role": "user", "content": words})
    return check(words, brain.chat((), messages, max_tokens=50, temperature=0.0, cancelled=cancelled).content)


def check(words: str, answer: str) -> Suggestion | None:
    """What of the model's answer may be used, and whether it may be done without asking."""
    lines = [line.strip(" .-\"'") for line in answer.splitlines() if line.strip(" .-")]
    if not 1 <= len(lines) <= 3 or "none" in (line.lower() for line in lines) or len(set(lines)) != len(lines) or _NOT.search(words):
        return None
    if len(words.split()) < 9 and len(lines) > 2:
        return None  # it is only making things up
    sure = True
    for line in lines:
        commands = instant.parse(line)
        if commands is None or len(commands) != 1:
            return None
        command = commands[0]
        keys = str(command.args.get("keys") or "")
        if command.action == "press":
            if keys not in _KEYS and keys != "ctrl+w":
                return None
            sign = _SIGNS[keys]
        elif command.action == "scroll":
            sign = _SIGNS.get(f"scroll {command.args.get('direction')}", "scroll")
        elif command.action in _HARMLESS | _ASKED:
            sign = ""
        else:
            return None
        if sign and not re.search(rf"\b(?:{sign})\b", words, re.IGNORECASE):
            sure = False
        if command.action in ("close_app",) or keys == "ctrl+w":
            if not _AWAY.search(words):
                return None  # closing was not what was said
            sure = False
        if command.action == "window" and command.args.get("do") == "minimize" and not _DOWN.search(words):
            return None
        if command.action in _ASKED:
            sure = False
        if not _named(line, command, words):
            sure = False
    return Suggestion(tuple(lines), sure)


def _named(line: str, command: instant.Command, words: str) -> bool:
    """Are the names in the command those of the user?"""
    said = re.findall(r"[\w']+", words.lower())
    names = [str(command.args.get(k) or "") for k in ("name", "query", "browser", "title") if command.args.get(k)]
    if command.action == "open_url":
        url = str(command.args.get("url"))
        names.append(next((n for n, address in apps.WEB_APPS.items() if address == url and n in line.lower()), "") or re.sub(r"^\w+ ", "", line))
    parts = [p for name in names for p in re.findall(r"[\w']+", name.lower()) if p not in _SMALL]
    joined = " ".join(said)
    return all(p in said or p in joined.replace(" ", "") and len(p) > 4 or any(len(p) > 3 and likeness(p, s) > 0.86 for s in said) for p in parts)
