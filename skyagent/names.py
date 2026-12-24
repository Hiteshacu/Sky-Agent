"""The names a user says: browser profiles, desktop shortcuts and open windows, also when misheard.

Speech recognition writes names it does not know as they sound ("clod" for Claude, "Bowler" for a
profile called Bolluer), so names are compared by sound as well as by spelling.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

T = TypeVar("T")
MARGIN = 0.07  # how much better than the next one the best match has to be

_SOUNDS = [(re.compile(a), b) for a, b in (
    ("ght", "t"), ("ph", "f"), ("sch", "sk"), ("tch", "C"), ("ck", "k"), ("ch", "C"), ("sh", "S"), ("th", "t"), ("^wh", "v"),
    ("^kn", "n"), ("x", "ks"), ("qu", "kv"), ("c(?=[eiy])", "s"), ("[cq]", "k"), ("z", "s"), ("dg", "j"), ("d", "t"), ("^w", "v"),
)]  # fmt: skip


def plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w+#]+|_", " ", text.lower()).split())


def sound(text: str) -> str:
    """What is left of a word when only its sound counts: "Claude", "clod" and "cloud" are all "klt"."""
    word = plain(text).replace(" ", "")
    for pattern, replacement in _SOUNDS:
        word = pattern.sub(replacement, word)
    word = re.sub(r"^[aeiouy]", "A", word)
    word = word[:1] + re.sub(r"[aeiouyhw]", "", word[1:])
    return re.sub(r"(.)\1+", r"\1", word)


def likeness(said: str, name: str) -> float:
    """0..1: how likely it is that ``said`` was meant to be ``name``."""
    a, b = plain(said).replace(" ", ""), plain(name).replace(" ", "")
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    spelled = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    x, y = sound(a), sound(b)
    heard = difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() if x and y else 0.0
    heard *= min(1.0, 0.55 + 0.15 * min(len(x), len(y)))  # two consonants prove little
    return min(0.99, max(spelled, 0.35 * spelled + 0.65 * heard))


# What programs call one and the same thing. Only names of places and commands that do the same everywhere: nothing here deletes, sends or pays.
_SAME = tuple(tuple(group.split("|")) for group in (
    "settings|preferences|options|configuration", "sign in|log in|login|signin", "sign out|log out|logout|log off", "sign up|register|create account|create an account|join now",
    "search|find", "cart|basket|bag|shopping cart|shopping basket|my cart", "favorites|favourites|bookmarks|saved", "account|my account|profile|my profile", "help|support|help center|help centre",
    "next|continue", "back|go back|previous", "home|home page|homepage", "photos|pictures|images", "new chat|new conversation|new thread|new message", "history|recents|recent",
    "close|dismiss", "more|more options|see more|show more|load more|view more", "edit|modify", "start|begin|get started", "full screen|fullscreen|enter full screen", "attach|attach file|attach files|add files|add file|upload file|upload files",
    "microphone|mic", "camera|video", "trash|bin|recycle bin", "filter|filters", "sort|sort by", "refresh|reload", "notifications|alerts", "messages|chats|inbox",
))  # fmt: skip


def also_called(name: str) -> tuple[str, ...]:
    """Other names of the same thing: "preferences" for "settings"."""
    said = re.sub(r"^(?:the|my) ", "", plain(name))
    return next((tuple(n for n in group if n != said) for group in _SAME if said in group), ())


def best(said: str, items: Iterable[tuple[T, Sequence[str]]], cutoff: float) -> tuple[T, float] | None:
    """The item with the name that sounds most like ``said``; None if nothing or several fit."""
    scored = []
    for item, names in items:
        points, name = max(((likeness(said, n), n) for n in names if n), key=lambda x: x[0], default=(0.0, ""))
        if points >= cutoff:
            scored.append((points, name, item))
    if not scored:
        return None
    top = max(scored, key=lambda s: s[0])  # the first of equals: callers put the likelier ones first
    # Two accounts of one person, or a profile and its shortcut, are no reason to hesitate.
    if top[0] < 0.99 and any(top[0] - s[0] < MARGIN and likeness(s[1], top[1]) < 0.88 for s in scored):
        return None
    return top[2], top[0]


_SPELLED = re.compile(r"(?<![\w'])(?:[A-Za-z][-.,\s]+){2,}[A-Za-z](?![\w'])\.?")


def unspell(text: str) -> str:
    """'minimize the plot C-L-A-U-D-E' -> 'minimize the Claude': people spell a name after it was misheard."""
    if re.match(r"\W*(?:please\s+)?(?:type|write|press)\b", text, re.IGNORECASE):
        return text
    found = _SPELLED.search(text)
    if not found or (" " in found[0].strip() and "-" not in found[0] and "." not in found[0] and "," not in found[0] and len(re.findall(r"\w", found[0])) < 4):
        return text
    word = "".join(re.findall(r"[A-Za-z]", found[0])).capitalize()
    before, after = text[: found.start()].rstrip(" ,.:-"), text[found.end() :]
    words = before.split()
    if words and (likeness(words[-1], word) >= 0.45 and words[-1].lower() not in ("the", "a", "on", "to", "open")):
        before = " ".join(words[:-1])
    return f"{before} {word}{after}".strip()


# ---------------------------------------------------------------------- places


@dataclass(frozen=True)
class Place:
    """Something that can be opened by name and is not in the Start menu."""

    name: str
    kind: str  # profile | shortcut | folder | file
    target: str  # the profile's folder name, or a path
    browser: str = ""
    also: tuple[str, ...] = ()

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name, *self.also)

    @property
    def title(self) -> str:
        name = self.also[0] if self.also and _NAMELESS.fullmatch(self.name) else self.name
        return f"{self.browser.title()} profile “{name}”" if self.browser else name


USER_DATA = {
    "chrome": r"Google\Chrome\User Data",
    "edge": r"Microsoft\Edge\User Data",
    "brave": r"BraveSoftware\Brave-Browser\User Data",
    "comet": r"Perplexity\Comet\User Data",
    "vivaldi": r"Vivaldi\User Data",
}
_FILES = frozenset([".lnk", ".url", ".docx", ".doc", ".pdf", ".txt", ".xlsx", ".xls", ".csv", ".pptx", ".ppt", ".jpg", ".jpeg", ".png", ".mp4", ".mp3", ".mkv"])
_NAMELESS = re.compile(r"(?:profile|person|user) ?\d*|your \w+|work|personal", re.IGNORECASE)


def user_data(browser: str) -> Path | None:
    folder = USER_DATA.get(browser)
    return Path(os.environ.get("LOCALAPPDATA", "")) / folder if folder else None


def profiles(browser: str) -> list[Place]:
    """The browser's profiles, the most recently used first."""
    folder = user_data(browser)
    try:
        state = json.loads((folder / "Local State").read_text(encoding="utf-8")) if folder else {}
        cache = state.get("profile", {}).get("info_cache", {})
        found = [(float(v.get("active_time") or 0), k, v) for k, v in cache.items() if isinstance(v, dict)]
    except (OSError, ValueError, AttributeError, TypeError):
        return []
    result = []
    for _, key, info in sorted(found, key=lambda f: -f[0]):
        name = str(info.get("name") or key)
        # The part before the @ stays on this PC: it is only compared, never sent anywhere.
        account = str(info.get("user_name") or "").split("@")[0]
        also = [str(info.get(k) or "") for k in ("shortcut_name", "gaia_name", "gaia_given_name")] + [account]
        result.append(Place(name, "profile", key, browser, tuple(dict.fromkeys(a for a in also if len(a) > 1 and a != name))))
    return result


def _desktop() -> list[Place]:
    result = []
    home = Path(os.environ.get("USERPROFILE", ""))
    for folder in (home / "Desktop", home / "OneDrive" / "Desktop", Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"):
        try:
            entries = list(folder.iterdir())[:400]
        except OSError:
            continue
        for path in entries:
            if path.name.startswith("."):
                continue
            if path.is_dir():
                result.append(Place(path.name, "folder", str(path)))
            elif path.suffix.lower() in _FILES:
                kind = "shortcut" if path.suffix.lower() in (".lnk", ".url") else "file"
                parts = path.stem.split(" - ")
                result.append(Place(path.stem, kind, str(path), "", (parts[0],) if len(parts) > 1 else ()))
    return result


class Places:
    """Profiles and desktop items, read again when they are older than a minute."""

    def __init__(self, browsers: Callable[[], Iterable[str]]) -> None:
        self._browsers = browsers
        self._places: list[Place] = []
        self._read_at = 0.0

    def all(self) -> list[Place]:
        if not self._read_at or time.monotonic() - self._read_at > 60:
            self._places = [p for b in self._browsers() for p in profiles(b)] + _desktop()
            self._read_at = time.monotonic()
        return self._places

    def find(self, said: str, cutoff: float = 0.76, browser: str = "", kinds: Sequence[str] = ()) -> tuple[Place, float] | None:
        said = re.sub(r"\s+(?:profile|account|folder|file|shortcut|icon)$", "", said.strip(), flags=re.IGNORECASE)
        fitting = [p for p in self.all() if (not browser or p.browser == browser) and (not kinds or p.kind in kinds)]
        # The name on the profile counts before the account behind it.
        for wide in (False, True):
            exact = next((p for p in fitting if any(plain(said) == plain(n) for n in (p.names if wide else (p.name, *p.also[:1])))), None)
            if exact:
                return exact, 1.0
        return best(said, ((p, p.names) for p in fitting), cutoff)

    def hints(self) -> list[str]:
        """Names the speech recognition should know. Folders and files are left out: they are nobody's business."""
        found = [p.name for p in self.all() if p.kind == "profile" and not _NAMELESS.fullmatch(p.name)]
        found += [re.split(r" - ", p.name)[0] for p in self.all() if p.kind == "shortcut" and len(p.name) < 40]
        return list(dict.fromkeys(n.replace("_", " ") for n in found if len(n) > 2))


# ---------------------------------------------------------------------- people

_LETTERS = {
    "you": "u", "ewe": "u", "are": "r", "ar": "r", "see": "c", "sea": "c", "be": "b", "bee": "b", "why": "y", "tea": "t", "tee": "t", "oh": "o", "owe": "o",
    "jay": "j", "kay": "k", "ell": "l", "em": "m", "en": "n", "pea": "p", "queue": "q", "ess": "s", "dee": "d", "gee": "g", "aitch": "h", "ay": "a", "eye": "i", "ex": "x",
}  # fmt: skip


def initials(name: str) -> str:
    """"Hitesh you" -> "Hitesh U": a single letter after a name is heard as a word."""
    words = name.strip().split()
    return " ".join([*words[:1], *(_LETTERS[w.lower().strip(".")].upper() if w.lower().strip(".") in _LETTERS else w for w in words[1:])])


def person_likeness(said: str, row: str) -> float:
    """How well a row of a chat list ("Hitesh U 1:20 PM see you") begins with the name that was said."""
    said = re.sub(r"\s+(?:group|grp|contact|chat)$", "", said.strip(), flags=re.IGNORECASE)
    wanted, words = plain(initials(said)).split(), plain(row).split()
    if not wanted or not words:
        return 0.0
    points = []
    for i, word in enumerate(wanted):
        other = words[i] if i < len(words) else ""
        if not other:
            points.append(0.0)
        elif len(word) == 1 or len(other) == 1:
            points.append(1.0 if word == other else 0.6 if word[0] == other[0] else 0.1)
        else:
            points.append(likeness(word, other))
    score = min(points) * 0.5 + sum(points) / len(points) * 0.5
    if len(wanted[-1]) > 1:  # "note book" for "Notebook", "Ki ran" for "Kiran"
        joined = "".join(wanted)
        for k in range(1, min(len(words), len(wanted) + 1) + 1):
            other = "".join(words[:k])
            if k != len(wanted) and 0.8 <= len(other) / len(joined) <= 1.25:
                score = max(score, likeness(joined, other) * 0.97)
    return score
