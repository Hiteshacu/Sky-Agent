"""Play music and videos: search on the site, choose a real result, start it, and look whether it really plays.
No AI is needed for this, so it takes seconds also on a slow laptop."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, quote, urlsplit

from . import apps, names, safety, screen, sound
from .fields import is_address

if TYPE_CHECKING:
    from typing import Any as _Base

    from .inputs import Control
    from .screen import Element, Observation
else:
    _Base = object

# Where each site searches. A site that is not here is searched by the task AI, step by step.
SITES = {
    "youtube": "https://www.youtube.com/results?search_query={}",
    "youtube music": "https://music.youtube.com/search?q={}",
    "spotify": "https://open.spotify.com/search/{}",
    "soundcloud": "https://soundcloud.com/search?q={}",
    "jiosaavn": "https://www.jiosaavn.com/search/{}",
    "gaana": "https://gaana.com/search/{}",
    "vimeo": "https://vimeo.com/search?q={}",
    "dailymotion": "https://www.dailymotion.com/search/{}/videos",
}
TITLES = {"youtube": "YouTube", "youtube music": "YouTube Music", "soundcloud": "SoundCloud", "jiosaavn": "JioSaavn"}
_SITE = r"(?:the )?(?P<site>you ?tube music|you ?tube|spotify|sound ?cloud|jio ?saavn|gaana|vimeo|daily ?motion)(?: (?:app|website|site|page))?(?: (?:in|on) (?:the |my )?browser)?"
_OPEN = rf"(?:(?:open|go to|start|launch|visit)(?: up)? )?(?:on |in )?{_SITE}(?:\s*[,.;]\s*|\s+)(?:(?:and|then|there|so|please|just|now)[\s,]+)*"
_SEARCHED = r"(?:(?:search|look|find)(?: for| up)? (?P<q>.+?)(?:\s*[,.;]\s*|\s+)(?:and |then )+(?:please |just )?)?"
_KIND = r"(?:songs?|music|videos?|movies?|films?|clips?|trailers?|playlists?|albums?|podcasts?|episodes?|tracks?|tunes?|lullab(?:y|ies)|bhajans?|remix(?:es)?|soundtracks?|shows?|numbers?|beats)"
_PLAY = r"(?P<verb>play|put on|listen to|watch|start)(?: me| us)? "
_ON = re.compile(rf"{_OPEN}{_SEARCHED}{_PLAY}(?P<what>.+)", re.IGNORECASE)
_LISTED = re.compile(
    rf"{_OPEN}(?:search|look|find)(?: for| up)? (?P<q>.+?)[\s,.;]+(?:(?:and|then)\s+)*(?:select|choose|pick|click|open)(?: on)? (?:any |the |a )?(?:(?:first|best|good|nice|random)\s*)*(?:one|{_KIND}|result)?(?: of them)?[\s,.;]+(?:(?:and|then)\s+)*(?:play|start)(?: it| that| the (?:song|video))?", re.IGNORECASE)
_FROM = re.compile(rf"{_PLAY}(?P<what>.+?) (?:on|in|from|using|with|through) {_SITE}", re.IGNORECASE)
_BARE = re.compile(rf"{_PLAY}(?P<what>.+)", re.IGNORECASE)
_ANOTHER = re.compile(rf"(?:play|put on|watch|show)(?: me)? (?:(?:another|a different|some other|the other)(?: (?:one|{_KIND}))?|something else|a different one)(?: instead)?|(?:another|a different) {_KIND}(?: please)?", re.IGNORECASE)
# Not something to search for: what is on the screen already, a place in a list, a game.
_HERE = re.compile(
    r"(?:it|this|that|them)\b(?: \w+){1,4}|(?:it|this|that|these|those|them|out|over|again|back|now|here|me|(?:the |my |this |that )(?:video|song|music|film|movie|screen|game|page|next|previous|last|same|current|rest)\b.*|(?:the )?(?:next|previous|last|same|current)\b.*|"
    r"(?:the |number |no\.? )?(?:\d+(?:st|nd|rd|th)?|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)(?: (?:one|result|" + _KIND + r"))?|(?:music|video|songs?|sound|audio)|(?:full ?screen|in full ?screen|from the (?:start|beginning))\b.*)", re.IGNORECASE)  # fmt: skip
# "The song Shape of You" has a name; "the song on the left", "the video I saw yesterday", "the song again" have none.
_NAMED = re.compile(
    r"the (?:song|music|video|movie|film)s? (?:(?:called|named|titled) )?(?!(?:again|now|please|here|there|on|in|at|with|to|about|for|i|you|we|he|she|they|that|which|who|whose|is|once|twice|louder|softer|faster|slower|until|till|below|above|next|under|beside|after|before|over|loudly|and|or|then|as|full ?screen|by (?:clicking|pressing|itself)"
    r"|from (?:the )?(?:list|results?|page|top|left|right|start|beginning|middle|here|there|yesterday|before|last))\b)\S.*", re.IGNORECASE)  # fmt: skip
_GAME = re.compile(r"\b(?:games?|chess|ludo|cards|sudoku|solitaire|minesweeper|quiz|tic tac toe|2048|with me|against|role|a part|a trick)\b", re.IGNORECASE)
_ANY_ONE = re.compile(rf"(?:(?:the |any |some )?(?:(?:first|best|top|good|nice|random|funny)\s*)*(?:one|result|{_KIND})(?: (?:of them|you like|there|from (?:there|the list|the results)))?|it|that|any|some|anything|something|whatever(?: you like)?)", re.IGNORECASE)
_THEN_CHOOSE = re.compile(  # "... and select one and play it" says how, not what
    rf"(?:[\s,.;]+(?:and|then|so|just|please|from (?:them|that|those|it|the list))\b)*[\s,.;]+(?:select|choose|pick|click|open|play|start|watch)(?: on)? (?:it|that|any|(?:any |the |a |some )?(?:(?:first|best|good|nice|random)\s*)*(?:one|{_KIND}|result))(?: (?:of them|from (?:them|there|the list)|you like|for me))?", re.IGNORECASE)
_MORE = re.compile(r"(?:[,.;]\s*|\s)(?:and|then|and then|after that)\s+(?:open|close|type|write|send|search|tell|show|scroll|click|switch|minimi[sz]e|maximi[sz]e|set|turn|increase|decrease|lower|raise|read|book|message|email|make|mute|remind|save|download|like|subscribe|comment|share|full)\b", re.IGNORECASE)
# The order of the site is not enough: somebody has to read the whole list.
_COMPARE = re.compile(r"\b(?:short(?:est)?|long(?:est)|(?:under|over|below|above|less than|more than|at least|at most) \w+ (?:minutes?|hours?|views?)|most (?:viewed|watched|played|liked)|(?:latest|newest|recent) (?:one|upload|episode))\b", re.IGNORECASE)
_SMALL = frozenset("a an the some any of by for from in on with and or to me us my song songs music video videos movie movies film films clip trailer playlist album track good best nice funny new latest old top full official please something".split())


def interpret(text: str) -> tuple[str, dict[str, object]] | None:
    """"Open YouTube and play some funny comedy song": what to play and where; None if something else is meant."""
    t = " ".join(text.split()).strip(" .,!?")
    if _ANOTHER.fullmatch(t):
        return "play", {"what": "", "site": "", "another": True}
    if m := _LISTED.fullmatch(t):  # "open YouTube, search for comedy songs, select any one and play"
        t = f"open {m['site']} and play {m['q']}"
    m = _ON.fullmatch(t) or _FROM.fullmatch(t) or _BARE.fullmatch(t)
    if not m:
        return None
    named = m.groupdict().get("site") or ""
    if not named and elsewhere(t):
        return None  # "play a comedy movie on Netflix": the task AI goes there and looks
    if _MORE.search(t[m.start("what"):]):
        return None  # more than one instruction: they are taken apart first
    what = re.sub(r"(?: for me| please| now)+$", "", _THEN_CHOOSE.sub("", " " + m["what"]).strip(" ,.;"), flags=re.IGNORECASE)
    query = (m.groupdict().get("q") or "").strip(" ,.;")
    if query:
        if not _ANY_ONE.fullmatch(what):
            if _HERE.fullmatch(what):
                return None  # "search lofi and play the third one": counted on the page
            query = what
    else:
        if (_HERE.fullmatch(what) and not _NAMED.fullmatch(what) or _GAME.search(what)) and not (named and _ANY_ONE.fullmatch(what) and what.lower() not in ("it", "that")):
            return None
        if not named and (m["verb"].lower() == "start" or m["verb"].lower() in ("put on", "watch") and not re.search(rf"\b{_KIND}\b", what, re.IGNORECASE)):
            return None  # "put on the lights", "watch my bag"
        kind = re.search(_KIND, what, re.IGNORECASE)
        said = re.sub(r"^(?:(?:a|an|the|some|any|one)[\s,]+)+", "", what, flags=re.IGNORECASE)
        query = f"popular {kind[0] if kind else 'songs'}" if _ANY_ONE.fullmatch(what) and "funny" not in what.lower() else "funny videos" if said.lower() == "something funny" else said
    query = query.strip(" \"“”'")
    if not 2 <= len(query) <= 100:
        return None
    site = re.sub(r"\s", "", named.lower()).replace("youtubemusic", "youtube music") or "youtube"
    return "play", {"what": query, "site": site}


_PLACE = re.compile(rf"(?:(?:open|go to|start|launch|visit) (?:the )?(?P<a>[\w .+-]{{2,25}}?)(?: app| website)?(?:\s*,\s*|\s+)(?:and |then |and then )?(?:please )?{_PLAY.replace('verb', 'v1')}.+|{_PLAY.replace('verb', 'v2')}.+ (?:on|in|from|using) (?P<b>[\w.+-]+(?: \w+)?))", re.IGNORECASE)


def elsewhere(text: str) -> str:
    """The other program or site on which something should be played: "Netflix", or "VLC"."""
    m = _PLACE.fullmatch(" ".join(text.split()).strip(" .,!?"))
    place = (m["a"] or m["b"]).strip() if m else ""
    site = apps.site_name(place) or ""
    if site in SITES or not site and not re.fullmatch(r"(?:the )?(?:vlc|(?:windows )?media player|itunes|winamp|plex|kodi)", place, re.IGNORECASE):
        return ""  # "songs from the nineties", "news in Kannada", "open the calculator and play some music"
    return place


def searchable(what: str) -> bool:
    """Is this the name or kind of something, and not "it", "again" or a game with somebody?"""
    return not (_HERE.fullmatch(what) or _GAME.search(what) or _MORE.search(" " + what))


def on_its_site(commands: list[Any]) -> list[Any]:
    """"Open Spotify and play jazz and lower the volume": the site that was opened is the one it is played on."""
    result: list[Any] = []
    for command in commands:
        before = result[-1] if result else None
        if command.action == "play" and before is not None and before.action == "open_app":
            site = re.sub(r"\s", "", str(before.args.get("name")).lower()).replace("youtubemusic", "youtube music")
            if site in SITES:
                result.pop()
                command = type(command)("play", {**command.args, "site": site})
        result.append(command)
    return result


_PLAYS = re.compile(r"/(?:watch|video|videos|track|tracks|song|songs|episode|episodes|play|clip|movie)(?:[/?]|$)|^/\d{6,}", re.IGNORECASE)
_PAID = re.compile(r"googleadservices|doubleclick|/aclk|/pagead|[?&]adurl=", re.IGNORECASE)
_AD = re.compile(r"\b(?:sponsored|promoted|advertisement|ad)\b", re.IGNORECASE)
_NO_TITLE = re.compile(r"[\d:.,\s]+|\W*(?:home|shorts|explore|library|subscriptions|history|sign in|log ?in|play|more|menu|next|previous|settings|help|about|trending|music|movies)\W*", re.IGNORECASE)


def _key(url: str) -> str:
    """The same video has several links: its picture and its title."""
    parts = urlsplit(url if "://" in url else "https://" + url)
    return parts.netloc + parts.path + "".join(parse_qs(parts.query).get("v", []))


def found(o: Observation) -> list[Element]:
    """What can be played on a page of results, in the order of the page: no advertisements, no menus, each only once."""
    from .aware import items

    pages = [e.rect for e in o.elements if e.kind == "document"]
    links = [e for e in o.elements if e.kind == "link" and len(e.name) > 2 and not _NO_TITLE.fullmatch(e.name) and any(p.contains(*e.center) for p in pages)]
    marks = [r for r, t in o.texts if len(t) < 40 and _AD.search(t)] + [e.rect for e in o.elements if e.kind != "document" and len(e.name) < 40 and _AD.search(e.name)]

    def paid(e: Element) -> bool:
        return bool(_PAID.search(e.value or "")) or any(-90 <= r.center[1] - e.center[1] <= 90 and r.left < e.rect.right + 40 and r.right > e.rect.left - 40 for r in marks)

    known = [e for e in links if e.value and _PLAYS.search(urlsplit(e.value if "://" in e.value else "https://" + e.value).path)]
    if known:
        single = [e for e in known if not re.search(r"[?&]list=", e.value or "")]  # one song rather than an endless mix
        best: dict[str, Element] = {}
        for e in single or known:
            key = _key(e.value or "")
            if key not in best or len(e.name) > len(best[key].name):
                best[key] = e
        rows = sorted(best.values(), key=lambda e: (e.rect.top, e.rect.left))
    elif any(e.value and "/" in e.value for e in links):
        return []  # there are addresses, and none of them plays anything: still loading, or another page
    else:
        rows = items(o, "video")
    return [e for e in rows if not paid(e)]


def title(e: Element) -> str:
    """The name of a video without its channel, its views and its length."""
    short = re.split(r"\s+(?:by .{2,60} )?[\d.,]+[KMB]? views\b|\s+\d+ (?:hours?|minutes?|seconds?)(?:,|$)", e.name, maxsplit=1)[0].strip()
    return (short or e.name)[:90]


def choose(rows: list[Element], what: str) -> Element:
    """The first one, unless one of the next names more of what was asked for."""
    wanted = {w for w in names.plain(what).split() if w not in _SMALL and len(w) > 2}

    def fits(e: Element) -> int:
        return len(wanted & set(names.plain(e.name).split()))

    top = rows[:5]
    best = max(top, key=lambda e: (fits(e), -top.index(e)))
    return best if wanted and fits(best) > fits(top[0]) and fits(best) >= max(1, len(wanted) // 2) else top[0]


def _button(o: Observation, pattern: str) -> Element | None:
    return max((e for e in o.elements if e.kind in ("button", "splitbutton") and re.match(pattern, e.name, re.IGNORECASE)), key=lambda e: e.rect.width * e.rect.height, default=None)


def plays(o: Observation) -> bool:
    """Proof that something plays: a button that would pause it, or the sound sign on the tab in front."""
    return _button(o, r"pause\b") is not None or any(e.kind == "tab" and e.selected and re.search(r"\baudio playing\b|\bplaying audio\b", e.name, re.IGNORECASE) for e in o.elements)


class Media(_Base):
    """Mixed into the agent."""

    _played: tuple[str, str, list[str]] = ("", "", [])  # what was asked for, where, and which ones were played

    def _do_play(self, args: dict[str, Any], _: Any, control: Control) -> str:
        what, site = str(args.get("what") or ""), str(args.get("site") or "youtube")
        before: list[str] = []
        if args.get("another"):
            what, site, before = self._played
            if not what:
                raise LookupError("I have not played anything yet. Say, for example, “play a funny song”")
        elif site == "youtube" and (said := getattr(self, "_request", "")) and not re.search(_SITE, said, re.IGNORECASE):
            site = _in_front(self._observe())  # "open Spotify" ... "and play jazz"
        name = TITLES.get(site, site.title())
        self.host.status(f"Looking for “{what[:50]}” on {name}…")
        self._opened = self._open_page(SITES[site].format(quote(what)), None, control).hwnd or 0
        last: list[tuple[str, int]] = []

        def ready(o: Observation) -> list[Element]:
            if self._opened and o.window.hwnd != self._opened or site.split()[0] not in _where(o):
                return []
            rows = [e for e in found(o) if title(e) not in before]
            last.append((rows[0].name if rows else "", len(rows)))
            return rows if rows and last[-2:-1] == last[-1:] else []  # twice the same: the page has stopped moving

        page, rows = self._until(ready, control, 15, f"Waiting for {name}…")
        if not rows:
            raise LookupError(f"I see nothing to play on this page of {name}. It may ask you to sign in or to accept something first")
        if _COMPARE.search(what):
            raise LookupError("this needs a look at the whole list")
        chosen = choose(rows, what)
        label = title(chosen)
        self.host.status(f"Playing “{label[:60]}”…")
        address = _address(page)
        sound.pause_all()  # what plays already, in another tab or program: two songs at once are no music
        self._click_element(chosen, _seen(page), control)
        self._played = (what, site, [*before, label])
        pressed = False

        def started(o: Observation) -> str:
            nonlocal pressed
            moved = _address(o) != address or names.plain(label)[:25] in names.plain(o.window.title)
            if skip := _button(o, r"skip(?: ads?| ad now)?$"):
                self._click_element(skip, _seen(o), control)
                return ""
            if plays(o):
                return "plays"
            if moved and not pressed and (play := _button(o, r"play(?: \(k\)|$| " + re.escape(label[:20]) + ")")):
                pressed = True
                self._click_element(play, _seen(o), control)
            return ""

        now, sure = self._until(started, control, 10, "Waiting until it plays…")
        if sure:
            return f"playing “{label}” on {name}"
        if _address(now) == address:
            raise safety.Unverified(f"I clicked “{label}” on {name}, but nothing opened.")
        return f"opened “{label}” on {name}; I cannot see whether it plays"


def _address(o: Observation) -> str:
    return next((e.value or "" for e in o.elements if is_address(e, o)), "")


def _in_front(o: Observation) -> str:
    """The site for music or films that is open right now; YouTube if it is another page."""
    here = re.sub(r"[^a-z]", "", _where(o).split("?")[0] if _address(o) else o.window.title.lower())
    return next((s for s in sorted(SITES, key=len, reverse=True) if s.replace(" ", "") in here), "youtube")


def _where(o: Observation) -> str:
    return f"{_address(o)} {o.window.title}".lower()


def _seen(o: Observation) -> Any:
    from .agent import TurnContext

    return TurnContext(o)
