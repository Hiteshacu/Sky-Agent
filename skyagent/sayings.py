"""The same wish in the words people really use: "skip this song", "it is too loud", "bring back the tab I just closed",
"open Notepad and Calculator". Only whole sentences count, so that nothing else is mistaken for one."""

from __future__ import annotations

import re
import urllib.parse
from datetime import date

from . import apps, dates

_MUSIC = r"(?:music|songs?|video|audio|track|tune|playlist|film|movie|playback|podcast|radio|youtube|spotify|player)"
_IT = rf"(?:(?:the|this|that|my) )?{_MUSIC}"
_SCREEN = r"(?:(?:the|my) )?(?:screen|display|monitor|laptop|brightness)"
_PAGE = r"(?:(?:the|this|my) )?(?:web ?page|page|website|site|document|file|article)"
_MOVE = r"(?:(?:scroll|go|move|pull|slide|take|bring)(?: (?:it|me|this|the (?:page|screen)))? )?"
_WHOLLY = r"(?:full|fully|completely|entirely|all the way)"
_MUCH = r"(?: (?:a )?(?:(?:little|tiny|bit|little bit|lot|slightly|much)(?: more)?|more))?"

# (what is said, the action, its details)
_TABLE: tuple[tuple[re.Pattern[str], str, dict[str, object]], ...] = tuple((re.compile(p, re.IGNORECASE), a, dict[str, object](d)) for p, a, d in (
    (rf"(?:pause|stop|halt|turn off|switch off|shut off|hold)(?: playing)? {_IT}(?: (?:playing|for (?:now|a (?:moment|minute|second|while))))?|{_IT} (?:off|stop|pause)|pause(?: (?:it|that|this))?|stop playing(?: {_IT}| it)?", "media", {"do": "pause"}),
    (rf"(?:continue|resume|unpause|restart|go on with|carry on with|play|start|turn on)(?: playing)? (?:the|this|that|my) {_MUSIC}(?: (?:again|playing))?|(?:continue|resume|unpause)(?: playing)? {_IT}|(?:continue|resume) playing|unpause(?: it)?|play(?: music(?: again)?)?|start playing(?: again)?|put (?:the|my) {_MUSIC} back on", "media", {"do": "play"}),
    (rf"(?:play |go to |put on |switch to |jump to )?(?:the )?next {_MUSIC}(?: please)?|(?:skip|change) {_IT}|(?:play|skip to) the next(?: one)?(?: {_MUSIC})?|i (?:do not|don'?t) like (?:this|that) (?:song|track|tune|one)", "media", {"do": "next"}),
    (rf"(?:play |go (?:back )?to |put on |switch to )?(?:the )?(?:previous|last) (?:song|track|tune)(?: again)?|go back (?:one|a) (?:song|track)|play the (?:song|track) before", "media", {"do": "previous"}),
    (r"(?:what|which)(?: song| music| track| video)? (?:is|'s) (?:this|that|it|(?:now |currently )?playing)(?: (?:song|track|now|called))?|what(?:'s| is) (?:this|that|the name of (?:this|the|that)) (?:song|track|tune|music)(?: called)?|what am i (?:listening|hearing) to|who sings (?:this|that|it)(?: song)?", "media", {"do": "name"}),
    (r"(?:mute|silence)(?: (?:it|this|that|everything|(?:the |my )?(?:sound|volume|audio|music|laptop|computer|pc|speakers?|system|tab|video|song)))?|(?:turn|switch) (?:the |my )?(?:sound|audio) off|(?:turn|switch) off (?:the |my )?(?:sound|audio)", "mute", {"on": True}),
    (r"un ?mute(?: (?:it|this|that|everything|(?:the |my )?(?:sound|volume|audio|music|laptop|computer|pc|speakers?|system|tab|video|song)))?|(?:turn|switch) (?:the |my )?(?:sound|audio) (?:back )?on|(?:turn|switch) (?:back )?on (?:the |my )?(?:sound|audio)", "mute", {"on": False}),
    (rf"(?:(?:it|this|that|{_IT}|(?:the )?(?:sound|volume)) (?:is|'s) )(?:way |much |a (?:bit|little) |far )?too (?:loud|noisy)|too loud|not so loud", "press", {"keys": "volumedown", "times": 8}),
    (rf"(?:(?:it|this|that|{_IT}|(?:the )?(?:sound|volume)) (?:is|'s) )(?:way |much |a (?:bit|little) |far )?(?:too (?:quiet|low|soft|silent)|not loud enough)|too (?:quiet|low)|i (?:can ?not|can'?t|can hardly|can barely) hear (?:it|anything|the (?:music|video|sound|song))", "press", {"keys": "volumeup", "times": 8}),
    (rf"(?:(?:make|turn|set) )?{_SCREEN}{_MUCH} (?:brighter|lighter)|(?:make it|turn it){_MUCH} brighter|(?:increase|raise|turn up)(?: up)? (?:the )?(?:screen )?brightness{_MUCH}|(?:turn |put )?(?:the )?brightness up{_MUCH}|{_SCREEN} (?:is|'s) (?:way |much )?too dark|(?:it|this) is too dark", "brightness", {"change": 25}),
    (rf"(?:(?:make|turn|set) )?{_SCREEN}{_MUCH} (?:darker|dimmer)|(?:make it|turn it){_MUCH} (?:darker|dimmer)|dim {_SCREEN}{_MUCH}|(?:decrease|lower|reduce|turn down) (?:the )?(?:screen )?brightness{_MUCH}|(?:turn |put )?(?:the )?brightness down{_MUCH}|{_SCREEN} (?:is|'s) (?:way |much )?too bright|(?:it|this) is too bright", "brightness", {"change": -25}),
    (r"(?:(?:bring|get|open|give me) (?:me )?(?:back )?|re-?open |restore |undo closing )(?:the |that |my )?(?:last |recently |just |closed )*tab(?: (?:that |which )?(?:i|you|we)(?: have)? (?:just |accidentally )?closed)?(?: (?:back|again|by mistake|by accident))*|(?:bring|get) (?:the |that |my )?tab back|i (?:just |accidentally |have )*closed (?:the|that|a|my) (?:wrong )?tab(?: by (?:mistake|accident))?(?:,? (?:and |so |please |can you )*(?:(?:bring|get|open|have) (?:it|that)(?: back| again)?|(?:restore|re-?open) (?:it|that)))?", "press!", {"keys": "ctrl+shift+t"}),
    (rf"{_MOVE}{_WHOLLY} up(?:wards?)?|{_MOVE}up(?:wards?)? {_WHOLLY}", "scroll", {"direction": "up", "to_end": True}),
    (rf"{_MOVE}{_WHOLLY} down(?:wards?)?|{_MOVE}down(?:wards?)? {_WHOLLY}", "scroll", {"direction": "down", "to_end": True}),
    (r"(?:pull|push|drag|move|slide|bring) (?:it|this|the (?:page|screen)) up(?:wards?)?", "scroll", {"direction": "up"}),
    (r"(?:pull|push|drag|move|slide|bring) (?:it|this|the (?:page|screen)) down(?:wards?)?", "scroll", {"direction": "down"}),
    (r"(?:go |scroll |take me |jump )?(?:all the way )?(?:back )?(?:(?:to )?(?:the )?(?:very )?top)(?: of (?:the |this )?(?:page|document|site))?", "scroll", {"direction": "up", "to_end": True}),
    (rf"(?:make |put |turn |open |show |watch )?{_IT}(?: in| to| into| on)?(?: the)? (?:full ?screen|bigger|full size|whole screen)(?: mode)?|(?:play|watch|show|open|put) (?:it|this|that) (?:in|on|to|into) (?:the )?(?:full ?screen|whole screen)(?: mode)?|full ?screen(?: the)? video", "full_video", {}),
    (rf"zoom in(?: (?:on|to|into))?(?: {_PAGE}| (?:the |this )?(?:screen|window|text|here))", "press", {"keys": "ctrl+plus"}),
    (rf"zoom out(?: (?:of|on|from))?(?: {_PAGE}| (?:the |this )?(?:screen|window|text|here))", "press", {"keys": "ctrl+minus"}),
    (r"make (?:this |the |that |my )?(?:window|app|program)(?: (?:in|to))? (?:full ?(?:size|screen)|as (?:big|large) as possible|big|large|bigger|larger|fill the screen)|full ?size(?: (?:the|this) window)?", "window", {"do": "maximize", "name": ""}),
    (r"(?:show|take|bring|give)(?: me)?(?: to)? (?:the |my )?desktop|(?:hide|clear|get rid of) (?:all|every|everything|all (?:of )?(?:the |my |these )?windows|all (?:the )?apps)|show (?:me )?my desktop", "press", {"keys": "win+d"}),
    (rf"print (?:(?:out )?(?:{_PAGE}|this|that|it)|(?:the )?(?:whole )?(?:thing|email|mail|letter|document))(?: out)?|print out", "press", {"keys": "ctrl+p"}),
    (r"save (?:(?:this|the|my|that) )?(?:file|document|work|changes|notes?|text|letter|spreadsheet|presentation|sheet)(?: (?:now|again))?|save (?:the|my) (?:latest )?changes|save (?:what|everything) (?:i|you) (?:have )?(?:wrote|written|did|done|typed)", "press", {"keys": "ctrl+s"}),
    (r"(?:open|show|start|bring up|launch)(?: me)? (?:the |my )?(?:windows )?task ?manager", "press", {"keys": "ctrl+shift+esc"}),
    (r"(?:(?:take|make|grab|get|capture|save)(?: me)? )?(?:a |the |another )?(?:quick |full )?(?:screen ?shot|screen ?capture|picture of (?:the|my) (?:whole |full |entire )?screen)(?: of (?:(?:the|my|this) )?(?:(?:whole|full|entire) )?(?:screen|page|window|desktop|this))?|capture (?:the|my|this) (?:(?:whole|full|entire) )?screen", "screenshot", {}),
    (r"(?:take|make|grab|get|capture)(?: me)? (?:a |the )?screen ?shot of (?:a |an |one |some |just )+(?:part|area|piece|section|region)(?: of (?:the|my) (?:screen|page|window))?|(?:cut out|snip) (?:a )?part of (?:the|my) screen|(?:open|start) (?:the )?snipping tool", "press", {"keys": "win+shift+s"}),
    (rf"(?:(?:make|turn|set|zoom) )?(?:the |this )?(?:text|letters?|font|words|writing|everything|page|website)(?: (?:on|in|of) (?:the|this) (?:web ?page|page|screen|website|site))?{_MUCH} (?:bigger|larger)|(?:the |this )?(?:text|letters|font|writing|page)(?: (?:on|in) (?:the|this) (?:page|screen|website|site))? (?:is|are) (?:way |much )?too small(?: to read)?|i (?:can ?not|can'?t|can hardly|can barely) read (?:this|it|that|the text)", "press", {"keys": "ctrl+plus", "times": 3}),
    (rf"(?:(?:make|turn|set|zoom) )?(?:the |this )?(?:text|letters?|font|words|writing|everything|page|website) (?:on|in|of) (?:the|this) (?:web ?page|page|screen|website|site){_MUCH} smaller|(?:the |this )?(?:text|letters|font|writing|page)(?: (?:on|in) (?:the|this) (?:page|screen|website|site))? (?:is|are) (?:way |much )?too (?:big|large)", "press", {"keys": "ctrl+minus", "times": 3}),
    (rf"(?:(?:set|put|turn|make|keep) )?(?:the |my )?(?:volume|sound)(?: up)? (?:to |at |on )?(?:the |its )?(?:full|max(?:imum)?|highest|loudest|all the way up)(?: volume| level)?|(?:full|max(?:imum)?) (?:volume|sound)|(?:turn|make) it (?:all the way up|as loud as possible)", "volume", {"percent": 100}),
    (r"(?:(?:set|put|turn|make|keep) )?(?:the |my )?(?:volume|sound) (?:to |at |on )?(?:the )?(?:half(?: ?way)?|medium|middle|normal)(?: volume| level)?|half (?:the )?volume", "volume", {"percent": 50}),
    (r"(?:(?:set|put|turn|make|keep) )?(?:the |my )?(?:volume|sound) (?:to |at |on )?(?:the |its )?(?:min(?:imum)?|lowest|very low)(?: volume| level)?", "volume", {"percent": 10}),
    (rf"turn it up{_MUCH}|turn up{_MUCH}|(?:increase|raise|turn up) (?:the |my )?(?:volume|sound) (?:slightly|(?:just )?a (?:little|tiny) bit)", "press", {"keys": "volumeup", "times": 5}),
    (rf"turn it down{_MUCH}|turn down{_MUCH}|(?:decrease|reduce|lower|turn down) (?:the |my )?(?:volume|sound) (?:slightly|(?:just )?a (?:little|tiny) bit)", "press", {"keys": "volumedown", "times": 5}),
    (r"(?:open|show)(?: me)? (?:the |my )?(?:clip ?board history|copied things)", "press", {"keys": "win+v"}),
    (r"(?:how much|what|is there(?: any| enough)?) (?:free )?(?:disk |storage |hard (?:disk|drive) )?(?:space|storage|room)(?: is| do i have| have i)?(?: still)?(?: (?:left|free|available|there))*(?: (?:on|in) (?:my |the |this )?(?:disk|drive|computer|laptop|pc|hard (?:disk|drive)|c drive|storage))?|is my (?:disk|drive|storage) full|check (?:my |the )?(?:disk|storage)(?: space)?", "tell", {"what": "space"}),
    (r"(?:what|which) (?:all )?(?:are you|you are) (?:doing|working on)(?: (?:now|right now|at the moment))?|what(?:'s| is) (?:running|going on)(?: (?:now|right now))?|(?:which|what) tasks? (?:is|are) (?:running|open|you doing)", "tell", {"what": "running"}),
))  # fmt: skip
_BRIGHT_TO = re.compile(r"(?:(?:set|put|turn|change|make) )?(?:the )?(?:screen )?brightness (?:to |at )?(?P<n>\d{1,3})(?: ?(?:%|percent))?", re.IGNORECASE)
_FIND_WORD = re.compile(
    rf"(?:find|search(?: for)?|look for|locate|highlight|where does it say) (?:the )?(?:(?:words?|text|name|term|phrase) )?[\"“]?(?P<q>.{{2,60}}?)[\"”]?(?: is)? (?:on|in|inside|within) (?:the |this )?(?:(?:web ?)?page|document|file|article|text|pdf)|(?:on|in) this (?:page|document|article),? (?:find|search for|look for) (?:the )?(?:word )?[\"“]?(?P<q2>.{{2,60}}?)[\"”]?|(?:search|look through|check) (?:the|this) (?:(?:web ?)?page|document|article|text|pdf) for (?:the )?(?:(?:words?|text|name|term|phrase) )?[\"“]?(?P<q3>.{{2,60}}?)[\"”]?", re.IGNORECASE)
_WAY = re.compile(r"(?:show|give|tell|find|get)(?: me)? (?:the )?(?:way|route|directions?|road|map)(?: (?:from (?P<a>.{2,60}?))? ?(?:to|for|of) (?P<b>.{2,80}))|(?:how (?:do|can) i (?:get|go|reach|drive)|navigate|directions)(?: (?:from (?P<a2>.{2,60}?)))? to (?P<b2>.{2,80})|where is (?P<c>.{3,60}?) on (?:the )?(?:google )?maps?", re.IGNORECASE)
_VIDEO = re.compile(r"(?:find|search(?: for)?|look for|show(?: me)?|get)(?: me)? (?:a |an |some |the )?(?:good |nice |best )?(?:you ?tube )(?:videos?|tutorials?|clips?)(?: (?:about|on|of|for|that (?:shows|explains)|showing|explaining))? (?P<q>.{3,100})|(?:find|search(?: for)?|look for|show(?: me)?|get)(?: me)? (?:a |an |some |the )?(?P<q2>.{3,80}?) (?:videos?|tutorials?|clips?)?,? ?(?:on|in) you ?tube", re.IGNORECASE)
_THERE = re.compile(r"(?:find|look for|look up|search(?: for)?|show(?: me)?|check|get)(?: me)? (?:the |some |a |an )?(?P<q>.{2,90}?) (?:on|in|from|at) (?:the )?(?P<site>amazon|flipkart|wikipedia|github|google maps|maps)(?: (?:website|site|app))?", re.IGNORECASE)
_NEAR = re.compile(r"(?:find|show|search(?: for)?|look for|get|where is|is there|are there)(?: me)? (?:the |a |an |some |any )?(?:nearest |closest |next )?(?P<q>[\w' -]{3,50}?) (?:near (?:me|here|by)|nearby|close to me|around (?:here|me))", re.IGNORECASE)
_GOOGLE_IT = re.compile(r"(?P<q>.{6,120}?)[,.?]? (?:(?:and|please|just|can you|could you) )*(?:(?:search(?: for)?|look) (?:it|that|this)(?: up)? (?:online|on(?: the)? (?:web|internet|net|google))|google (?:it|that|this)|look (?:it|that|this) up)", re.IGNORECASE)
_NEED = re.compile(r"(?:i (?:need|want)(?: to (?:use|open|start))?|give me|get me|let me use) (?:the |my )?(?P<n>[\w .+-]{2,30})", re.IGNORECASE)
_DECIDES = re.compile(r"\b(?:and|then|cheapest|lowest|best|compare|under|below|less than|more than|above|between|order|buy|add|cart|basket|tell|which|rated|price|prices|cost|reviews?|my|orders?|account|seller)\b", re.IGNORECASE)
_UNTIL = re.compile(r"(?:how many|how much|number of) (?P<u>days?|weeks?|months?|sleeps)(?: are)?(?: there)?(?: (?:left|remaining|to go|still))* (?:un)?(?:til|till|to|before|for) (?P<w>.{3,40}?)(?: (?:from (?:now|today)|now))?", re.IGNORECASE)
_FEASTS = {"new year": (1, 1), "new years": (1, 1), "new years day": (1, 1), "new years eve": (12, 31), "christmas": (12, 25), "christmas eve": (12, 24), "christmas day": (12, 25), "valentines day": (2, 14), "republic day": (1, 26), "independence day": (8, 15), "halloween": (10, 31), "gandhi jayanti": (10, 2), "womens day": (3, 8), "teachers day": (9, 5), "childrens day": (11, 14)}


def meant(text: str) -> tuple[str, dict[str, object]] | None:
    """(the action, its details), or None if no whole sentence here says that."""
    t = " ".join(text.replace("’", "'").split()).strip(" .,!?")
    if not t or len(t) > 160:
        return None
    for pattern, action, details in _TABLE:
        if pattern.fullmatch(t):
            return action, dict(details)
    if m := _BRIGHT_TO.fullmatch(t):
        return "brightness", {"to": min(int(m["n"]), 100)}
    if days := _days_until(t, date.today()):
        return "tell", {"what": "said", "words": days}
    if m := _WAY.fullmatch(t):
        there, start = m["b"] or m["b2"], m["a"] or m["a2"]
        if m["c"]:
            return "open_url", {"url": _maps(m["c"]), "browser": None}
        if there and not re.search(r"\b(?:this|that|it|the (?:settings|button|menu|page|end|top|next))\b|\b(?:and|then)\b", there, re.IGNORECASE) and (re.match(r"show|give|find|get|navigate|directions", t, re.IGNORECASE) or re.search(r"\b(?:reach|drive)\b", t, re.IGNORECASE)):
            return "open_url", {"url": f"https://www.google.com/maps/dir/{urllib.parse.quote_plus(start or '')}/{urllib.parse.quote_plus(there)}", "browser": None}
    if (m := _VIDEO.fullmatch(t)) and not re.search(r"\b(?:and|then|channel|play|playlist|comments?)\b", m["q"] or m["q2"], re.IGNORECASE):
        return "open_url", {"url": "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus((m["q"] or m["q2"]).strip()), "browser": None}
    if (m := _THERE.fullmatch(t)) and not _DECIDES.search(m["q"]):
        site = m["site"].lower()
        from .instant import _SITE_SEARCH

        return "open_url", {"url": _SITE_SEARCH[site] + urllib.parse.quote_plus(m["q"]), "browser": None}
    if (m := _FIND_WORD.fullmatch(t)) and not re.search(r"\b(?:cheapest|best|button|link|price of|and|then|first|last|any|all|every|errors?|mistakes?|answers?)\b", m["q"] or m["q2"] or m["q3"], re.IGNORECASE):
        return "find_on_page", {"text": (m["q"] or m["q2"] or m["q3"]).strip(" \"“”")}
    if (m := _NEAR.fullmatch(t)) and not _DECIDES.search(m["q"]):
        return "open_url", {"url": _maps(m["q"] + " near me"), "browser": None}
    if (m := _GOOGLE_IT.fullmatch(t)) and not re.search(r"\b(?:this|that|it|then)\b", m["q"], re.IGNORECASE):
        return "web_search", {"query": m["q"].strip(" ,.?"), "browser": None}
    return None


def certain(text: str) -> bool:
    """Every word of this sentence is known here, so nothing in it can be a misheard name."""
    t = instant_clean(text)
    return any(pattern.fullmatch(t) for pattern, _, _ in _TABLE) or bool(_BRIGHT_TO.fullmatch(t)) or bool(spread(t))


def instant_clean(text: str) -> str:
    from .instant import _clean

    return _clean(" ".join(text.replace("’", "'").split())).strip(" .,!?")


def _maps(place: str) -> str:
    return "https://www.google.com/maps/search/" + urllib.parse.quote_plus(place)


def _days_until(t: str, today: date) -> str:
    """A small AI counts badly; a calendar does not."""
    m = _UNTIL.fullmatch(t)
    if not m:
        return ""
    name = re.sub(r"^(?:the |my |this |next )", "", re.sub(r"[^\w ]", "", m["w"].lower()))
    if name in _FEASTS:
        month, day = _FEASTS[name]
        then = date(today.year, month, day)
        then = then if then >= today else date(today.year + 1, month, day)
    else:
        try:
            then = dates.parse_day(m["w"], today)
        except ValueError:
            return ""
    left = (then - today).days
    if left < 0:
        return ""
    unit = m["u"].lower().rstrip("s")
    counted = f"{left} day{'s' if left != 1 else ''}"
    if unit == "week":
        counted = f"{left // 7} week{'s' if left // 7 != 1 else ''}" + (f" and {left % 7} days" if left % 7 else "")
    elif unit == "month":
        counted += f", about {left / 30.4:.1f} months"
    return f"{counted} until {then:%A, %d %B %Y}".replace(" 0", " ")


# -------------------------------------------------------- one verb for several names

_LISTED = re.compile(r"(?P<verb>(?:please )?(?:open|launch|start|close|quit|minimi[sz]e|go to))(?P<up> up)? (?P<rest>.+)", re.IGNORECASE)
_BETWEEN = re.compile(r"\s*,?\s+(?:and after that|and then|and also|after that|then|also|and|plus)\s+(?:also )?|\s*,\s*(?:and |then |after that |also )*", re.IGNORECASE)
_BESIDE = re.compile(r"(?:open|show|put|place|arrange|have)(?: me)? (?:the |my )?(?P<a>[\w .+-]{2,30}?) (?:and|with|beside|next to) (?:the |my )?(?P<b>[\w .+-]{2,30}?) (?:side by side|next to each other|beside each other|in split ?screen|on a split ?screen)|(?:split(?: the)? screen|side by side)(?: with| for| between)? (?:the |my )?(?P<a2>[\w .+-]{2,30}?) and (?:the |my )?(?P<b2>[\w .+-]{2,30})", re.IGNORECASE)


def beside(text: str) -> tuple[str, str] | None:
    """"Open YouTube and Gmail side by side"."""
    m = _BESIDE.fullmatch(" ".join(text.split()).strip(" .,!?"))
    return (m["a"] or m["a2"], m["b"] or m["b2"]) if m else None


# what comes with Windows or stands on most PCs, by the names people say
_PROGRAMS = frozenset(("notepad", "calculator", "word", "excel", "powerpoint", "outlook", "onenote", "teams", "spotify", "vlc", "zoom", "discord", "telegram", "camera", "photos", "calendar", "clock", "maps", "store", "visual studio code", "terminal", "wordpad", "slack", "steam", "recycle bin", "weather", "sticky notes", "whatsapp", "file explorer", "word document", "skype", "figma", "photoshop", "browser"))


def known(name: str) -> bool:
    low = apps._normalize(re.sub(r"^(?:the|my|a|an) ", "", name.strip(), flags=re.IGNORECASE))
    low = apps.ALIASES.get(low, low)
    return low in apps.WEB_APPS or low in apps.BUILTINS or low in _PROGRAMS or apps.browser_key(low) is not None or low.removesuffix(" folder") in apps.FOLDERS


_TAB_IN = re.compile(r"(?:open|make|create|start) (?:a |an |the |one )?(?:new |more |another |other )*tab (?:in|on|of|at|inside|with) (?:the |my )?(?P<b>[\w ]{2,20}?)(?: browser)?", re.IGNORECASE)


def spread(text: str) -> str:
    """"Open Notepad and Calculator" → "open Notepad and open Calculator". Only if a name in it is a known program or site,
    and none of the parts is an instruction or a longer phrase: "open Salt and Pepper" stays one name."""
    whole = " ".join(text.split()).strip(" .,!?")
    if need := _NEED.fullmatch(whole):  # "I need Excel"
        return f"open {need['n']}" if known(need["n"]) else ""
    m = _LISTED.fullmatch(whole)
    if m is None:
        return ""
    if named := re.fullmatch(r"(?:open|go to|visit) (?:the |a )?(?:website|web ?site|site|web ?page|page) (?:of |called |named )?(?P<n>[\w.-]+\.[a-z]{2,8}|[\w .&+-]{2,30})", m[0], re.IGNORECASE):
        return f"open {named['n']}" if re.search(r"\w\.[a-z]{2,8}$", named["n"], re.IGNORECASE) or known(named["n"]) else ""  # "open the website example.com"
    if site := re.fullmatch(r"(?:open|go to|start|launch) (?:the |my )?(?P<n>[\w .+-]{2,30}?) (?:website|web ?site|site|web ?page|page|app|application|program|homepage)", m[0], re.IGNORECASE):
        return f"open {site['n']}" if known(site["n"]) else ""  # "open the Wikipedia website"
    if (tab := _TAB_IN.fullmatch(m[0])) and (apps.browser_key(tab["b"]) or tab["b"].lower() == "browser"):  # "open a new tab in Chrome"
        return f"open {tab['b']} and new tab"
    names = [n for n in _BETWEEN.split(m["rest"]) if n]
    if not 2 <= len(names) <= 6 or any(len(n.split()) > 3 for n in names):
        return ""
    if any(re.match(r"(?:open|close|play|type|write|search|go|click|press|send|make|find|show|start|set|turn|put|tell|scroll|read|copy|paste|save|mute|pause|it|that|this|do|maximi[sz]e|minimi[sz]e|download|log|sign|book|check|message|compose|create|watch|listen|call|look|enter|select|choose|what|who|why|when|where|which|how|is|are|can|does|did|will|tell|say|ask|remember)\b", n, re.IGNORECASE) for n in names[1:]):
        return ""
    if sum(map(known, names)) < max(1, len(names) - 1) or not any(map(known, names[1:])) and not known(names[0]):
        return ""
    return " and ".join(f"{m['verb']} {n}" for n in names)


# ------------------------------------------------- first why, and then the wish

_WHY = re.compile(r"(?:(?:the|my|this|it|there|these) [^,.;]{0,50}?\b(?:is|are|was|has|does|do|did|looks|seems|keeps|got|isn'?t|won'?t|can'?t|doesn'?t)\b[^,.;]{0,40}|i(?:'m| am| want| need| have| feel| can ?not| can'?t| don'?t)\b[^,.;]{2,60})[,.;]\s*(?:and |so |then |can you |could you |would you |please |just )*(?P<wish>(?:open|show|close|make|turn|play|pause|stop|set|increase|decrease|lower|raise|search|find|take|start|put|mute|remind|scroll|zoom|go to|switch|restart|minimi[sz]e|maximi[sz]e|read|summari[sz]e)\b.{3,})", re.IGNORECASE)


def wish_behind(text: str) -> str:
    """"The computer is slow, show me the task manager": the reason is no instruction. "" if there is none, or if the wish needs it."""
    m = _WHY.fullmatch(" ".join(text.split()).strip(" .!?"))
    if m and re.fullmatch(r"(?:open|show|go to)(?: me)? (?:the|that|this|its)(?: right| correct)? settings?(?: page| for (?:it|that|this))?", m["wish"], re.IGNORECASE):
        page = next((p for p in sorted(apps.SETTINGS_PAGES, key=len, reverse=True) if re.search(rf"\b{p}\b", apps._normalize(text))), "")
        return f"open {page} settings" if page else ""
    if m is None or re.search(r"\b(?:that|this|those|these|it|them|one)\b", m["wish"], re.IGNORECASE) and meant(m["wish"]) is None:
        return ""
    return m["wish"]


def free_space(where: str = "C:\\") -> str:
    import shutil

    try:
        disk = shutil.disk_usage(where)
    except OSError:
        return "I cannot see how full the disk is"
    full = 100 * disk.used / max(disk.total, 1)
    return f"{disk.free / 1e9:.0f} GB of {disk.total / 1e9:.0f} GB are free ({full:.0f}% full)"


_DOES = r"(?:copy|cut|open|close|click(?: on)?|press|tap(?: on)?|select|choose|delete|remove|play|read|send|save|share|download|minimi[sz]e|maximi[sz]e|bookmark|pin|like)"
_WELL = re.compile(r"\W*(?:(?:very good|good job|good work|nice work|nice one|well done|okay|ok|good|great|nice|perfect|cool|fine|super|awesome|excellent|wonderful|amazing|brilliant|lovely|right|alright|all right|thanks|thank you|exactly|yes|yeah|yep|so|(?:yes )?(?:that|this|it)(?:'s| is) (?:right|fine|good|great|perfect|it|okay|ok|nice|correct|enough))\b[\s,.!]*)+(?:and )?(?=(?P<now>now|then|please|just)?\b)", re.IGNORECASE)
_TWICE = re.compile(r"\b(?P<w>[a-z']+(?: [a-z']+)?)(?:,? (?P=w)\b)+", re.IGNORECASE)
_FIRST_THE_THING = re.compile(rf"(?P<what>(?!{_DOES}\b)(?:go to )?(?:the|a|an|my|this|that|these|those|all|both|everything|every|whatever|what|your|first|second|third|last)\b(?:(?! (?:is|are|was|were|says?|means?)\b).){{2,90}}?)(?:[,.]|,? and)? (?:please |now |just |then |can you |could you )*(?P<does>{_DOES}) (?:that|it|this|them|those|these)(?: (?:one|ones|text|part|thing))?(?P<rest>(?:[\s,.].*)?)", re.IGNORECASE | re.DOTALL)
_ANEW = re.compile(r"(?P<it>(?:please |now |just |okay,? |can you |could you )*(?:go back|(?:open|press|hit|refresh|reload|scroll(?! down again| up again)|minimi[sz]e|maximi[sz]e|go to|go back to|start|launch|show(?: me)?|switch to|bring up) (?!(?:it|that|this|them)\b).+?)),? (?:again|once again|once more|one more time)", re.IGNORECASE)
_ANY_ONE = re.compile(r"\b(?P<does>close|minimi[sz]e|maximi[sz]e) (?:any |just |only )?one of (?:the|these|those|my|your) (?:two |three |both )?(?P<n>[\w ]{2,30}?)(?P<end>(?:,? (?:and|then)\b|[,.]).*|)$", re.IGNORECASE)
_AND_CLICK_IT = re.compile(r"(?P<go>(?:please |now |just |okay,? )*)go to (?P<it>(?:the |my )?[^,.]{2,60}?)[,.]? (?:and |then )?(?:please |just )*(?:click|press|tap)(?: on)? (?:that|it|this|there)(?: one)?", re.IGNORECASE)
_SAME = re.compile(r"\bpaste (?:(?:the|that|this) (?:same |copied )?(?:text|thing|words?|one|part|message|stuff)|(?:the |that )?same(?: thing)?|what (?:you|i|we)(?:'ve| have)? (?:just )?copied|it)\b(?: (?:there|here|in there|in here|in it|again))?", re.IGNORECASE)


_FOR_OTHERS = re.compile(r"\b(?:type|write|dictate|say|message|send|reply|search)\b", re.IGNORECASE)


def _one_thing(m: re.Match[str]) -> str:
    name = m["n"].strip()
    return f"{m['does']} this {name[:-1] if name.endswith('s') and not name.endswith('ss') else name}{m['end']}"


SELECTED = re.compile(r"\b(?:this|the|that|all the)(?: (?:text|part|bit|word|words|sentence|lines?|thing|stuff))?(?: here| there)? (?:that |which )?(?:i(?:'ve| have)? |is )(?:just |now )?(?:selected|highlighted|marked)(?: here| now)?|\bwhat (?:i(?:'ve| have)? |is )(?:just |now )?(?:selected|highlighted|marked)(?: here| now)?", re.IGNORECASE)
_THINGS = r"(?:tabs?|windows?|pages?|pop-?ups?|dialogs?|menus?|files?|videos?|e-?mails?|messages?|chats?|documents?|programs?|apps?|browsers?|pictures?|photos?|links?|results?)"
_SPEAKS_OF = re.compile(rf"(?!{_DOES}\b|(?:go|type|write|say|send|search|find|make|put|show|scroll)\b)[^,.;]{{0,60}}\b(?P<thing>(?:this|that|the|my) (?:[a-z]+ )?{_THINGS})(?=[,.;]| (?:is|was|are|isn't|has|looks|seems|keeps|takes|anymore|any ?more|any longer|now|here|too|at all|right now)\b)[^,.;]{{0,40}}[,.;] (?:so |then |please |just |now |you can |can you |could you )*(?P<does>{_DOES}) (?:it|that|this|them)\b(?P<rest> (?:and|then) .+)?(?: (?:please|now|for me))*", re.IGNORECASE)
_ONE_OF_THOSE = re.compile(rf"\b(?P<kind>{_THINGS})\b(?P<between>.{{0,40}}?\b(?:the|and) (?:next|other|previous|last|first|second|third|fourth|fifth)) one\b", re.IGNORECASE)
_SHORTER = (
    (re.compile(r"^(?:(?:now|then|and|please|just) )*go (?:and |ahead and |just )?(?=(?:click|tap|press) (?:on |over |the |my )?\w)", re.IGNORECASE), ""),
    (re.compile(r"\b(click|tap) (?:over|upon|on top of|onto) (?=\w)", re.IGNORECASE), r"\1 on "),
    (re.compile(r"\bclose (?:in|aid|at|eat|id)$", re.IGNORECASE), "close it"),  # how "close it" is often heard
    (re.compile(r"\bopen (?:a|an|one)(?: new)? (excel|word|powerpoint|notepad) (?:sheet|file|document|workbook|presentation|page|window)(?: for me)?\b", re.IGNORECASE), r"open \1"),
    (re.compile(r"^(?:i need|i want|i'd like|give me|show me) (?:to see )?(?=(?:the |my )?[a-z]+ settings$)", re.IGNORECASE), "open "),
    (re.compile(r"\bbring (?:back )?(?:that|the|my|this) window(?: back)?(?: again)?\b", re.IGNORECASE), "restore the window"),
    (re.compile(r"\b(scroll (?:a (?:little |bit )?(?:bit )?|a little )?)(?:further|farther|more) (up|down)\b", re.IGNORECASE), r"\1\2"),
    (re.compile(r"\bclose (?:this|the) tab,? (?:and|then|and then) (?:also )?(?:close )?the next (?:tab|one)(?: too| as well| also)?\b", re.IGNORECASE), "close this tab and close this tab"),  # the next one stands there then
    (re.compile(r"\b(?:give|get|bring|show) me (?=(?:a|another|one more) (?:new )?(?:tab|window)\b)", re.IGNORECASE), "open "),
    (re.compile(r"\bi (?:want|need|would like|'d like) (?=(?:a new|another|one more) (?:tab|window)\b)", re.IGNORECASE), "open "),
    (re.compile(r"\b(?:take me back|bring me back|go back|open|go|take me) (?:to )?(?:the |that )?(?:page|site|screen) (?:before(?: this(?: one)?)?|from before|i was on(?: before| just now)?|we were on(?: before)?|i had before)", re.IGNORECASE), "go to the previous page"),
    (re.compile(r"\bmake (?:it|this|the window|this window) (?:full size|as big as (?:possible|it goes)|fill the (?:whole )?screen)", re.IGNORECASE), "maximize the window"),
    (re.compile(r"\bmake (?:this window|the window) (?:small|smaller|normal|normal size)(?: again)?\b|\bmake it (?:normal size|normal)(?: again)?\b", re.IGNORECASE), "restore the window"),
    (re.compile(r"^i (?:want|need|would like|have) to use (?=(?:the |my )\w)", re.IGNORECASE), "open "),
    (re.compile(r"^(?:let me|i want to|can i) (?:grab|snip|cut out|capture) (?:a |some )?part of (?:the|my) screen$", re.IGNORECASE), "open the snipping tool"),
    (re.compile(r"^(?:show me|let me see|open) what(?:'s| is| do i have| i have) in (?:my |the )?(documents|downloads|pictures|music|videos)(?: folder)?$", re.IGNORECASE), r"open my \1 folder"),
    (re.compile(r"^search (?:on )?(youtube|amazon|flipkart|wikipedia|github|google maps|reddit) for (.+)$", re.IGNORECASE), r"search for \2 on \1"),
    (re.compile(r"^((?:go to|open) [\w ]{3,14}),? and (?:look for|(?:find|get) me) (?=\w)", re.IGNORECASE), r"\1 and search for "),
    (re.compile(r"^go (?:one|a) tab back$", re.IGNORECASE), "previous tab"),
    (re.compile(r"^go (?:one|a) tab (?:forward|further)$", re.IGNORECASE), "next tab"),
    (re.compile(r"^(make|set|put) (?:the selected|the marked) text (?=(?:in )?(?:bold|italics?|underlined?)$)", re.IGNORECASE), r"\1 this "),
    (re.compile(r"\b(scroll|go|move) back (up|down)\b", re.IGNORECASE), r"\1 \2"),
    (re.compile(r"^((?:please )?(?:open|go to|visit) (?:the )?[\w-]+) dot (com|org|net|in|io|edu|gov|co)$", re.IGNORECASE), r"\1.\2"),
    (re.compile(r"^(refresh|reload) (?:it|this|that)(?: again)?$", re.IGNORECASE), r"\1 the page"),
    (re.compile(r"^redo (?:it|that|this)$", re.IGNORECASE), "redo"),
    (re.compile(r"\b(?:mark|highlight) (everything|all of it|the whole (?:text|page|document))(?=$|,| and | then )", re.IGNORECASE), "select everything"),
    (re.compile(r"\b(?:put|make|set) (?:this|it|that) (?:in |into )?italics\b", re.IGNORECASE), "make this italic"),
    (re.compile(r"^change (.+?) (?:in)?to (.+?) in (?:this|the|my) (?:text|document|note|letter|mail)$", re.IGNORECASE), r"replace \1 with \2"),
    (re.compile(r"^no (?:more )?(?:sound|noise|audio)(?: please)?$", re.IGNORECASE), "mute the sound"),
    (re.compile(r"^(?:go |switch |take me |bring me )?back to the (?:window|program|app) (?:i (?:had|was in|used|was using)|from)(?: just)?(?: before)?$", re.IGNORECASE), "switch to the previous window"),
    (re.compile(r"^(?:i want to see|let me see|show me) (?:the rest|more|what comes next)(?: (?:of|on) (?:the|this) (?:page|site|document|list|article))$", re.IGNORECASE), "scroll down"),
    (re.compile(r"^go on (?=(?:youtube|google|amazon|flipkart|wikipedia|spotify)\b)", re.IGNORECASE), "go to "),
    (re.compile(r"^(?:close|get rid of|dismiss) (?:the|this|that) (?:pop ?-?up|dialog(?: box)?|message box)$", re.IGNORECASE), "close the pop-up"),  # its own button on a page (onsite.py), else Escape (instant.py)
    (re.compile(r"^(?:i want to |let me |can you |help me )?(?:find|search(?: for)?|look for) (?:something|a word|some words) (?:on|in) (?:this|the) (?:page|document|site|file)$", re.IGNORECASE), "press control f"),
    (re.compile(r"^(?:please )?(?:just )?a (?:little )?(?:bit|little|tad|touch) (louder|quieter|softer|lower|bigger|smaller)\b", re.IGNORECASE), r"make it \1"),
)
_TENS = {w: n for n, w in zip(range(10, 101, 10), "ten twenty thirty forty fifty sixty seventy eighty ninety hundred".split(), strict=True)}
_ONES = {w: n for n, w in enumerate("one two three four five six seven eight nine".split(), 1)}
_PERCENT = re.compile(rf"(?P<before>\b(?:volume|sound|brightness)(?: (?:to|at|on))? )(?:a |one )?(?P<ten>{'|'.join(_TENS)})(?:[ -](?P<one>{'|'.join(_ONES)}))?(?P<after> percent|$)", re.IGNORECASE)  # "volume thirty percent"
_PULL_UP = re.compile(r"(?:(?:hey|can you|could you|please|just)[ ,]+)*(?:pull|bring|fire|boot) up (.+?)(?: for me)?", re.IGNORECASE)
_TAKE_ME = re.compile(r"(?:(?:hey|can you|could you|please|just)[ ,]+)*(?:take me (?:over )?(?:to|into)|get me (?:in)?to|let me into) (.+?)(?: please)?", re.IGNORECASE)
_SHUT = re.compile(r"(?:(?:hey|can you|could you|please|just)[ ,]+)*shut (?:(?P<a>.+?) down|down (?P<b>.+?))(?: please| for me)?", re.IGNORECASE)
_TWO_STARTS = re.compile(r"^((?:please |now )?(?:go to|go back|open|close|click on|click|press|start|show me|switch to|search for|play))(?:,? \1)+(?= \w)", re.IGNORECASE)
_NAME_FIRST = re.compile(r"(?P<what>\w[\w ]{1,28}?),? (?:please |now |just |can you |could you )*(?P<does>open|close|minimi[sz]e|maximi[sz]e|start|launch|quit) (?:it|that|this)(?: (?:please|now|up|for me))*", re.IGNORECASE)


_STARTS = r"(?:open|close|go (?:to|back)|press|scroll|search for|copy|paste|cut|type|switch|minimi[sz]e|maximi[sz]e|undo|play|click(?: on)?|save|delete|select|turn|make (?:it|this|the)|take (?:it|that) back|refresh|reload|mute|unmute|pause|resume|skip|zoom|lock|hide|show|start|launch|stop)"
_NEXT_ORDER = re.compile(rf"\b((?:copy|cut|save|paste|undo|close|minimi[sz]e) (?:it|this|that)|select (?:all|everything)) (?={_STARTS}\b)", re.IGNORECASE)


_CLEAR_START = re.compile(r" (?=(?:open|close (?:it|this|that|the)|go (?:to|back)|press|scroll|switch to|minimi[sz]e|maximi[sz]e|search for|(?:copy|paste|cut) (?:it|that|this)|type|click on|take me back$)\b)", re.IGNORECASE)


def runs_on(name: str) -> bool:
    return bool(re.search(rf"[,;.]{_CLEAR_START.pattern}", name, re.IGNORECASE))


def halves(text: str) -> list[tuple[str, str]]:
    """Where a second order may begin that was said without a pause: "open a new tab go to Wikipedia"."""
    head = text[: m.start()] if (m := _FOR_OTHERS.search(re.sub("search", "xxxxxx", text, flags=re.IGNORECASE))) else text
    return [(text[: m.start()], text[m.end() :]) for m in _CLEAR_START.finditer(text) if 0 < m.start() < len(head) + 1 and not _GOES_ON.search(text[: m.start()])]


_OPEN_THEN = re.compile(rf"\b(?:open|start|launch|go to|switch to) ((?:the )?\w+(?: \w+)??)(?={_CLEAR_START.pattern})", re.IGNORECASE)


def with_commas(text: str) -> str:
    """What is spoken has no commas, and the recognisers often write none: "Copy this Open Notepad and paste it", "select all copy it". A capital letter in the
    middle, or an order that is whole already, shows where the next one begins."""
    start = m.start() if (m := _FOR_OTHERS.search(text)) else len(text)
    text = _OPEN_THEN.sub(lambda m: f"{m[0]}," if m.start() < start and known(m[1]) else m[0], text)
    head, tail = (text[: m.start()], text[m.start() :]) if (m := _FOR_OTHERS.search(text)) else (text, "")
    head = re.sub(rf"\b(this|that|it|all|everything|tab|window|page|now|there|here|done) (?=(?-i:[A-Z])[a-z]+)(?={_STARTS} \w)", r"\1, ", head, flags=re.IGNORECASE)
    return _NEXT_ORDER.sub(r"\1, ", head) + tail


def plainer(text: str) -> str:
    """What can be said shorter without losing anything: "close one of the compose windows" (whichever), "open Chrome again", "go to the Gmail icon, just click that"."""
    t = SELECTED.sub("the selected text", with_commas(" ".join(text.split()).rstrip(" .!?")))
    t = _TWO_STARTS.sub(r"\1", re.sub(r" again (?=(?:that|which) (?:i|you|we)\b)", " ", t, flags=re.IGNORECASE))
    if m := _SPEAKS_OF.fullmatch(t):  # "I don't need this tab anymore, close it": the tab, and not the whole window
        t = f"{m['does']} {re.sub(r'^my ', 'this ', m['thing'], flags=re.IGNORECASE)}{m['rest'] or ''}"
    t = _ONE_OF_THOSE.sub(lambda m: f"{m['kind']}{m['between']} {m['kind']}", t)
    if m := _ASKED_FOR.fullmatch(t):
        t = f"{_WHOLE_VERB.get(m['v'].lower(), m['v'])} {m['rest']}"
    for said, plain in _SHORTER:
        t = said.sub(plain, t)
    t = _PERCENT.sub(lambda m: f"{m['before'] or ''}{_TENS[m['ten'].lower()] + (_ONES.get((m['one'] or '').lower()) or 0)}{m['after'] or ''}", t)
    if (m := _PULL_UP.fullmatch(t)) and known(m[1]):
        t = f"open {m[1]}"
    if (m := _TAKE_ME.fullmatch(t)) and known(re.sub(r"^(?:the )?windows (?=settings$)", "", m[1], flags=re.IGNORECASE)):
        t = f"open {'settings' if 'settings' in m[1].lower() else m[1]}"
    if (m := _SHUT.fullmatch(t)) and known(m["a"] or m["b"]):  # "shut Excel down", and never the PC
        t = f"close {m['a'] or m['b']}"
    if (m := _NAME_FIRST.fullmatch(t)) and known(m["what"]):  # "Notepad, close it"
        t = f"{m['does']} {m['what']}"
    if (m := _ANY_ONE.search(t)) and not _FOR_OTHERS.search(t[: m.start()]):
        t = t[: m.start()] + _one_thing(m)
    if m := _AND_CLICK_IT.fullmatch(t):
        return f"{m['go']}click {m['it']}"
    if m := _ANEW.fullmatch(t):
        return m["it"]
    return t if t != text.rstrip(" .!?") else text


def without_praise(text: str) -> str:
    """"Good job, now open the calculator", "okay good, scroll down a bit": what is wanted stands behind the praise."""
    t = " ".join(text.split())
    m = _WELL.match(t)
    if m is None or not (rest := t[m.end() :]) or not m["now"] and not ((re.search(r"[,.!]\s*$", m[0]) or re.match(rf"(?!type){_STARTS}\b", rest, re.IGNORECASE) and not re.fullmatch(r"\W*right\W*", m[0], re.IGNORECASE)) and re.search(r"[a-z]{4}", m[0].lower().replace("okay", ""))):
        return text
    return rest


_NO_WAIT = re.compile(r"(?: no (?=(?:up|down|left|right)$)|, (?:know|now) (?=the \w+ (?:one|tab|video|link|window)$)|[\s,.;]+(?:(?:oh |uh |um )?(?:no,? wait|wait,? no|no,? no|no,? sorry|oh no|sorry|i mean|i meant|wait|scratch that|not that)\b[\s,.]*)+|[,.;] (?:uh |um )?(?:no|actually|rather)\b[\s,.]*)+(?:(?:the|a) (?=\w+$))?", re.IGNORECASE)


def corrected(text: str) -> tuple[str, str] | None:
    """What was said before and after a slip: "open Word, no wait, open Excel". None if nothing was taken back, or if it may be a text for somebody."""
    t = re.sub(r"(?:,? (?:u+h+|u+m+)\b,?)+ ", ", ", " ".join(text.split()).strip(" .!?"))
    if m := re.fullmatch(r"(?P<a>.+?), (?P<b>[\w ]{2,40}?),? (?:i mean|i meant|rather|sorry)", t, re.IGNORECASE):
        found = m["a"], m["b"]
    elif (cuts := list(_NO_WAIT.finditer(t))) and cuts[-1].start() > 0 and t[cuts[-1].end() :]:
        found = t[: cuts[0].start()], t[cuts[-1].end() :]
    else:
        return None
    return None if _FOR_OTHERS.search(re.sub("search", "", found[0], flags=re.IGNORECASE)) else found


_REMARK = re.compile(r"(?!(?:if|when|while|until|once|as soon as|whenever)\b)(?:(?:oh|oops|ouch|hey|hmm|no|yes|well|ah|but|sorry|because)[, ]+)*(?:(?:i|i'm|i've|i'll|we|we're|it|it's|that|that's|this|there|there's|he|she|they|you|too|not|enough|wrong|what a)\b(?! (?:(?:really )?(?:want|need|would like|'d like|wish) (?:you )?to|can|could|should|must|will|would|have to)\b)|(?:the|my|your|these|those) [\w ]{1,40}\b(?:is|are|was|were|has|does|looks|seems|keeps|won't|can't|isn't|doesn't)\b)[^,.;!?]{0,80}", re.IGNORECASE)


_SURELY_A_REMARK = re.compile(r"(?:(?:oh|oops|no|well|sorry|ah)[, ]+)*(?:(?:that's|that is|that was|this is|it's|it is|it was)(?: \w+){0,3} (?:wrong|bad|enough|fine|good|great|perfect|page|tab|window|one|loud|quiet|dark|bright|big|small|far|much|slow|fast|boring|right|nice)|too (?:far|much|loud|quiet|fast|slow|big|small|high|low|long|short|dark|bright)|(?:i|we) (?:didn't|did not|don't|do not) (?:want|need|like|mean) (?:that|this|it|these|those)(?: \w+)?(?: anymore| any more)?|(?:not|wrong) (?:this|that|the)? ?\w+(?: one)?|enough|oops|whoops|oh no)", re.IGNORECASE)


_TOLD_WHY = re.compile(r"(?:(?:okay|ok|so|well|oh|now|because|hey|oops) )*(?:i|i'm|i've|i'll|we|we're|it|it's|this|that|that's|there|there's|they|he|she|you|nobody|somebody|someone|everyone|nothing|something|(?:the|my|this|these|our) [\w']+)(?: [\w'-]+){2,12}", re.IGNORECASE)  # who says why speaks a whole sentence first
_GOES_ON = re.compile(r"\b(?:to|you|we|they|he|she|and|or|then|please|can|could|would|should|will|must|might|may|the|a|an|my|your|how|don't|not|never|if|when|while|until|which|who|what|why|where|let|let's|gonna|going|me|just|of|for|in|on|with|always|i|also|cannot|can't|won't|didn't|doesn't|did|does|do|help|make|button|link|called|named|says|say|said)$", re.IGNORECASE)


def without_remark(text: str) -> str:
    """"That's the wrong page, go back", "too far, scroll up a little", "close Notepad, I am done with it": people say why. "" if there is no such remark."""
    t = " ".join(text.split()).strip(" .!?,")
    parts = re.split(r"\s*[,.;!]\s+", t)
    if len(parts) == 1:  # spoken without a pause: "that's the wrong page go back"
        parts = next(([t[: m.start()], t[m.end() :]] for m in re.finditer(rf" (?={_STARTS}\b)", t, re.IGNORECASE) if _SURELY_A_REMARK.fullmatch(before := t[: m.start()]) or _TOLD_WHY.fullmatch(before) and not _GOES_ON.search(before) and not _FOR_OTHERS.search(before) and " " in t[m.end() :]), parts)
    parts[0] = _WELL.sub("", parts[0], count=1) or parts[0]  # "okay fine that's all for now, just minimize this window"
    if not 2 <= len(parts) <= 6 or _FOR_OTHERS.search(parts[0]) and not _REMARK.fullmatch(parts[0]):
        return ""
    small = re.compile(r"(?:(?:oh|oops|whoops|ouch|hey|hmm|no|yes|well|ah|sorry|okay|ok|so|please)[, ]*)+", re.IGNORECASE)
    if len(parts) == 2 and re.fullmatch(r"(?:oh )?(?:oops|whoops|ouch|oh no)", parts[0], re.IGNORECASE):
        return parts[1]
    first = next((i for i, p in enumerate(parts) if not small.fullmatch(p) and not _REMARK.fullmatch(p) and not (_TOLD_WHY.fullmatch(p) and not _GOES_ON.search(p))), len(parts))
    if 0 < first < len(parts) and any(_REMARK.fullmatch(p) or _TOLD_WHY.fullmatch(p) or re.fullmatch(r"(?:oh |oh no )?(?:oops|whoops|ouch|oh no|damn)", p, re.IGNORECASE) for p in parts[:first]):
        order = ", ".join(parts[first:])
        if re.match(r"(?:please |just |can you |could you )*(?:bring|get|open) (?:it|that) (?:back|again)", order, re.IGNORECASE) and re.search(r"\bclosed\b.*\btab\b", " ".join(parts[:first]), re.IGNORECASE):
            return "reopen closed tab"
        if re.search(r"\btab\b", " ".join(parts[:first]), re.IGNORECASE) and (m := re.fullmatch(r"((?:please |just |so )*close) (?:it|this|that|in|aid|at)", order, re.IGNORECASE)):
            return f"{m[1]} this tab"  # not the whole window
        return re.sub(r"^(?:(?:can|could|would|will) you (?:please |just )?|so |then )", "", order, flags=re.IGNORECASE)
    last = next((i for i in range(len(parts) - 1, -1, -1) if not _REMARK.fullmatch(parts[i])), -1)
    if 0 <= last < len(parts) - 1 and not _FOR_OTHERS.search(" ".join(parts[: last + 1])):
        return ", ".join(parts[: last + 1])
    return ""


_ASKED_FOR = re.compile(r"(?:would|do) you mind (?P<v>[a-z]+)ing (?P<rest>.+?)(?: for me)?(?: please)?", re.IGNORECASE)
_WHOLE_VERB = {"clos": "close", "minimiz": "minimize", "minimis": "minimize", "maximiz": "maximize", "maximis": "maximize", "typ": "type", "mut": "mute", "scroll": "scroll", "past": "paste", "delet": "delete", "remov": "remove", "sav": "save", "mak": "make", "writ": "write", "mov": "move", "shar": "share", "putt": "put", "gett": "get", "sett": "set", "paus": "pause", "resum": "resume", "tak": "take", "giv": "give", "us": "use", "chang": "change"}


def straight(text: str) -> str:
    """The same words in the order of an order. People who speak praise first ("okay good, now …"), begin twice ("go go to …"), and name the thing
    before they say what to do with it: "all the text you wrote, copy that, open a new tab and paste the same text"."""
    t = without_praise(text)
    if typed := _FOR_OTHERS.search(t):  # what follows are words for somebody else: they stay as they are
        head, tail = t[: typed.start()], t[typed.start() :]
    else:
        head, tail = t, ""
    head = _TWICE.sub(lambda m: m["w"], head)
    if not tail or re.match(r"send (?:it|that|this)\b", tail, re.IGNORECASE):
        whole = f"{head}{tail}".rstrip(" .!?")
        if m := _FIRST_THE_THING.fullmatch(whole):
            what = re.sub(r"^go to ", "", m["what"], flags=re.IGNORECASE).strip(" ,.")
            whole = f"{m['does']} {what}{m['rest']}"
        return _SAME.sub("paste", whole)
    return f"{head}{tail}"
