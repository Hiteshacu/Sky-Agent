"""Short orders for the page that is open: "skip the ad", "go to 2 minutes 30", "search lemon rice", "click the video called ...",
"like this", "sort by price", "back to the results". People say them one after the other, without naming the site again.

No list of sites is needed for them: a control is found by the name it has on the page, and what came of it is looked at
afterwards. No AI is asked, so they take a second and also work when the AI is busy. ``read`` only looks at the words;
whether they are meant for this page is decided by what is on it. If nothing fits, the old ways go on."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from . import apps, followups, inputs, media, modes, names, safety, screen
from .fields import is_address, same_box

if TYPE_CHECKING:
    from typing import Any as _Base

    from .inputs import Control
    from .screen import Element, Observation
else:
    _Base = object


@dataclass(slots=True)
class Order:
    """What a sentence wants from the page."""

    do: str
    args: dict[str, Any] = field(default_factory=dict)
    player: bool = True  # only if a film or song is on the page in front


# ------------------------------------------------------------------- the words

LOADS = 5.0  # seconds in which a new page may still be changing
_POLITE = re.compile(r"^(?:(?:please|can you|could you|would you|will you|now|just|okay|ok|so|and|then|hey sky|sky|i want you to|i want to|i'd like to|let'?s|you can|you should|directly)[\s,]+)+", re.IGNORECASE)
_AFTER = re.compile(r"(?:[\s,]+(?:please|now|for me|for us|right now|once|sky|okay|ok|thanks|thank you))+$", re.IGNORECASE)
_UNITS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_COUNT = "|".join([*_UNITS, *_TENS])
_VIDEO = r"(?:video|movie|film|clip|song|track|episode|show|trailer|short|reel|podcast|music|player|stream|playback)"
_IT = rf"(?:(?:the|this|that|my|current)(?: current| same)? {_VIDEO}|it|this|that|{_VIDEO})"
_N = r"\d+(?:\.\d+)?"
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)"
_LONG = rf"(?:{_N}|a|an|half an?|a few|a couple of) ?{_UNIT}(?:(?: and)? {_N} ?{_UNIT})*"
_AT = rf"(?:(?:the )?(?P<clock>\d+:\d\d(?::\d\d)?)(?: mark| minutes?)?|(?:the )?(?P<long>{_LONG})(?: mark| point)?|(?P<unit>minute|second) (?P<no>\d+)|(?P<share>\d+) ?(?:%|percent)|(?:the )?(?:very )?(?P<spot>beginning|start|middle|half|half ?way(?: point)?|end|zero))(?: (?:of|in) {_IT})?"
_ON_OFF = r"(?P<on>on|off)"
_TEXTS = r"(?:the )?(?:closed )?(?:subtitles?|captions?|cc|sub ?titles?)"
_FULL = r"(?:the )?full[ -]?screen(?: mode| view)?"
_SMALL = frozenset("a an the of for from in on to with and by how is are my me your its it this that".split())


_ONE_OF = re.compile(rf" (?:point|and (?:a )?half|x\b|times|percent|{_UNIT}\b)", re.IGNORECASE)
_ORDINAL = re.compile(r"\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|\d+(?:st|nd|rd|th))\b(?! \d)", re.IGNORECASE)


def in_figures(text: str) -> str:
    """"One point five" is 1.5 and "thirty five" is 35; other words stay as they are."""
    def number(m: re.Match[str]) -> str:
        if m[0].lower() == "one" and not _ONE_OF.match(text, m.end()):
            return m[0]  # "the second one"
        total = 0
        for w in re.split(r"[\s-]+", m[0].lower()):
            total += _UNITS.get(w, _TENS.get(w, 0))
        return str(total)

    text = re.sub(rf"\b(?:(?:{'|'.join(_TENS)})[\s-](?:{'|'.join(list(_UNITS)[1:10])})|{_COUNT})\b", number, text, flags=re.IGNORECASE)
    text = re.sub(r"(\d) point (\d+)(?: (\d)\b(?! ))?", lambda m: f"{m[1]}.{m[2]}{m[3] or ''}", text, flags=re.IGNORECASE)
    return re.sub(r"\b(\d+) and (?:a )?half\b", r"\1.5", text, flags=re.IGNORECASE)


def _seconds(text: str) -> float:
    """"2 minutes 30 seconds", "1:05:00", "half a minute"."""
    if ":" in text:
        total = 0.0
        for part in text.split(":"):
            total = total * 60 + float(part)
        return total
    size = lambda u: 3600 if u[0] == "h" and u != "half" else 60 if u[0] == "m" else 1  # noqa: E731
    total = 0.0
    for n, unit in re.findall(rf"({_N}|half an?|a few|a couple of|an?) ?({_UNIT})", text, re.IGNORECASE):
        low = n.lower()
        many = 0.5 if low.startswith("half") else 5.0 if low == "a few" else 2.0 if low.startswith("a couple") else 1.0 if low in ("a", "an") else float(n)
        total += many * size(unit.lower())
    return total


def _c(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_SKIP_AD = _c(r"(?:skip|close|stop|remove|get rid of|end|leave)(?: (?:the|this|that|these|those|all|all the|any))? (?:ads?|advert\w*|commercials?|promo\w*)(?: (?:button|if (?:you can|possible)|when (?:you can|possible)))?|(?:click|press|hit|tap|select|go to|use)(?: on)? (?:the )?skip(?: ads?)?(?: button)?|skip (?:ads? )?button")
_SKIP = _c(r"skip(?: (?:it|this|that))?")
_SKIP_PART = _c(r"skip (?:the |this )?(intro(?:duction)?|recap|opening|credits|titles?|preview)")
_FORTH = r"(?:forwards?|ahead|further|on)"
_BACK = r"(?:back(?:wards?)?|behind)"
_SEEK = _c(rf"(?P<verb>skip|go|jump|move|seek|fast[ -]?forward|forward|rewind|wind|scrub|take {_IT}|bring {_IT}|push {_IT}|play)(?: {_IT})?(?: (?P<way>{_FORTH}|{_BACK}))?(?: by| for| to)?(?: the)?(?: next| last| previous)?(?: about| around)? (?P<long>{_LONG})(?: (?:of {_IT} )?(?P<way2>{_FORTH}|{_BACK}))?(?: (?:in|of) {_IT})?|(?P<long2>{_LONG}) (?P<way3>{_FORTH}|{_BACK})")
_SEEK_BIT = _c(rf"(?P<verb>rewind|fast[ -]?forward|forward|(?:go|skip|jump|move|wind)(?: {_IT})? (?P<way>{_FORTH}|{_BACK}))(?: {_IT})?(?: (?:by )?(?P<bit>a (?:little|bit|little bit|few seconds)))?")
_GO_TO = _c(rf"(?:go|skip|jump|seek|start|play|move|take me|take {_IT}|bring {_IT}|fast[ -]?forward|forward|rewind|watch|put {_IT}|begin)(?: {_IT})?(?: back| forward| ahead)?(?: over)? ?(?:to|from|at) {_AT}")
_AGAIN = _c(rf"(?:restart|replay|re-?watch) {_IT}|(?:play|start|watch|run) {_IT} (?:again|over|over again|once more|one more time)(?: from {_AT})?|start(?: {_IT})? (?:all )?over(?: again)?|start again from (?:the )?(?:beginning|start)")
_RATE = _c(rf"(?:(?:play|watch|run|set|put|change|make|turn|increase|decrease|raise|lower|reduce|speed up|slow down)(?: {_IT})?(?: (?:in|at|to|on))? ?)?(?:(?:the )?(?:playback |playing |play |video )?speed (?:of {_IT} )?(?:to |at |up to |down to )?)?(?:(?P<x>{_N}) ?(?:x|times)(?: (?:the )?(?:normal |usual )?speed)?|(?P<n>{_N})(?: (?:speed))?|(?P<word>normal|double|half|twice|regular|original|usual|default)(?: (?:as (?:fast|quick(?:ly)?|slow)|(?:the )?(?:normal |usual )?speed))?)(?: speed)?(?: (?:for|on) {_IT})?")
_FASTER = _c(rf"(?:(?:play|make|run|set|watch)(?: {_IT})? )?(?:a (?:bit|little) )?(?P<way>faster|slower|quicker)(?: speed)?|(?P<up>speed up|slow down)(?: {_IT})?(?: a (?:bit|little))?|speed {_IT} up|slow {_IT} down|(?P<more>increase|raise|decrease|reduce|lower) (?:the )?(?:playback |playing |video )?speed(?: of {_IT})?(?: a (?:bit|little))?")
_CC = _c(rf"(?:(?:turn|switch|put) {_ON_OFF} {_TEXTS}|(?:turn|switch|put) {_TEXTS} (?P<on2>on|off)|(?P<verb>show|enable|display|activate|hide|disable|remove)(?: me)? {_TEXTS}|{_TEXTS} (?P<on3>on|off)|{_TEXTS})(?: (?:on|for|in) {_IT})?")
_AUTO = _c(rf"(?:(?:turn|switch|put) {_ON_OFF} (?:the )?auto ?play|(?:turn|switch) (?:the )?auto ?play (?P<on2>on|off)|(?P<verb>enable|disable|stop) (?:the )?auto ?play|auto ?play (?P<on3>on|off))")
_WIDE = _c(rf"(?P<out>exit |leave |close |turn off |end |stop )?(?:(?:turn on|switch to|go to|go in(?:to)?|use|enable|open|enter|put {_IT} in(?:to)?) )?(?:the )?(?:theat(?:er|re)|cinema)(?: mode| view)?(?P<off> off)?")
_MINI = _c(rf"(?:(?:turn on|switch to|go to|use|open|enter|put {_IT} in(?:to)?|make {_IT} (?:a )?) ?)?(?:the )?(?:mini[ -]?player|picture[ -]in[ -]picture)(?: mode)?")
_UNFULL = _c(rf"(?:exit|leave|close|get out of|go out of|come out of|stop|end|turn off|cancel|quit|out of|remove|disable) {_FULL}|(?:un|no|not) ?{_FULL}|(?:make|put|bring|turn) {_IT} (?:back )?(?:small(?:er)?|to normal|normal)(?: again| size)?|(?:back to |go back to |to |in )?(?:the )?(?:small|normal|smaller|default) (?:screen|size|view|window)(?: again)?|minimi[sz]e {_IT.replace('|it|this|that', '')}|shrink {_IT}|{_FULL} off")
_FULLER = _c(rf"(?:(?:make|put|turn|switch|play|watch|open|show|go|see|view|set|enter|enable|bring|run|get)(?: on)? ?(?:me )?(?:{_IT} )?(?:(?:in|to|into|on|as|at) )?(?:a )?)?{_FULL}(?: on)?(?: for {_IT}| {_IT})?|maximi[sz]e (?:the |this |that )?(?:video|movie|film|clip|player|song|episode|stream)(?: (?:window|screen|player))?|(?:make|let) {_IT} (?:bigger|larger|big|large|as big as (?:possible|you can)|fill the (?:whole )?screen)|enlarge {_IT}|(?:fill|cover|use|take up) (?:the |my )?(?:whole |entire |full |complete )?(?:screen|monitor|display)(?: (?:with|for) {_IT})?")
_PAUSE = _c(rf"(?:pause|stop|halt|hold)(?: (?:playing )?{_IT})?|stop playing")
_GO_ON = _c(rf"(?:play|resume|unpause|un pause|continue|start)(?: (?:playing |watching )?{_IT})?|(?:continue|resume) (?:playing|watching)|press (?:the )?play(?: button)?")
_NEXT = _c(rf"(?:(?:play|go to|open|watch|show|start|put on|move to|jump to|skip to|switch to)(?: me)? )?(?:the )?(?P<which>next|previous|last|before) (?P<what>{_VIDEO}|one)|(?P<skip>skip) (?:this|the|that)(?: current)? {_VIDEO}|(?P<n>next)")
_QUALITY = _c(rf"(?:(?:change|set|put|make|switch|turn|play|watch|increase|raise|lower|reduce|decrease|show)(?: {_IT})?(?: (?:in|to|at))? ?)?(?:(?:the )?(?:video |picture )?(?:quality|resolution) (?:of {_IT} )?(?:to |at )?)?(?:(?:the )?(?P<best>highest|best|maximum|max|lowest|worst|minimum|auto(?:matic)?)|(?P<p>\d{{3,4}}) ?p?|(?P<k>[48]) ?k|(?P<hd>full hd|hd))(?: (?:quality|resolution|p))*(?: (?:for|on) {_IT})?")
_SAVE = _c(rf"(?:save|add|put)(?: {_IT})?(?: (?:to|in|into|for|on))?(?: (?:the|my))? ?(?P<list>.+? (?:playlist|list)|watch ?later|later)?")
_COMMENTS = _c(r"(?:(?:show|open|scroll(?: down)?(?: to)?|go(?: down)?(?: to)?|see|view|take me to|move to|expand|find|read out|where are)(?: me)? )(?:the |all the |all )?(?P<part>comments?|description|transcript|reviews?|ratings?|specifications?|details|related videos|footer|questions(?: and answers)?|faqs?)(?: (?:section|box|part|area))?(?: (?:of|for|on|below|under) .+)?")

OTHERS_SEE = re.compile(r"\b(?:like|follow|subscribe|repost|share|post|send|publish|buy|pay|order now|checkout|check out|delete|remove|sign|log)\b", re.IGNORECASE)  # never pressed on a guess
_DOES = {  # what the button is called before and after: the state is read before it is pressed, so nothing is taken back by accident
    "like": (r"(?:like|unlike|thumbs up|upvote|remove like|love)\b", r"\b(?:unlike|liked|remove like)\b"),
    "dislike": (r"(?:dislike|thumbs down|downvote|remove dislike)\b", r"\b(?:disliked|remove dislike)\b"),
    "follow": (r"(?:follow(?:ing)?|unfollow|subscribed?|unsubscribe|join(?:ed)?)\b", r"\b(?:following|unfollow|subscribed|unsubscribe|joined)\b"),
    "save": (r"(?:save|saved|unsave|bookmark(?:ed)?|remove bookmark|add to (?:wish ?list|favou?rites|watch ?list|my list)|favou?rite|wish ?list)\b", r"\b(?:saved|unsave|bookmarked|remove (?:from|bookmark))\b"),
}
_POST = r"(?:video|post|photo|picture|reel|song|tweet|comment|answer|story|article|product|item|page|recipe|place|short|clip|track|repo(?:sitory)?|listing|pin|one)"
_WHOM = r"(?:channel|page|account|person|profile|user|artist|creator|company|group|team|show|playlist|topic|them|him|her|newsletter)"
_LIKE = _c(rf"(?P<un>un|remove (?:my |the )?)?(?P<w>like|dislike|upvote|downvote|thumbs up|thumbs down)(?: (?:from )?(?:(?:the|this|that)(?: \w+)? {_POST}|it|this|that))?|(?:give|hit|press|click|tap)(?: on)?(?: (?:it|this|that|(?:the|this) {_POST}))? (?:a |the )?(?P<w2>like|dislike|thumbs up|thumbs down)(?: button)?|(?:take back|undo) (?:my |the )?(?P<w3>like|dislike)")
_FOLLOW = _c(rf"(?P<un>un)?(?P<w>subscribe|follow)(?: (?:to |on )?(?:(?:the|this|that|his|her|their|my)(?: \w+)? {_WHOM}|it|this|that|them|him|her))?|(?:hit|press|click|tap)(?: on)? (?:the )?(?:subscribe|follow)(?: button)?")
_KEEP = _c(rf"(?P<un>un)?(?:save|bookmark|favou?rite) (?:(?:the|this|that)(?: \w+)? {_POST}|it|this)|add (?:(?:the|this|that)(?: \w+)? {_POST}|it|this) to (?:my |the )?(?:wish ?list|favou?rites|bookmarks|saved(?: items)?)")
_SHARE = _c(rf"(?:share|open the share (?:menu|panel|window|options)(?: (?:of|for))?)(?: (?:(?:the|this|that)(?: \w+)? {_POST}|it|this|that))?|(?:press|click|hit|tap)(?: on)? (?:the )?share(?: button)?")

_RESULTS = _c(r"(?:(?:go|take me|come|move|get|return|switch) )?back to (?:the |my )?(?:(?:search )?results?(?: page)?|search(?: page| list)?|list(?: of .+)?|results? list|search results?)|(?:show|open) (?:me )?(?:the |my )?(?:search )?results again")
_HOME = _c(r"(?:(?:go|take me|come|move|get|return)(?: back)? (?:to )?|open |show (?:me )?|back to )(?:the |its |this |their |my )?(?:(?:home|main|start|front)(?: ?page| screen)?|homepage)(?: (?:of|on) (?:this|the) (?:site|website|page|app))?(?: again)?")
_SECTION = _c(r"(?:(?:go to|take me to|open|show(?: me)?|see|view)(?: back)?) (?:the |my )(?P<name>[\w&' -]{3,40}?)(?: (?:page|section|tab|menu|area))?")
_SORT = _c(r"(?P<how>sort|order|arrange|filter|show only|only show|narrow)(?: (?:\w+(?: \w+){0,2}(?= (?:by|with|from)\b)|it|them|this|these|those|(?:the|these|all)(?: the)?(?: \w+)?(?: \w+)?))?(?: (?:down )?(?:by|to|for|as|with|from|in))? (?P<by>.+?)(?: (?:first|order|only))?")
_SEARCH = _c(r"(?:search|look|find|do a search|make a search|type)(?: (?:here|(?:(?:on|in) )?(?:this|the) (?:site|website|page|app|shop|store|channel)(?= for\b)|(?:on|in) (?:this|the) (?:site|website|page|app|shop|store)))?(?: (?:for|up))? (?P<q>.+?)(?P<here> (?:here|(?:on|in|using) (?:this|the|that|same)(?: same)? (?:site|website|page|app|search(?: bar| box)?|store|shop)))?(?: and (?:press|hit) enter)?")
_ELSEWHERE = _c(r"\b(?:on|in|using|with|via|from) (?:the )?(?:google|bing|web|internet|net|duckduckgo|chrome|edge|firefox|brave|browser|online|new tab|another tab|(?:my|this|the) (?:pc|computer|laptop|files?|mails?|inbox|notes|folder|downloads|documents)|file explorer|chat ?gpt|claude|wikipedia|start menu)\b|^(?:google|the (?:web|internet)|online|(?:for |through |in )?my (?:pc|computer|laptop|files?|mails?|e-?mails?|inbox|notes|folders?|downloads|documents|chats?|messages|contacts))\b|\bfiles?\b.*\b(?:pc|computer|folder)\b")
_THEN_ACT = re.compile(r"(?:[,.;]\s*|\s)(?:and|then|and then|after that)\s+(?:please |just )*(?:open|close|click|play|select|choose|pick|watch|tell|show|scroll|save|like|add|buy|book|send|write|type|skip|pause|sort|filter|go|read|give|find|compare|download|copy|start|make|put|list|summari[sz]e|check)\b", re.IGNORECASE)
_SPLIT = re.compile(r"\s*[,;.]?\s+(?:and then|then|and|after that)\s+|\s*[,;]\s+|\.\s+", re.IGNORECASE)
_ON_SITE = _c(r"(?P<q>.+) (?:on|in) (?P<site>[\w. ]{2,20}?)(?: (?:app|website|site))?")
_NOT_A_QUERY = _c(r"(?:it|this|that|them|there|here|again|something|(?:the |a |my )?(?:button|menu|icon|link|field|box|tab|window|mouse|cursor|option|settings?|word .+|text .+)|(?:the |a )?(?:next|previous|first|second|third|last|cheapest|best) (?:one|result|video|item)|out .+|at .+|after .+|like .+|forward .+|whether .+|if .+)")
_NAMED = _c(rf"(?:click|open|play|watch|select|choose|pick|start|go to|show(?: me)?|put on|press|tap|find|see)(?: on)? (?:the |that |this )?(?:(?P<kind>{_VIDEO}|one|result|link|article|post|product|item|playlist|channel|page|story|news|book|course|job|recipe|answer|question)s?(?P<called> (?:which |that )?(?:is |are |was )?(?:called|named|titled|about|on|of|by|from|saying|says|with(?: the)? (?:title|name|words?)|where|for))? )?(?P<name>.+?)(?: (?P<after>video|one|song|movie|clip|article|post|result))?")


def _bare(text: str) -> str:
    t = " ".join(text.replace("’", "'").split()).strip(" .,!?")
    return _AFTER.sub("", _POLITE.sub("", t)).strip(" .,!?")


def _onoff(m: re.Match[str]) -> bool | None:
    said = next((m[g] for g in ("on", "on2", "on3") if m[g]), "")
    if said:
        return said.lower() == "on"
    verb = (m.groupdict().get("verb") or "").lower()
    return None if not verb else verb not in ("hide", "disable", "remove", "stop")


def read(text: str) -> Order | None:
    """What such a sentence orders, from its words alone. None: it is something else."""
    t = in_figures(_bare(text))
    if not t or len(t) > 160:
        return None
    if _SKIP_AD.fullmatch(t):
        return Order("ad", {"said": True})
    if _SKIP.fullmatch(t):
        return Order("ad", {"said": False})
    if m := _SKIP_PART.fullmatch(t):
        return Order("part", {"name": m[1].lower()})
    if (m := _SEEK.fullmatch(t)) and not re.search(r"\b(?:back|backwards?|forwards?|forward it|ahead|go|jump|skip|move|rewind|rewind it|seek|scrub|wind) to (?:the )?\d", t, re.IGNORECASE):  # "back to 2 minutes 30" is a place, "back 10 seconds" a way
        way = (m["way"] or m["way2"] or m["way3"] or "").lower()
        verb = (m["verb"] or "").lower()
        if way or verb not in ("go", "play", "move", "seek") and not verb.startswith(("take", "bring", "wind")):
            back = way.startswith(("back", "behind")) or verb == "rewind" or not way and bool(re.search(r"\blast\b", t, re.IGNORECASE))
            return Order("seek", {"by": (-1 if back else 1) * _seconds(m["long"] or m["long2"])})
    if m := _GO_TO.fullmatch(t):
        spot = (m["spot"] or "").lower()
        if m["clock"] or m["long"]:
            return Order("goto", {"at": _seconds(m["clock"] or m["long"])})
        if m["no"]:
            return Order("goto", {"at": float(m["no"]) * (60 if m["unit"].lower() == "minute" else 1)})
        return Order("goto", {"share": int(m["share"]) / 100 if m["share"] else 0.0 if spot in ("beginning", "start", "zero") else 1.0 if spot == "end" else 0.5})
    if _AGAIN.fullmatch(t):
        return Order("goto", {"share": 0.0, "play": True})
    if (m := _SEEK_BIT.fullmatch(t)) and (m["bit"] or not (m["way"] or "").lower().startswith(("back", "on"))):  # "go back" alone is the browser's
        back = (m["way"] or m["verb"]).lower().startswith(("back", "rewind"))
        return Order("seek", {"by": -10.0 if back else 10.0})
    if (m := _RATE.fullmatch(t)) and (m["x"] or m["word"] and re.search(r"speed|\bas (?:fast|quick)|^(?:play|watch|run)\b", t, re.IGNORECASE) or m["n"] and "speed" in t.lower()):
        rate = float(m["x"] or m["n"] or {"double": 2, "twice": 2, "half": 0.5}.get(m["word"].lower(), 1))
        return Order("speed", {"to": rate}) if 0.1 <= rate <= 16 else None
    if m := _FASTER.fullmatch(t):
        slow = re.match(r"slow", m["way"] or m["up"] or t, re.IGNORECASE) or re.match(r"decrease|reduce|lower", m["more"] or "", re.IGNORECASE)
        return Order("speed", {"step": -1 if slow else 1})
    if m := _CC.fullmatch(t):
        return Order("captions", {"on": _onoff(m)})
    if m := _AUTO.fullmatch(t):
        return Order("autoplay", {"on": _onoff(m)})
    if m := _WIDE.fullmatch(t):
        return Order("theater", {"on": not (m["out"] or m["off"])})
    if _MINI.fullmatch(t):
        return Order("mini")
    if _UNFULL.fullmatch(t):
        return Order("full", {"on": False})
    if _FULLER.fullmatch(t):
        return Order("full", {"on": True})
    if _PAUSE.fullmatch(t):
        return Order("pause")
    if _GO_ON.fullmatch(t):
        return Order("play")
    if m := _NEXT.fullmatch(t):
        if m["which"] and m["which"].lower() == "last":
            return None  # the last one of the list on the page
        return Order("next" if m["skip"] or m["n"] or m["which"].lower() == "next" else "previous")
    if (m := _QUALITY.fullmatch(t)) and (re.search(r"quality|resolution|\d ?[pk]\b|\bhd\b", t, re.IGNORECASE)):
        best = (m["best"] or "").lower()
        to = f"{m['p']}p" if m["p"] else {"4": "2160p", "8": "4320p"}[m["k"]] if m["k"] else "1080p" if m["hd"] and "full" in m["hd"].lower() else "720p" if m["hd"] else "auto" if best.startswith("auto") else "low" if best in ("lowest", "worst", "minimum") else "high"
        return Order("quality", {"to": to})
    if (m := _LIKE.fullmatch(t)) and not _ORDINAL.search(t):
        what = (m["w"] or m["w2"] or m["w3"]).lower()
        if t.lower() not in ("like that", "like it", "like this") or m["w2"]:
            return Order("mark", {"what": "dislike" if what in ("dislike", "downvote", "thumbs down") else "like", "on": not (m["un"] or m["w3"])}, player=False)
    if (m := _FOLLOW.fullmatch(t)) and not _ORDINAL.search(t):
        return Order("mark", {"what": "follow", "on": not m["un"]}, player=False)
    if (m := _SAVE.fullmatch(t)) and m["list"]:
        name = re.sub(r"(?i)\s*(?:playlist|list)$", "", m["list"])
        return Order("collect", {"list": "Watch later" if "later" in name.lower() or name.lower() == "watch" else re.sub(r"(?i)^(?:the|my) ", "", name)})
    if (m := _KEEP.fullmatch(t)) and not _ORDINAL.search(t):
        return Order("mark", {"what": "save", "on": not m["un"]}, player=False)
    if _SHARE.fullmatch(t):
        return Order("share", player=False)
    if m := _COMMENTS.fullmatch(t):
        return Order("show", {"name": m["part"].lower()}, player=False)
    if _RESULTS.fullmatch(t):
        return Order("results", player=False)
    if _HOME.fullmatch(t):
        return Order("home", player=False)
    if (m := _SORT.fullmatch(t)) and not re.search(r"\b(?:files?|folders?|downloads|documents|table|rows?|columns?|desktop|sheet|cells?|a to z in)\b", t, re.IGNORECASE) and not re.match(r"order (?:a|an|another|some|\d+)\b(?!.* by )", t, re.IGNORECASE):  # "order three of these" is buying
        return Order("sort", {"by": re.split(r"[,;.] ", m["by"])[0], "how": "sort" if m["how"].lower() in ("sort", "order", "arrange") else "filter"}, player=False)
    if (m := _SEARCH.fullmatch(t)) and (m["here"] or not t.lower().startswith("type")) and not _THEN_ACT.search(t) and not _NOT_A_QUERY.fullmatch(m["q"]) and not _ELSEWHERE.search(t[m.start("q"):]):
        said = _bare(text)  # numbers as they were said
        q = _SEARCH.fullmatch(said)
        return Order("search", {"q": re.sub(r"^(?:an?|some) (?=\w)|^(?:me )?(?:(?:some|a few|good|any) )*(?:videos?|clips?|something|anything|things?|stuff|products?|articles?|posts?|results?) (?:about|on|of|for|with) (?=\w)", "", (q or m)["q"].strip(" \"“”'"), flags=re.IGNORECASE), "here": bool(m["here"]), "find": t.lower().startswith("find")}, player=False)
    return None


def named(text: str) -> tuple[str, bool] | None:
    """"Click on the video piano for people who cannot sleep": the name, and whether it is surely the name of something on a list."""
    t = _bare(text)
    m = _NAMED.fullmatch(t)
    if not m or not m["name"] or _THEN_ACT.search(t):
        return None
    name = m["name"].strip(" \"“”'")
    if len(re.findall(r"\w+", name)) < 1 or re.fullmatch(r"(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|next|previous|\d+(?:st|nd|rd|th))(?: \w+)?", name, re.IGNORECASE) or re.match(r"(?:first|second|third|next|\d+(?:st|nd|rd|th))\b", name, re.IGNORECASE):
        return None
    if re.match(r"(?:right )?(?:after|before|next to) (?:this|that|it)\b|(?:right )?from (?:the )?(?:very )?(?:top|start|beginning|middle|half\w*)\b", name, re.IGNORECASE):
        return None  # "the one after this": a place, and no name
    return name, bool(m["kind"] and m["kind"].lower() != "page" or m["after"])


# ---------------------------------------------------------------- what is there

_SKIP_BUTTON = re.compile(r"skip(?: the)?(?: (?:ads?|advert\w*|ad now|video|trial))?\W*$", re.IGNORECASE)
_AD_RUNS = re.compile(r"\bskip (?:ad )?in \d|\b(?:video|content) (?:will|starts?|plays?|resumes?) .{0,20}after\b.{0,8}\bads?\b|^\W*(?:sponsored|ad|advertisement)\W*\d+ of \d+|^ad\W+\d+:\d\d|\byour (?:video|show) (?:will )?(?:resumes?|starts?|begins?)|\bad (?:will end|ends) in\b|\bvisit advertiser", re.IGNORECASE)
_PRESSABLE = ("button", "splitbutton", "menuitem", "radio", "checkbox", "listitem", "link", "tab", "custom", "combobox")
_OWN_THINGS = re.compile(r"\b(?:mails?|messages?|chats?|contacts?|people|drive|files?|folders?|conversations?|settings|docs|notes|calendar|channels in|members|inbox|menus?|address|location|commands?|code|repositor)\b", re.IGNORECASE)
_ENGINE = re.compile(r"(?:^|\.)(?:google\.[a-z.]+|bing\.com|duckduckgo\.com|ecosia\.org|startpage\.com|search\.yahoo\.com|search\.brave\.com)$", re.IGNORECASE)


def _host(address: str) -> str:
    return urlsplit(address if "://" in address else "https://" + address).netloc.lower().removeprefix("www.") if address else ""


def _site(host: str) -> str:
    """"music.youtube.com" and "youtube.com" are one site; "a.co.uk" and "b.co.uk" are two."""
    parts = host.split(".")
    return ".".join(parts[-3:] if len(parts) > 2 and len(parts[-2]) <= 3 and len(parts[-1]) == 2 else parts[-2:])


def site_of(address: str) -> str:
    """The site of an address, "" for a search engine: what is searched there is meant for the whole web."""
    host = _host(address)
    return "" if _ENGINE.search(host) else _site(host)


_KNOWN = frozenset(_site(_host(a)) for a in apps.WEB_APPS.values()) | frozenset(_site(_host(a)) for a in media.SITES.values())


def browser(o: Observation) -> bool:
    return o.window.process in screen.BROWSER_PROCESSES


def _inside(e: Element, o: Observation) -> bool:
    """On the page itself, not one of the browser's own buttons or tabs."""
    pages = [d.rect for d in o.elements if d.kind == "document"]
    return not pages or any(p.contains(*e.center) for p in pages)


def control(o: Observation, pattern: str, kinds: tuple[str, ...] = _PRESSABLE) -> Element | None:
    """The largest control of the page whose name begins like this."""
    return max((e for e in o.elements if e.kind in kinds and re.match(rf"\W*(?:{pattern})", e.name, re.IGNORECASE) and _inside(e, o)), key=lambda e: (e.kind in ("button", "splitbutton"), e.rect.width * e.rect.height), default=None)


def skip_button(o: Observation) -> Element | None:
    return next((e for e in o.elements if e.kind in ("button", "splitbutton", "link", "custom") and _SKIP_BUTTON.match(e.name) and _inside(e, o)), None)


def ad(o: Observation) -> bool:
    """Is an advertisement running before or in the film?"""
    return skip_button(o) is not None or any(_AD_RUNS.search(t) for _, t in o.texts if len(t) < 90) or any(_AD_RUNS.search(e.name) for e in o.elements if len(e.name) < 90 and e.kind != "document")


def player(o: Observation) -> bool:
    """A film or song with its controls is in the window in front."""
    if media._button(o, r"(?:pause|play|replay)\b") is None:
        return False
    return times(o) is not None or control(o, r"(?:(?:enter |exit |view )?full[ -]?screen|(?:un)?mute|seek|captions|subtitles|volume)\b", (*_PRESSABLE, "slider")) is not None


def watching(o: Observation) -> bool:
    """The page of a film, also when it was scrolled down and the player is not to be seen."""
    return player(o) or bool(browser(o) and media._PLAYS.search(urlsplit(_full(media._address(o))).path))


def _full(address: str) -> str:
    return address if "://" in address else "https://" + address


_CLOCKS = re.compile(r"(?<![\d:])(\d+:\d\d(?::\d\d)?)\s*(?:/|of|\|)\s*(\d+:\d\d(?::\d\d)?)(?![\d:])")
_SAID_TIMES = re.compile(r"(.+?) (?:of|/|out of) (.+)", re.IGNORECASE)


def seek_bar(o: Observation) -> Element | None:
    bars = [e for e in o.elements if e.kind == "slider" and _inside(e, o) and not re.search(r"volume|brightness|zoom|quality", e.name, re.IGNORECASE)]
    return max(bars, key=lambda e: (bool(re.search(r"seek|progress|time|scrub|position", e.name, re.IGNORECASE)), e.rect.width), default=None)


def times(o: Observation) -> tuple[float, float] | None:
    """Where the film is, and how long it is, in seconds."""
    bar = seek_bar(o)
    if bar and bar.value and (m := _SAID_TIMES.fullmatch(bar.value.strip())):
        now, whole = (_seconds(x) for x in m.groups())
        if whole > 0:
            return now, whole
    for text in [bar.value or "" if bar else "", *(t for _, t in o.texts), *(e.name for e in o.elements if e.kind in ("text", "button"))]:
        if len(text) < 60 and (m := _CLOCKS.search(text)):
            return _seconds(m[1]), _seconds(m[2])
    clocks = [t.strip() for _, t in o.texts if re.fullmatch(r"\s*\d+:\d\d(?::\d\d)?\s*", t)]
    if bar and len(clocks) == 2 and _seconds(clocks[0]) <= _seconds(clocks[1]):  # a player that writes them on both sides
        return _seconds(clocks[0]), _seconds(clocks[1])
    return None


def told(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def search_box(o: Observation) -> Element | None:
    """The page's own search box, not the browser's bar."""
    boxes = [e for e in o.elements if e.editable and not e.password and not is_address(e, o) and _inside(e, o) and (safety.is_search_field(e) or re.search(r"\b(?:search|find|look for)\b", f"{e.name} {e.near or ''}", re.IGNORECASE))]
    return min(boxes, key=lambda e: (e.rect.top // 60, -e.rect.width), default=None)


def likeness(said: str, title: str) -> tuple[float, float]:
    """How much of what was said is in this title, and how much of the title was said. Words that were heard a little wrong count."""
    words = [w for w in names.plain(said).split() if w not in _SMALL] or names.plain(said).split()
    parts = [w for w in names.plain(title).split() if w not in _SMALL]
    if not words or not parts:
        return 0.0, 0.0
    joined = "".join(parts)

    def one(w: str) -> float:
        if w in parts or len(w) > 4 and w in joined:
            return 1.0
        near = max(names.likeness(w, p) for p in parts) if len(w) > 2 else 0.0
        return near if near >= 0.74 else 0.0

    hits = sum(one(w) for w in words)
    return hits / len(words), min(1.0, hits / len(parts))


def rows(o: Observation, wide: bool) -> list[Element]:
    """What can be opened on this page: videos, or, if ``wide``, every link with a title."""
    found = media.found(o)
    if found or not wide:
        return found
    best: dict[str, Element] = {}
    for e in o.elements:
        if e.kind in ("link", "listitem", "button") and len(e.name) > 5 and _inside(e, o) and e.name not in best:
            best[e.name] = e
    return sorted(best.values(), key=lambda e: (e.rect.top, e.rect.left))


def fitting(said: str, found: list[Element], sure: bool) -> list[Element]:
    """The ones with this name: one, or several that fit equally well."""
    points = []
    for e in found:
        a, b = likeness(said, media.title(e))
        count = len([w for w in names.plain(said).split() if w not in _SMALL])
        if a >= (0.72 if sure and count > 2 else 0.8 if sure else 0.88) and (sure or b >= 0.45 and count > 1 or names.plain(said) == names.plain(media.title(e))):
            points.append((a + 0.35 * b, e))
    if not points:
        return []
    top = max(p for p, _ in points)
    return [e for p, e in points if top - p < 0.04]


# ---------------------------------------------------------------------- acting

_KEYS = {"captions": "c", "theater": "t", "full": "f", "mini": "i", "next": "shift+n", "previous": "shift+p", "play": "k", "pause": "k"}  # of YouTube; many players took them over, but only there they are sure


class OnPage(_Base):
    """Mixed into the agent."""

    _named_site = ""  # the site that was opened by its name or searched last: "search ..." is meant for it
    _searched_for = ""
    _filters: frozenset[tuple[str, str]] = frozenset()  # (address, name) of filters that were set, for pages that do not show it
    _moved_at = 0.0  # when the last order opened another page
    _looked_like: Any = None
    _clicked: Any  # agent.py
    _not_for_page = ""  # a sentence that this page has nothing for

    def _read_order(self, text: str) -> Order | None:
        return read(text)

    def is_for_page(self, task: str) -> bool:
        """Is this an order for the page in front, or several of them?"""
        if task == self._not_for_page or self.unfinished.work and followups.resumes(task) is not None:
            return False  # "continue" is meant for the task that was cut short
        return self._page_way(task) is not None or bool(self._in_a_row(task))

    def _in_a_row(self, task: str) -> list[str]:
        """"Skip the ad and make it full screen": each part is known, and the first is about this page."""
        from . import instant

        parts = [p.strip() for p in _SPLIT.split(task) if p and p.strip()]
        known = 1 < len(parts) <= 5 and all((order := self._read_order(p)) is not None and (order.do != "press" or self._page_way(p) is not None or re.match(r"(?:press|click|tap|hit)\b", p, re.IGNORECASE)) or re.match(r"(?:please )?(?:open|play|watch|click|start|put on|show|go to|select|choose)\b", p, re.IGNORECASE) and named(p) or instant.parse(p) for p in parts)
        return parts if known and self._page_way(parts[0]) is not None else []

    def _made_of_a_wish(self, task: str) -> bool:
        """Were these orders worked out by the AI from another sentence?"""
        return False

    def _parts(self, task: str) -> list[str]:
        return [task] if self._page_way(task) else self._in_a_row(task)

    def _on_page(self, task: str, control: Control, steps: list[str]) -> Any:
        """Do it on the page in front, one order or several in a row. None: this sentence is not about the page."""
        from . import instant
        from .agent import RunResult

        self._focus_target()
        parts = self._parts(task)
        done: list[str] = []
        for n, part in enumerate(parts):
            if n:
                control.sleep(0.4)
                self._moved_at = time.monotonic()
            way = self._page_way(part)
            if way is not None:
                try:
                    done.append(way(control))
                except NotHere:
                    if len(parts) == 1:
                        break
                    raise LookupError(f"I see nothing on this page for “{part}”") from None
            elif commands := instant.parse(part):
                done.append(self._run_instant(commands, control, []).summary.rstrip("."))
            elif n and self._made_of_a_wish(task):
                continue  # "go back ten seconds and play it once more": it plays already
            else:
                raise LookupError(f"I did not understand “{part}”")
            steps.append(done[-1])
        if any(re.match(r"(?:searched|opened “|opened the|back at|this is the home|chose)", d, re.IGNORECASE) for d in done):
            self._moved_at = time.monotonic()
        if not done:
            self._not_for_page = task
            if self._made_of_a_wish(task):  # it is about this page, so nothing else can be meant
                return RunResult(f"I looked for a way to “{parts[0][:60]}”, but I do not see one on this page.", False, steps)
            return None
        said = "; ".join(done)
        return RunResult(said[:1].upper() + said[1:] + ".", True, steps)

    def _page_way(self, text: str) -> Callable[[Control], str] | None:
        """How this sentence is done on the page in front; None if it is not about it."""
        order, called = self._read_order(text), named(text)
        if order is None and called is None:
            return None
        try:
            o = self._look_once()
            while self._still_loading(o):  # the next sentence often comes before the list is there
                time.sleep(0.25)
                o = self._observe()
        except (OSError, LookupError, ValueError, RuntimeError):
            return None
        if order is not None and self._fits(order, o):
            return lambda control: str(getattr(self, f"_page_{order.do}")(order.args, control))
        if called is not None and browser(o) and (order is None or order.do not in ("search",)):
            name, sure = called
            found = fitting(name, rows(o, sure), sure)
            if found or sure and media.found(o) and len(names.plain(name).split()) > 1:
                return lambda control: self._open_titled(name, control)
        return None

    def _still_loading(self, o: Observation) -> bool:
        """A page that was opened a moment ago and still changes, or shows no more than its frame."""
        if time.monotonic() - self._moved_at > LOADS or not browser(o):
            return False
        now = [(e.name, e.rect.top) for e in o.elements if e.kind != "slider"], len(o.texts)
        same, self._looked_like = now == self._looked_like, now
        waits = any(re.match(r"\W*(?:loading|please wait|just a moment)\b", t, re.IGNORECASE) for _, t in o.texts)
        if same and not waits:
            self._moved_at = 0.0
            return False
        return True

    def _fits(self, order: Order, o: Observation) -> bool:
        here = media._address(o)
        if order.do == "search":
            return self._search_is_meant_here(order, o)
        if order.do == "ad":
            return ad(o) or watching(o)
        if order.player:
            if order.do in ("pause", "play"):
                return media._button(o, rf"{order.do}\b") is not None and player(o)
            return watching(o)
        if not browser(o):
            return order.do == "mark" and self._mark_button(order.args["what"], o) != []
        if order.do == "mark":
            return bool(self._mark_button(order.args["what"], o))
        if order.do == "share":
            return control(o, r"share\b", ("button", "splitbutton", "link")) is not None
        if order.do == "show":
            return watching(o) or self._heading(order.args["name"], o) is not None
        if order.do == "home":
            return bool(here) and not _ENGINE.search(_host(here))
        if order.do == "results":
            return bool(here)
        if order.do == "sort":
            return bool(self._choice(order.args["by"], o)) or control(o, r"(?:sort|filters?|search filters|order|all filters|refine)\b") is not None
        return True

    # ------------------------------------------------------------- small parts

    def _hit(self, e: Element, o: Observation, control: Control, asked: bool = False) -> None:
        """Click it. ``asked``: the user ordered exactly this, and it neither sends, pays nor deletes, whatever the word on it may mean elsewhere."""
        if asked:
            control.checkpoint()
            self._ensure_target()
            self.host.point(*e.center)
            self._clicked = (e.rect, o.window.hwnd, time.monotonic())
            inputs.click(*e.center, control)
        else:
            self._click_element(e, media._seen(o), control)

    def _then(self, test: Callable[[Observation], Any], control: Control, seconds: float = 3.0) -> tuple[Observation, Any]:
        found: tuple[Observation, Any] = self._until(test, control, seconds)
        return found

    def _key_for_player(self, key: str, control: Control) -> bool:
        """The player's own key, but never into a box where it would be a letter."""
        o = self._observe()
        if "youtube." not in _host(media._address(o)):
            return False
        if o.focused is not None and (o.focused.editable or is_address(o.focused, o)):
            return False
        self._ensure_target()
        inputs.press(key, control)
        return True

    def _back_to_player(self, control: Control) -> Observation:
        """Up to the player, if the page was scrolled down."""
        o = self._observe()
        for _ in range(8):
            if player(o) or ad(o) or not browser(o):
                break
            before = [e.rect.top for e in o.elements]
            try:
                self._do_scroll({"direction": "up"}, media._seen(o), control)
            except LookupError:
                break
            control.sleep(0.3)
            o = self._observe()
            if [e.rect.top for e in o.elements] == before:
                break
        return o

    def _clear_of_ad(self, control: Control) -> None:
        o = self._back_to_player(control)
        if ad(o) and not player(o):
            raise LookupError("an advertisement is still running. Say “skip”, and I go on to the video")

    # ----------------------------------------------------------------- orders

    def _page_ad(self, args: dict[str, Any], control: Control) -> str:
        skipped, ends = 0, time.monotonic() + 45
        o = self._observe()
        if not ad(o):
            return "no advertisement is running now, so there is nothing to skip. Say “next video” or, for example, “skip 10 seconds”"
        waited = False
        while time.monotonic() < ends:
            if button := skip_button(o):
                self._hit(button, o, control, asked=True)
                o, gone = self._then(lambda now: (skip_button(now) is None), control, 3)
                if not gone:
                    raise safety.Unverified("I clicked skip, but the advertisement is still there.")
                skipped += 1
                o, more = self._then(ad, control, 0.8)  # often there are two
                if not more:
                    return "skipped the advertisement" + ("s" if skipped > 1 else "")
            elif not ad(o):
                return "the advertisement is over" if not skipped else "skipped the advertisement"
            elif not waited:
                waited = True
                self.host.status("The advertisement cannot be skipped yet. I skip it as soon as it can be…")
            control.sleep(0.3)
            o = self._observe()
        raise LookupError("this advertisement has no button to skip it; the video starts by itself after it")

    def _page_part(self, args: dict[str, Any], c: Control) -> str:
        name = str(args["name"])
        o, button = self._then(lambda o: control(o, rf"skip (?:the )?{name[:5]}"), c, 1.5)
        if button is None:
            raise LookupError(f"this player shows no button to skip the {name}. Say, for example, “skip 30 seconds”")
        self._hit(button, o, c)
        return f"skipped the {name}"

    def _page_seek(self, args: dict[str, Any], control: Control) -> str:
        self._clear_of_ad(control)
        by = float(args["by"])
        o = self._observe()
        now = times(o)
        if now is not None:
            return self._bring_to(min(max(now[0] + by, 0), now[1] - 1), control, "forward" if by > 0 else "back")
        if browser(o) and (o.focused is None or not o.focused.editable):
            self._ensure_target()
            inputs.press("right" if by > 0 else "left", control, max(1, round(abs(by) / 5)))
            raise safety.Unverified("I pressed the arrow key for it, but this player does not show me where the video is.")
        raise LookupError("this player does not show me where the video is, so I cannot move it")

    def _page_goto(self, args: dict[str, Any], control: Control) -> str:
        self._clear_of_ad(control)
        now = times(self._observe())
        if now is None:
            raise LookupError("this player does not show me how long the video is, so I cannot go to a place in it")
        at = float(args["at"]) if "at" in args else now[1] * float(args["share"])
        if at > now[1]:
            raise LookupError(f"this video is only {told(now[1])} long")
        done = self._bring_to(min(at, now[1] - 1), control, "")
        o = self._observe()
        if args.get("play") and (play := media._button(o, r"(?:play|replay)\b")):
            self._hit(play, o, control)
        return done

    def _bring_to(self, at: float, control: Control, way: str) -> str:
        """To this second: first with the bar of the player, then step by step with the keys, until the player itself says so."""
        o = self._observe()
        last = times(o) or (0.0, 1.0)
        began, close = time.monotonic(), 3.0
        for _ in range(4):
            bar, now = seek_bar(o), times(o) or last
            off = at - now[0]
            if abs(off) <= (close if at > 1 or began < time.monotonic() - 1 else 0.5):
                break
            pixel = now[1] / max(bar.rect.width, 1) if bar else 99.0
            typing = o.focused is not None and (o.focused.editable or is_address(o.focused, o))
            tube = "youtube." in _host(media._address(o))
            steps = round(abs(off) / 5)
            if at <= 1 and tube and not typing:
                keys = [("0", 1)]
            elif not typing and tube and (steps <= 12 or bar is None):
                keys = [("l" if off > 0 else "j", steps // 2), ("right" if off > 0 else "left", steps % 2)]
            elif bar is not None and (abs(off) > 2 * pixel or typing):
                x = bar.rect.left + round(bar.rect.width * min(max(at / now[1], 0.0), 1.0))
                control.checkpoint()
                self._ensure_target()
                y = bar.center[1]
                self.host.point(x, y)
                inputs.click(min(max(x, bar.rect.left), bar.rect.right - 1), y, control)
                keys = []
            else:
                keys = [("right" if off > 0 else "left", steps)]
            for key, times_ in keys:
                if times_:
                    self._ensure_target()
                    inputs.press(key, control, times_)
            before = now[0]
            o, moved = self._then(lambda n: (t := times(n)) is not None and abs(t[0] - before) > 1.2, control, 1.5)
            close = 3.0 + (time.monotonic() - began) * 1.5  # it plays on meanwhile
            if not moved:
                break
        now = times(o) or last
        if abs(now[0] - at) > max(close, 0.02 * now[1]) + 3:
            raise safety.Unverified(f"I tried to go to {told(at)}, but the player is at {told(now[0])}.")
        return f"went {way} to {told(now[0])}".replace("  ", " ")

    def _state(self, o: Observation, pattern: str) -> tuple[Element | None, bool | None]:
        """A switch of the player and whether it is on: some say it by their state, others by their name."""
        e = control(o, pattern)
        if e is None:
            return None, None
        if re.search(r"\b(?:exit|turn off|disable|hide|default view)\b|\bis on\b", e.name, re.IGNORECASE):
            return e, True
        if re.search(r"\b(?:turn on|enable|show|enter)\b|\bis off\b", e.name, re.IGNORECASE):
            return e, False
        return e, e.selected

    def _switch(self, what: str, pattern: str, on: bool | None, c: Control, says: tuple[str, str]) -> str:
        self._clear_of_ad(c)
        o = self._observe()
        e, was = self._state(o, pattern)
        if on is None:
            on = not was
        if was is on:
            return f"{says[0] if on else says[1]} already"
        if e is not None:
            self._hit(e, o, c)
        elif not (key := _KEYS.get(what)) or not self._key_for_player(key, c):
            raise LookupError(f"I see no button for that ({what}) in this player")
        _, now = self._then(lambda n: self._state(n, pattern)[1] is on, c, 1.5)
        if was is not None and not now:
            raise safety.Unverified("I pressed the button for it, but it does not look changed.")
        return says[0] if on else says[1]

    def _page_captions(self, args: dict[str, Any], c: Control) -> str:
        return self._switch("captions", r"(?:turn (?:on|off) |show |hide |enable |disable )?(?:subtitles|captions|closed captions|cc)\b", args.get("on"), c, ("the subtitles are on", "the subtitles are off"))

    def _page_autoplay(self, args: dict[str, Any], c: Control) -> str:
        return self._switch("autoplay", r"(?:turn (?:on|off) |disable |enable )?auto-?play\b", args.get("on"), c, ("autoplay is on", "autoplay is off"))

    def _page_theater(self, args: dict[str, Any], c: Control) -> str:
        self._clear_of_ad(c)
        o = self._observe()
        e = control(o, r"(?:(?:exit |enter )?(?:theat(?:er|re)|cinema) mode|default view)\b")
        wide = e is not None and bool(re.match(r"default|exit", e.name, re.IGNORECASE))
        if e is None and not self._key_for_player("t", c):
            raise LookupError("this player has no theater mode")
        if e is not None and wide is args["on"]:
            return "it is like that already"
        if e is not None:
            self._hit(e, o, c)
        return "theater mode" if args["on"] else "the normal view again"

    def _page_mini(self, _: dict[str, Any], c: Control) -> str:
        self._clear_of_ad(c)
        o = self._observe()
        if e := control(o, r"(?:mini ?player|picture[ -]in[ -]picture|open mini)"):
            self._hit(e, o, c)
        elif not self._key_for_player("i", c):
            raise LookupError("this player has no small player")
        return "the video is in the small player"

    def _page_full(self, args: dict[str, Any], c: Control) -> str:
        on = bool(args["on"])
        self._back_to_player(c)
        pattern = r"(?:(?:view |play |enter |go |exit |leave |close )?(?:in )?full[ -]?screen|collapse video|exit full)\b"
        o = self._observe()
        e = control(o, pattern)
        full = e is not None and bool(re.match(r"\W*(?:exit|leave|close|collapse)", e.name, re.IGNORECASE))
        if e is None and ad(o) and on:
            raise LookupError("this advertisement hides the button for the full screen. Say “skip” first")
        if full is on and e is not None:
            return "the video fills the screen already" if on else "the video is not in full screen"
        if e is not None:
            self._hit(e, o, c)
        elif not on:
            self._ensure_target()
            inputs.press("esc", c)
        elif not self._key_for_player("f", c):
            return str(self._do_full_video({}, None, c))

        def done(n: Observation) -> bool:
            b = control(n, pattern)
            return b is not None and bool(re.match(r"\W*(?:exit|leave|close|collapse)", b.name, re.IGNORECASE)) is on

        _, sure = self._then(done, c, 2)
        says = "the video fills the screen" if on else "the video is small again"
        return says if sure or e is None else says + ", as far as I can see"

    def _page_pause(self, _: dict[str, Any], c: Control) -> str:
        return self._play_or_pause(r"pause\b", r"play\b", "paused", c)

    def _page_play(self, _: dict[str, Any], c: Control) -> str:
        return self._play_or_pause(r"play\b", r"pause\b", "playing", c)

    def _play_or_pause(self, press: str, after: str, says: str, c: Control) -> str:
        o = self._observe()
        button = media._button(o, press)
        if button is None:
            raise LookupError("I do not see the button for it any more")
        self._hit(button, o, c)
        _, sure = self._then(lambda n: media._button(n, press) is None or media._button(n, after) is not None, c, 3)
        if not sure:
            raise safety.Unverified("I pressed the button, but nothing changed.")
        return says

    def _page_next(self, _: dict[str, Any], c: Control) -> str:
        return self._other_video(r"(?:next|skip (?:forward|song|track|to next))\b", "next", c)

    def _page_previous(self, _: dict[str, Any], c: Control) -> str:
        return self._other_video(r"(?:previous|prev|skip back)\b", "previous", c)

    def _other_video(self, pattern: str, which: str, c: Control) -> str:
        o = self._back_to_player(c)
        before = (o.window.title, media._address(o))
        button = control(o, pattern, ("button", "splitbutton", "link"))
        if button is not None:
            self._hit(button, o, c)
        elif which == "previous" and browser(o):
            self._ensure_target()
            inputs.press("alt+left", c)  # the one that was seen before this
        elif ad(o):
            raise LookupError("an advertisement is still running. Say “skip”, and I go on to the video")
        elif not self._key_for_player(_KEYS[which], c):
            return str(self._do_media({"do": which}, None, c))
        now, other = self._then(lambda n: names.plain(n.window.title) != names.plain(before[0]) and n.window.title, c, 6)
        if not other:
            raise safety.Unverified(f"I asked the player for the {which} one, but the same one is still open.")
        return f"opened the {which} one: “{_page_title(now)}”"

    # -------------------------------------------------- the menu of the player

    def _menu(self, c: Control) -> Observation:
        o = self._observe()
        if any(e.kind in ("menuitem", "radio") and re.match(r"(?:playback speed|quality|speed)\b", e.name, re.IGNORECASE) for e in o.elements):
            return o
        gear = control(o, r"(?:settings|options|video settings|player settings)\b", ("button", "splitbutton", "menuitem"))
        if gear is None:
            raise LookupError("this player has no menu for that")
        self._hit(gear, o, c)
        o, there = self._then(lambda n: control(n, r"(?:playback speed|speed|quality|\d{3,4}p)\b"), c, 2.5)
        if not there:
            raise LookupError("the menu of this player did not open")
        return o

    def _page_speed(self, args: dict[str, Any], c: Control) -> str:
        self._clear_of_ad(c)
        steps = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0]
        o = self._observe()
        direct = control(o, r"(?:playback speed|playback rate|speed|change (?:playback )?speed)\b", ("button", "splitbutton", "combobox"))
        try:
            if direct is None:
                o = self._menu(c)
                direct = control(o, r"(?:playback speed|speed)\b")
            if direct is None:
                raise LookupError("this player has no choice of speeds")
        except LookupError:
            if "step" in args and self._key_for_player("shift+." if args["step"] > 0 else "shift+,", c):
                return "a step faster" if args["step"] > 0 else "a step slower"
            raise
        now = float(m[0]) if (m := re.search(r"\d+(?:\.\d+)?", f"{direct.name} {direct.value or ''}")) else 1.0
        to = float(args["to"]) if "to" in args else min((s for s in steps if s > now + 0.01), default=2.0) if args["step"] > 0 else max((s for s in steps if s < now - 0.01), default=0.25)
        if abs(to - now) < 0.01:
            self._close_menu(o, c)
            return f"it plays at {to:g} times the normal speed already" if to != 1 else "it plays at the normal speed already"
        self._hit(direct, o, c)
        shown = rf"(?:normal|1(?:\.0+)?\s*x?)\s*(?:\(.*)?$" if to == 1 else rf"{to:g}0*\s*(?:x|times)?\s*$" if to % 1 else rf"{to:g}(?:\.0+)?\s*(?:x|times)?\s*$"  # noqa: F541
        o, choice = self._then(lambda n: next((e for e in n.elements if e.kind in _PRESSABLE and _inside(e, n) and e.name != direct.name and re.match(rf"\W*{shown}", e.name, re.IGNORECASE)), None), c, 2.5)
        if choice is None:
            offered = [e.name for e in o.elements if e.kind in ("menuitem", "radio", "listitem") and re.fullmatch(r"\W*(?:[\d.]+\s*x?|normal)\W*", e.name, re.IGNORECASE)]
            self._close_menu(o, c)
            raise LookupError(f"this player does not offer {to:g}" + (f", only {', '.join(offered)}" if offered else ""))
        self._hit(choice, o, c)
        self._close_menu(self._observe(), c)
        return "it plays at the normal speed" if to == 1 else f"it plays at {to:g} times the normal speed"

    def _close_menu(self, o: Observation, c: Control) -> None:
        """A menu that is still open is closed with the button that opened it: Escape would also end the full screen."""
        if any(e.kind == "menuitem" and re.match(r"(?:playback speed|quality|sleep timer)\b", e.name, re.IGNORECASE) for e in o.elements) and (gear := control(o, r"(?:settings|options|video settings|player settings)\b", ("button", "splitbutton"))):
            self._hit(gear, o, c)

    def _page_quality(self, args: dict[str, Any], c: Control) -> str:
        self._clear_of_ad(c)
        o = self._menu(c)
        if entry := control(o, r"quality\b"):
            self._hit(entry, o, c)
        sizes = lambda n: [(int(m[1]), e) for e in n.elements if e.kind in _PRESSABLE and (m := re.match(r"\W*(\d{3,4})p", e.name)) and not re.search("premium", e.name, re.IGNORECASE)]  # noqa: E731
        o, found = self._then(sizes, c, 2.5)
        to = str(args["to"])
        choice = control(o, r"auto\b", ("menuitem", "radio", "listitem", "button")) if to == "auto" else None
        if found and to in ("high", "low"):
            choice = (max if to == "high" else min)(found, key=lambda s: s[0])[1]
        elif found and to != "auto":
            choice = next((e for n, e in found if f"{n}p" == to), None)
        if choice is None:
            self._close_menu(o, c)
            raise LookupError(f"this video is not offered in {to}" + (f", only in {', '.join(f'{n}p' for n, _ in found)}" if found else ""))
        name = choice.name.strip()
        self._hit(choice, o, c)
        return f"the quality is set to {name}"

    # ------------------------------------------------- like, follow, save, share

    def _mark_button(self, what: str, o: Observation) -> list[Element]:
        pattern, _ = _DOES[what]
        found = [e for e in o.elements if e.kind in ("button", "splitbutton", "checkbox", "custom") and len(e.name) < 120 and re.match(rf"\W*{pattern}", e.name, re.IGNORECASE) and _inside(e, o)]
        return [e for e in found if not any(x is not e and x.rect.contains(*e.center) and x.rect.width * x.rect.height > e.rect.width * e.rect.height for x in found)]

    def _marked(self, what: str, e: Element) -> bool:
        if e.selected is not None and what in ("like", "dislike"):
            return e.selected
        return bool(e.selected) or bool(re.search(_DOES[what][1], e.name, re.IGNORECASE))

    def _further(self, test: Callable[[Observation], Any], c: Control, screens: int = 9) -> tuple[Observation, Any]:
        """Look for it from here to the end of the page."""
        o = self._observe()
        for _ in range(screens):
            if found := test(o):
                return o, found
            top = [(e.name, e.rect.top) for e in o.elements], [r.top for r, _ in o.texts][:30]
            try:
                self._do_scroll({"direction": "down"}, media._seen(o), c)
            except LookupError:
                break
            c.sleep(0.35)
            o = self._observe()
            if ([(e.name, e.rect.top) for e in o.elements], [r.top for r, _ in o.texts][:30]) == top:
                break
        return o, test(o)

    def _page_mark(self, args: dict[str, Any], c: Control) -> str:
        what, on = str(args["what"]), bool(args["on"])
        o = self._observe()
        found = self._mark_button(what, o)
        if not found:
            raise LookupError("I see no button for that on this page")
        found.sort(key=lambda f: (f.rect.top // 30, f.rect.left))
        if nth := int(args.get("nth") or 0):
            if len(found) < abs(nth):
                raise LookupError(f"I count only {len(found)} here")
            found = [found[nth - 1 if nth > 0 else nth]]
        elif name := str(args.get("name") or ""):  # "follow Birch": the button that stands with this name
            def there(n: Observation) -> list[tuple[float, Any]]:
                return [(sum(likeness(name, t)), r) for r, t in [*n.texts, *((x.rect, x.name) for x in n.elements if x.kind in ("link", "text", "heading"))] if likeness(name, t)[0] >= 0.85]

            def its_own(n: Observation) -> list[tuple[float, Any, Element]]:
                """With each spot the first such button beside or below it. The one above belongs to the thing before."""
                buttons = self._mark_button(what, n)
                pairs = [(s, r, [b for b in buttons if b.rect.bottom >= r.top - 12]) for s, r in there(n)]
                return [(s, r, min(below, key=lambda b: (max(b.rect.top - r.bottom, 0), abs(b.center[0] - r.center[0])))) for s, r, below in pairs if below]

            o, spots = self._further(its_own, c, 10)
            if not spots:
                raise LookupError(f"I looked down the page, but I see nothing about “{name}” with such a button")
            found = [max(spots, key=lambda s: s[0])[2]]
        e = found[0] if len(found) == 1 or watching(o) and what != "save" and max(f.rect.top for f in found) - found[0].rect.top > 0 else self._which(found, what, o)
        already = {"like": "liked", "dislike": "disliked", "follow": "followed", "save": "saved"}[what]
        if self._marked(what, e) is on:
            return f"it is {already} already" if on else f"it is not {already}, so there is nothing to take back"
        page = " ".join([e.name, *(t for _, t in o.texts if len(t) < 60)])
        free = not re.search(r"[$€£₹]\s?\d|\d\s?(?:rs|usd|eur|inr)\b|per month|/ ?mo\b", e.name, re.IGNORECASE) and (what != "follow" or watching(o) or re.search(r"\b(?:subscribers?|followers?|following|members)\b", page, re.IGNORECASE))
        name = e.name
        self._hit(e, o, c, asked=bool(on and free))

        def changed(n: Observation) -> bool:
            now = self._mark_button(what, n)
            near = min(now, key=lambda x: abs(x.rect.top - e.rect.top) + abs(x.rect.left - e.rect.left), default=None)
            return near is None or self._marked(what, near) is on or on and near.name != name

        now, sure = self._then(changed, c, 2.5)
        if not sure and not on and (button := control(now, r"(?:unsubscribe|unfollow|remove)\W*$", ("button",))):  # the site asks once more
            self._hit(button, now, c)
            now, sure = self._then(changed, c, 2.5)
        if not sure:
            if re.search(r"\bsign in\b|\blog ?in\b", " ".join(t for _, t in now.texts), re.IGNORECASE):
                raise LookupError("the site wants you to sign in for that. Please do that yourself, and say it again")
            raise safety.Unverified("I clicked the button, but I cannot see that it is marked now.")
        return {"like": "liked it", "dislike": "disliked it", "follow": "followed" if not re.match("subs", name, re.IGNORECASE) else "subscribed", "save": "saved it"}[what] if on else "took it back"

    def _page_collect(self, args: dict[str, Any], c: Control) -> str:
        """Into "Watch later" or another list of the user's."""
        name = str(args["list"])
        o = self._observe()
        button = control(o, r"(?:save|add to (?:playlist|library)|add to)\b", ("button", "splitbutton", "menuitem"))
        if button is None and (more := control(o, r"(?:more actions|more options|more)\b", ("button", "splitbutton"))):
            self._hit(more, o, c)
            o, button = self._then(lambda n: control(n, r"(?:save|add to playlist)\b", ("button", "menuitem", "listitem")), c, 2)
        if button is None:
            raise LookupError("I see no button to save this")
        self._hit(button, o, c)

        def entry(n: Observation) -> Element | None:
            fits = [(likeness(name, e.name), e) for e in n.elements if e.kind in ("checkbox", "radio", "listitem", "menuitem", "button") and e is not button and len(e.name) < 60 and _inside(e, n)]
            good = [(sum(s), e) for s, e in fits if s[0] >= 0.85 and s[1] >= 0.4]
            return max(good, key=lambda g: g[0])[1] if good else None

        o, choice = self._then(entry, c, 3)
        if choice is None:
            raise LookupError(f"I opened the list to save it, but I see no “{name}” there")
        if choice.selected:
            return f"it is in “{name}” already"
        self._hit(choice, o, c)
        _, sure = self._then(lambda n: (x := entry(n)) is None or x.selected, c, 2)
        return f"saved it to “{name}”" if sure else f"clicked “{name}”; I cannot see whether it is saved"

    def _page_share(self, args: dict[str, Any], c: Control) -> str:
        """Only the panel is opened: to whom it goes is for the user to say."""
        o = self._observe()
        button = control(o, r"share\b", ("button", "splitbutton", "link"))
        if nth := int(args.get("nth") or 0):
            every = sorted((e for e in o.elements if e.kind in ("button", "link") and re.match(r"\W*share\b", e.name, re.IGNORECASE) and _inside(e, o)), key=lambda e: e.rect.top)
            button = every[nth - 1 if nth > 0 else nth] if len(every) >= abs(nth) else None
        if button is None:
            raise LookupError("I see no button to share this")
        writes = any((e.editable or e.kind == "edit") and not safety.is_search_field(e) and not is_address(e, o) for e in o.elements)
        before = {e.name for e in o.elements}
        self._hit(button, o, c, asked=re.fullmatch(r"\W*share\W*", button.name, re.IGNORECASE) is not None and not writes)
        now, _sure = self._then(lambda n: {e.name for e in n.elements} - before, c, 2.5)
        new = [e.name for e in now.elements if e.name not in before and e.kind in ("button", "link", "listitem", "menuitem") and 1 < len(e.name) < 30][:6]
        return "opened the ways to share it" + (f": {', '.join(new)}" if new else "") + ". Nothing is sent. Say which one"

    # ------------------------------------------------------- finding the way

    def _heading(self, name: str, o: Observation) -> tuple[int, int] | None:
        """Where a part of the page begins: "214 Comments", "Description"."""
        word = re.escape(name.rstrip("s"))
        pattern = re.compile(rf"\W*(?:[\d.,]+[KM]?\s+)?(?:customer |top |all |product )?{word}s?\b(?:\W+[\d.,]+[KM]?\W*)?.{{0,12}}", re.IGNORECASE)
        spots = [(r.center, t) for r, t in o.texts] + [(e.center, e.name) for e in o.elements if e.kind in ("text", "heading", "tab", "button", "link") and _inside(e, o)]
        return next((p for p, t in spots if len(t) < 40 and pattern.fullmatch(t.strip())), None)

    def _page_show(self, args: dict[str, Any], c: Control) -> str:
        name = str(args["name"])
        o = self._observe()
        if name.startswith(("desc", "transcript", "detail")):
            more = control(o, rf"(?:\.\.\.more|…more|(?:show|read|see) more|more|expand|{name[:6]}\w*)\W*$", ("button", "link", "splitbutton", "tab"))
            more = more or control(o, r"\.\.\.\s*more|…\s*more")
            if more is not None:
                self._hit(more, o, c)
                return f"opened the {name}"
        for _ in range(12):
            if (at := self._heading(name, o)) is not None and at[1] < o.window_rect.bottom - 0.25 * o.window_rect.height:
                return f"here are the {name}" if name.endswith("s") else f"here is the {name}"
            before = [t for _, t in o.texts][:40], [e.rect.top for e in o.elements][:60]
            try:
                self._do_scroll({"direction": "down"}, media._seen(o), c)
            except LookupError:
                break
            c.sleep(0.35)
            o = self._observe()
            if ([t for _, t in o.texts][:40], [e.rect.top for e in o.elements][:60]) == before:
                break
        if self._heading(name, o) is not None:
            return f"here are the {name}" if name.endswith("s") else f"here is the {name}"
        raise LookupError(f"I went down the page, but I see no {name}")

    def _page_home(self, _: dict[str, Any], c: Control) -> str:
        o = self._observe()
        host = _host(media._address(o))
        link = control(o, r"home(?: ?page)?\W*$", ("link", "button", "tab", "listitem", "menuitem")) or next(
            (e for e in o.elements if e.kind == "link" and _inside(e, o) and e.value and urlsplit(_full(e.value)).path in ("", "/") and not urlsplit(_full(e.value)).query and _host(e.value) == host), None)
        before = media._address(o), o.window.title
        if link is None:
            raise LookupError("I see no way to the home page of this site here")
        self._hit(link, o, c)
        now, moved = self._then(lambda n: (media._address(n), n.window.title) != before, c, 6)
        return "this is the home page" if moved else "this is the home page already, as far as I can see"

    def _page_results(self, _: dict[str, Any], c: Control) -> str:
        """Back, page by page, until there is the list again."""
        o = self._observe()
        site, words = _site(_host(media._address(o))), names.plain(self._searched_for)

        def is_list(n: Observation) -> bool:
            address = _full(media._address(n))
            parts = urlsplit(address)
            return bool(re.search(r"(?:^|[?&])(?:q|query|search\w*|s|k|keyword\w*|text|term)=", parts.query, re.IGNORECASE) or re.search(r"/(?:search|results?|s)(?:/|$)", parts.path, re.IGNORECASE)
                        or words and words in names.plain(n.window.title))

        for n in range(5):
            if n and is_list(o):
                return "back at the results"
            before = media._address(o), o.window.title
            if o.focused is not None and o.focused.kind == "combobox":
                inputs.press("esc", c)
            self._ensure_target()
            inputs.press("alt+left", c)
            now, moved = self._then(lambda x: (media._address(x), x.window.title) != before, c, 5)
            if not moved:
                break
            if _site(_host(media._address(now))) != site and not is_list(now) and not _ENGINE.search(_host(media._address(now))):
                break
            o, _ = self._then(is_list, c, 1.0)
        if is_list(self._observe()):
            return "back at the results"
        raise safety.Unverified("I went back, but this does not look like the list of results.")

    def _choice(self, by: str, o: Observation) -> Element | None:
        """The control for "price: low to high", "view count", "under 500"."""
        best: tuple[float, Element] | None = None
        words = "price low to high" if re.search(r"\b(?:cheapest|lowest price|low price|cheap ones)\b", by, re.IGNORECASE) else "price high to low" if re.search(r"\b(?:most expensive|highest price|high price|dearest)\b", by, re.IGNORECASE) else by
        words = re.sub(r"^(?:how (?:many|much) (?:people|persons|viewers).*(?:watched|viewed|seen|saw).*|(?:number of|how many) (?:views|viewers|clicks).*|what (?:most|many) people (?:watched|viewed|saw).*)$|\b(?:most (?:viewed|watched)|views)\b", "view count", words, flags=re.IGNORECASE)
        if re.fullmatch(r"(?:the )?(?:most )?(?:popular(?:ity)?|how popular .*)", words, re.IGNORECASE) and not any(re.search(r"\bpopular", e.name, re.IGNORECASE) for e in o.elements):
            words = "view count" if any(re.search(r"\bviews?\b", e.name, re.IGNORECASE) and e.kind in ("link", "button", "menuitem", "radio", "listitem", "tab") and len(e.name) < 20 for e in o.elements) else "rating"
        words = re.sub(r"\b(?:best|top|highest)[ -]?(?:rated|ratings?|reviewed|reviews|stars)\b", "rating", words, flags=re.IGNORECASE)
        words = re.sub(r"(rating|reviews?|stars|views?|view count|newest),? (?:highest|best|top|most|high to low|from (?:the )?(?:best|highest|top)(?: down)?)$", r"\1", words, flags=re.IGNORECASE)
        words = re.sub(r"^(?:out )?(?:everything|anything|all|those|the ones)?(?: that (?:is|are|has|have))? ?(?:below|under|less than|worse than) (\d(?:\.\d)?) stars?$|^(?:with )?(?:at least|minimum|over|above) (\d(?:\.\d)?) stars?$|^(\d(?:\.\d)?)(?: stars?)? (?:or|and) (?:more|better|higher|above)(?: stars)?$",
                       lambda m: f"{m[1] or m[2] or m[3]} stars and up", words, flags=re.IGNORECASE) if not re.search(r"\bup\b", words, re.IGNORECASE) else words  # "hide everything below four stars"
        words = re.sub(r"\b(?:latest|most recent|date)\b", "newest", words, flags=re.IGNORECASE) if not re.search(r"date", " ".join(e.name for e in o.elements), re.IGNORECASE) else words
        for e in o.elements:
            if e.kind in ("link", "button", "menuitem", "radio", "checkbox", "listitem", "tab") and 1 < len(e.name) < 60 and _inside(e, o) and not re.match(r"(?:sort|filter|remove)\b", e.name, re.IGNORECASE):
                a, b = likeness(words, e.name)
                if (way := _WAY.search(words)) and (other := _WAY.search(e.name)) and way[1][0].lower() != other[1][0].lower():
                    continue  # "high to low" has the same words as "low to high"
                if a >= 0.85 and b >= 0.45 and (best is None or a + b > best[0]):
                    best = a + b, e
        return best[1] if best else None

    def _page_sort(self, args: dict[str, Any], c: Control) -> str:
        by = str(args["by"])
        o = self._observe()
        choice = self._choice(by, o)
        if choice is None:
            opener = control(o, r"(?:sort|order)\b" if args["how"] == "sort" else r"(?:search |all )?(?:filters?|refine)\b") or control(o, r"(?:sort|filters?|search filters|order|all filters|refine)\b")
            lists = [e for e in o.elements if e.kind == "combobox" and _inside(e, o) and re.search(r"\b(?:sort|order(?:ed)? by|arrange)\b", f"{e.name} {e.near or ''}", re.IGNORECASE)
                     or e.kind == "combobox" and re.match(r"(?:relevance|featured|popular\w*|recommended|newest|best match|most relevant|default)\b", e.value or "", re.IGNORECASE)]
            if lists and args["how"] == "sort":
                opener = lists[0]
            if opener is None:
                raise NotHere
            self._hit(opener, o, c)
            o, choice = self._then(lambda n: self._choice(by, n), c, 3)
        if choice is None:
            raise NotHere
        name, here = choice.name, media._address(o)
        if choice.selected or args["how"] == "filter" and choice.selected is None and (here, name) in self._filters:  # a plain link does not show that it is on, and a second click would take the filter off
            return f"“{name}” is chosen already"
        self._hit(choice, o, c)
        if args["how"] == "filter":
            self._filters |= {(here, name), (media._address(self._observe()), name)}
        c.sleep(0.4)
        return f"chose “{name}”"

    # ---------------------------------------------------------------- search

    def _search_is_meant_here(self, order: Order, o: Observation) -> bool:
        """With YouTube or a shop open, "search lemon rice" is meant for it; with a news page that was reached from Google, for the web."""
        if not browser(o):
            return False
        box, host = search_box(o), _host(media._address(o))
        if m := _ON_SITE.fullmatch(order.args["q"]):  # "search lemon rice on YouTube", and YouTube is open
            named_site = apps.site_name(m["site"])
            if named_site and _site(_host(apps.WEB_APPS[named_site])) != _site(host):
                return False
            if named_site:
                order.args.update(q=m["q"], here=True)
        if box is None or _ENGINE.search(host):
            return False
        if order.args["here"]:
            return True
        own = _OWN_THINGS.search(box.name)
        last = getattr(self, "_typed", None)
        if last is not None and last.box is not None and last.window == o.window.hwnd and time.monotonic() - last.at < 90 and same_box(last.box, box):
            return True  # a moment ago they looked for something here
        return not own and not order.args["find"] and (_site(host) in _KNOWN or bool(self._named_site) and _site(host) == self._named_site)

    def _page_search(self, args: dict[str, Any], c: Control) -> str:
        q = str(args["q"])
        self._filters = frozenset()
        o = self._observe()
        host = _host(media._address(o))
        site = apps.SITE_TITLES.get(names.plain(host.split(".")[-2] if "." in host else host), "") or host
        before = media._address(o), o.window.title, tuple(e.name for e in o.elements if e.kind == "link")
        box = search_box(o)
        if box is None:
            raise LookupError("I see no search box on this page")
        self.host.status(f"Searching for “{q[:60]}” on {site}…")
        self._put_words(box, q, c)
        self._ensure_target()
        inputs.press("enter", c)

        shown = {t for _, t in o.texts if t != q}

        def changed(n: Observation) -> bool:
            if (media._address(n), n.window.title) != before[:2] or tuple(e.name for e in n.elements if e.kind == "link") != before[2]:
                return True
            return len(shown ^ {t for _, t in n.texts if t != q}) > 0.25 * len(shown)  # a list without links; a clock or a counter alone is no result

        now, sure = self._then(changed, c, 5)
        words = re.sub(r"\W+", " ", q.lower())
        if not sure and words in re.sub(r"\W+|%20", " ", f"{before[0]} {before[1]}".lower()):
            sure = True  # it was searched already, and the same list is there again
        if not sure and (button := control(now, r"(?:search|go|find)\b", ("button", "splitbutton"))):
            self._hit(button, now, c)
            now, sure = self._then(changed, c, 6)
        self._named_site, self._searched_for = _site(host), q
        if not sure:
            raise safety.Unverified(f"I wrote “{q}” into the search box of {site}, but the page did not change.")
        return f"searched for “{q}” on {site}"

    def _put_words(self, box: Element, words: str, c: Control) -> None:
        self._put(lambda n: search_box(n), words, c, "the search box") if not box.value else self._replace_words(box, words, c)

    def _replace_words(self, box: Element, words: str, c: Control) -> None:
        o = self._observe()
        self._hit(box, o, c)
        c.sleep(0.1)
        now = self._observe()
        if now.focused is None or not now.focused.editable or is_address(now.focused, now):
            raise LookupError("the cursor did not go into the search box, so I typed nothing")
        inputs.press("ctrl+a", c)
        inputs.type_text(words, c)
        c.sleep(0.1)

    # ----------------------------------------------------------------- by name

    def _open_titled(self, name: str, c: Control) -> str:
        """The one with this name, also further down the page. If two fit equally well, the user chooses."""
        with c.wondering():
            return self._look_for(name, c)

    def _look_for(self, name: str, c: Control) -> str:
        seen: list[Element] = []
        for step in range(7):
            o = self._observe()
            found = fitting(name, rows(o, True), True)
            if found:
                e = found[0] if len(found) == 1 else self._which(found[:6], name, o)
                label, before = media.title(e), (media._address(o), o.window.title)
                self._hit(e, o, c)
                _, moved = self._then(lambda n: (media._address(n), n.window.title) != before, c, 6)
                if not moved:
                    raise safety.Unverified(f"I clicked “{label}”, but nothing opened.")
                return f"opened “{label}”"
            shown = rows(o, True)
            if step and {e.name for e in shown} <= {e.name for e in seen}:
                break
            seen += shown
            self.host.status(f"Looking further down for “{name[:60]}”…")
            try:
                self._do_scroll({"direction": "down"}, media._seen(o), c)
            except LookupError:
                break
            c.sleep(0.5)
        near = sorted(((likeness(name, media.title(e))[0], media.title(e)) for e in seen), reverse=True)[:1]
        raise LookupError(f"I looked down the page, but I see nothing called “{name}”" + (f". The nearest is “{near[0][1]}”" if near and near[0][0] >= 0.4 else ""))


_WAY = re.compile(r"\b(high|low)\w*(?: price)? to (?:high|low)", re.IGNORECASE)


class NotHere(Exception):
    """The page has nothing for this: another way goes on with it."""


def _page_title(o: Observation) -> str:
    return re.split(r"\s+[-–|]\s+(?:YouTube|Personal|Work|Profile \d|Google Chrome|Microsoft)", re.sub(r"^\(\d+\)\s*", "", o.window.title))[0][:80]
