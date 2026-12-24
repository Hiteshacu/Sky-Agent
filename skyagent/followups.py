"""What is said after a task and belongs to it: "from Barkur to Bangalore" after "open redBus and search a bus".

Such a sentence is no instruction by itself. Here it is put into the task it belongs to: a new detail is added, and one of
the same sort (another day, another town) takes the place of the old one. No rules for single sites or tasks: only for the
sorts of details people give afterwards. What does not clearly belong to the task before stays what it is.
"""

from __future__ import annotations

import contextlib
import re
from datetime import date

from . import dates, jobs, talk

_AMOUNT = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|\d{1,3})"
_NAME = r"(?!(?:where|what|which|who|when|how|why|here|there|now|then|me|you|it|that|this|scratch|beginning|start)\b)[^\W\d_][\w'’.-]+(?: (?!(?:to|from|on|at|for|under|below|above|over|after|before|in|by|with|and|then|today|tomorrow|next|this|only|instead|please)\b)[^\W\d_][\w'’.-]*){0,3}"
_DAY = r"(?:(?:on|for|this|the) )*" + dates.DAY.pattern.replace(r"\b(?:", "(?:", 1)
_CLOCK = r"(?:\d{1,2}(?:[:.]\d\d)? ?(?:[ap]\.?m\b\.?|o'?clock)|\d{1,2}:\d\d|noon|midnight)"
# The sorts of details. One of each belongs to a task; a new one replaces the old one.
SORTS: dict[str, re.Pattern[str]] = {k: re.compile(v, re.IGNORECASE) for k, v in {
    "from": rf"(?:starting |leaving |departing )?from (?!\d|{_CLOCK})(?:the )?(?P<v>{_NAME})",
    "to": rf"(?:going |travel(?:l?ing)? |up )?to (?!\d|(?:be|do|go|get|see|make|find|book|open)\b)(?:the )?(?P<v>{_NAME})",
    "day": rf"(?P<v>{_DAY})",
    "time": rf"(?P<v>(?:at|after|before|around|by|from|until|till) {_CLOCK}|in the (?:morning|afternoon|evening|night)|at night|(?:early |late )?(?:morning|afternoon|evening|night))",
    "price": r"(?P<v>(?:under|below|less than|cheaper than|up to|within|over|above|more than|between|around) (?:₹|rs\.? ?|inr |\$|€|£)?\d[\d,.]*k?(?: ?(?:and|to|-) ?(?:₹|rs\.? ?|\$|€|£)?\d[\d,.]*k?)?(?: ?(?:rupees|rs|inr|dollars|euros?|pounds|bucks))?(?! ?(?:people|persons|seats?|tickets?|o'?clock|[ap]m)\b))",
    "count": rf"(?:for )?(?P<v>{_AMOUNT} (?:people|persons?|passengers?|adults?|children|kids|guests?|seats?|tickets?|rooms?|nights?|pieces|of (?:them|those)))",
    "size": r"(?:in )?(?P<v>size (?:\d{1,3}(?:\.\d)?|x{0,3}[sml]|small|medium|large|extra large)|(?:small|medium|large) size)",
    "colour": r"(?:in |the )?(?P<v>(?:(?:dark|light) )?(?:red|blue|green|black|white|yellow|grey|gray|pink|brown|orange|purple|silver|golden?) ?(?:colou?r|ones?)?)",
    "kind": r"(?P<v>(?:(?:only|just) )?(?:non[- ]?)?(?:ac|a/c|air[- ]conditioned|veg(?:etarian)?|vegan)(?: (?:semi )?(?:sleeper|seater|room|bus|food))?|(?:(?:only|just) )?(?:semi[- ])?(?:sleeper|seater)|(?:first|second|business|economy) class|one[- ]way|round trip|return trip|direct|non[- ]?stop)",
    "only": rf"(?P<v>(?:only|with(?:out)?) (?!(?:it|that|this|you|me|him|her|them|one|(?:a |any )?(?:doubt|problems?|pleasure|issues?|questions?|reason))\b){_NAME})",
}.items()}  # fmt: skip
_LEAD = re.compile(
    r"(?:(?:please|okay|ok|and|now|so|then|also|well|actually|no|sorry|yes|sky|uh|um|i mean(?:t)?|i said|let'?s say|say|maybe|rather|leaving|starting|departing|travelling)[\s,]+"
    r"|(?:make|change|set|switch|move) (?:it|that|this|the (?:date|day|time|route|price|place|town|city))(?: to| for| into)?\s+"
    r"|(?:it (?:should|must|has to) be|it(?:'s| is)|(?:what|how) about|try(?: it)?(?: with)?|look(?: it up)? for|do it for)\s+"
    r"|(?:i (?:want|need|have|would like|'d like)|i'd like)(?: (?:it|to (?:go|travel|leave|start|fly|book it|be there)|that))?\s+(?=(?:from|to|on|at|for|under|below|after|before|in|only|with|today|tomorrow|next)\b))", re.IGNORECASE)  # fmt: skip
_TAIL = re.compile(r"(?:[\s,]+(?:please|instead|then|now|for me|okay|ok|thanks|thank you|actually|this time|right))+$", re.IGNORECASE)
_ROUTE = re.compile(rf"(?P<a>{_NAME}) to (?P<b>{_NAME})", re.IGNORECASE)
_TRAVELS = re.compile(r"\b(?:bus(?:es)?|trains?|flights?|cabs?|taxis?|cars?|tickets?|trip|route|directions?|travel\w*|journey|ferry|drive|way|coach(?:es)?)\b|\bfrom\b.*\bto\b", re.IGNORECASE)
_DATED = re.compile(r"\b(?:book\w*|reserv\w*|schedul\w*|meetings?|events?|appointments?|remind\w*|calendar|hotels?|rooms?|tables?|films?|movies?|shows?|weather|timings?|class(?:es)?|call)\b", re.IGNORECASE)
_SWAPS = (
    re.compile(rf"(?:change|replace|switch) (?P<old>{_NAME}) (?:to|with|by|into|for) (?P<new>{_NAME})", re.IGNORECASE),
    re.compile(rf"(?P<new>{_NAME}) instead of (?P<old>{_NAME})", re.IGNORECASE),
    re.compile(rf"not (?P<old>{_NAME}?)(?:,| but|, but| rather) (?P<new>{_NAME})", re.IGNORECASE),
)
# Tasks that a detail can belong to. "Open Notepad" and "scroll down" have none.
_OPEN_TO_MORE = re.compile(r"\b(?:search|find|look|book|reserve|show|check|compare|list|order|buy|get|need|want|plan|schedule|set|add|create|make|remind|play|filter|sort|suggest|recommend|translate|research|convert)\b", re.IGNORECASE)
# The next step with what stands on the screen now: "sort by price", "the cheapest one", "which one is best?", "show me the seats".
_BEST = r"(?:cheapest|lowest|costliest|highest|best(?: rated)?|top(?: rated)?|fastest|quickest|shortest|longest|earliest|latest|nearest|closest|newest|oldest|biggest|smallest)"
_ON = re.compile(
    rf"(?:sort|filter|arrange|group|narrow|limit|order) (?:it |them |these |those |this |the (?:list|results?|page) )*(?:by|for|to|with|from)\b.{{2,80}}"
    rf"|(?:(?:select|choose|pick|take|open|show(?: me)?|suggest(?: me)?|tell me|give me|find(?: me)?|go (?:with|for)|i(?:'ll| will)? (?:want|take|prefer))\s+)?(?:the |a )?(?:\w+ )?{_BEST}(?: (?:one|ones|of (?:them|these|those)|option|(?!(?:wishes|regards|friends?|practices?|luck|guess|part|thing)\b)\w+))?(?: (?:and|then|,).{{2,120}})?"
    rf"|(?:and |so )?which(?: (?:one|ones|of (?:them|these|those)|\w+))? (?:is|are|has|have|costs?|takes?|leaves?|comes?|goes?|would)(?: \w+){{0,4}}? (?:{_BEST}|better|cheaper|faster|free|available|good|earlier|later|less|more|first|last)(?: (?:one|ones|here|of (?:them|these|those|all)|option|to \w+|time|price|money|seats?|reviews?|rating))*(?: (?:and|then|,).{{2,120}})?"
    r"|(?:only|just) (?:show |list )?(?:me )?(?:the )?[\w' -]{2,40} (?:ones?|only)"
    r"|(?:show|tell|list|give|check|see|compare|suggest|recommend)(?: me)?(?: (?:the|all|all the|their|its|some|good|best|available|free|more))* (?:seats?|prices?|details?|reviews?|ratings?|timings?|times|options?|results?|offers?|photos?|sizes?|colou?rs?|availability|them|these|those|both)(?: .{0,60})?", re.IGNORECASE)  # fmt: skip
_RESUME = re.compile(
    r"(?:please |okay |ok |now |sky |let'?s )*(?:(?:(?:continue|resume|carry on|go on)(?: with)?|go back to|come back to|return to)(?! (?:where|(?:the |my )?(?:page|tab|window|previous|last|next|first|start|top|home|desktop|main)\b)) (?:the |my |that |our )?(?P<what>.{3,60}?)(?: (?:task|again|from before|we (?:did|had|started)))?"
    r"|(?:continue|resume|carry on|go on)(?: where (?:we|you|i) (?:left off|stopped|were))?(?: (?:with|from) (?:it|that|there|before))?)[.!]*", re.IGNORECASE)  # fmt: skip


def bare(text: str) -> str:
    """Without "okay, make it" in front and "please" behind."""
    text = " ".join(text.replace("’", "'").split()).strip(" .,!?")
    while (shorter := _TAIL.sub("", _LEAD.sub("", text, count=1) if _LEAD.match(text) else text)) != text and shorter:
        text = shorter
    return re.sub(r"\b(?:(?:on|for) )?the (\d{1,2})(?:st|nd|rd|th)(?= (?:at|after|before|from|to|and|for|in)\b|$)", _next_one, text, flags=re.IGNORECASE)


def _next_one(m: re.Match[str]) -> str:
    """"On the 28th": the next 28th there is, "on 28 December"."""
    today, day = date.today(), int(m[1])
    for later in range(13):
        with contextlib.suppress(ValueError):
            if (there := date(today.year + (today.month - 1 + later) // 12, (today.month - 1 + later) % 12 + 1, day)) >= today:
                return f"on {day} {dates.MONTHS[there.month - 1]}"
    return m[0]


def details(text: str, travels: bool = True) -> dict[str, str]:
    """The details in words that are nothing but details, {"from": "from Barkur", ...}; empty if anything else is said."""
    rest, found = bare(text), {}
    if travels and (m := _ROUTE.fullmatch(rest)) and not talk.ACTION.match(rest) and not re.match(r"(?:from|to|go|going|back|next|listen|talk|speak|click|welcome|nice|used|want|need|due|thanks|change|show|replace|not|i|we|you|he|she|it|they)\b", rest, re.IGNORECASE):
        return {"from": f"from {m['a']}", "to": f"to {m['b']}"}
    while rest:
        for sort, pattern in SORTS.items():
            if sort not in found and (m := pattern.match(rest)) and (m.end() == len(rest) or re.match(r"[\s,.;]", rest[m.end():])):
                piece = m[0].strip()
                found[sort] = f"on {piece}" if sort == "day" and re.match(r"\d|(?:mon|tues|wednes|thurs|fri|satur|sun)day", piece, re.IGNORECASE) else f"for {piece}" if sort == "count" and not piece.lower().startswith("for") else piece
                rest = re.sub(r"^(?:[\s,.;]+|(?:and|but|also|then|please)\b)+", "", rest[m.end():])
                break
        else:
            return {}
    return found


def given(task: str) -> dict[str, str]:
    """The details that stand in the words of a task: {"from": "Barkur", "to": "Bangalore", "day": "28 December"}."""
    found: dict[str, str] = {}
    for sort, pattern in SORTS.items():
        if sort in ("colour", "only", "kind") or sort in ("from", "to") and not _TRAVELS.search(task):
            continue
        if m := next((m for m in pattern.finditer(task) if m.start() == 0 or not task[m.start() - 1].isalnum()), None):
            found[sort] = re.sub(r"^(?:on|for) ", "", m["v"], flags=re.IGNORECASE)
    return found


def put_in(task: str, new: dict[str, str]) -> str:
    """The task with these details. The old ones of the same sort go; each stands in the part of the task it belongs to."""
    pieces = jobs.parts(task) or [task]
    at = next((i for i, p in enumerate(pieces) if any((m := SORTS[s].search(p)) and _whole(p, m) for s in new)), None)
    if at is None:
        at = next((i for i in range(len(pieces) - 1, -1, -1) if _TRAVELS.search(pieces[i]) and _OPEN_TO_MORE.search(pieces[i])), None) if {"from", "to"} & set(new) else None
    if at is None:
        at = next((i for i, p in enumerate(pieces) if _OPEN_TO_MORE.search(p)), len(pieces) - 1)
    for sort in new:
        pieces = [" ".join(p[: m.start()].split() + p[m.end():].split()) if (m := next((m for m in SORTS[sort].finditer(p) if _whole(p, m)), None)) else p for p in pieces]
    pieces[at] = " ".join([pieces[at], *(new[s] for s in SORTS if s in new)]).strip()
    return " and ".join(p for p in pieces if p)


def _whole(text: str, m: re.Match[str]) -> bool:
    return (m.start() == 0 or not text[m.start() - 1].isalnum()) and (m.end() == len(text) or not text[m.end()].isalnum())


def looks_like_one(text: str) -> bool:
    """Is this only a detail, or a word that points to what was just done? Then it is nothing by itself."""
    return bool(details(text)) or bool(_ON.fullmatch(bare(text))) or any(p.fullmatch(bare(text)) for p in _SWAPS)


def merged(text: str, task: str) -> str:
    """The whole task, with what was said now put in; "" if that does not belong to it."""
    if not _OPEN_TO_MORE.search(task):
        return ""
    words = bare(text)
    for pattern in _SWAPS:
        if (m := pattern.fullmatch(words)) and re.search(rf"\b{re.escape(m['old'])}\b", task, re.IGNORECASE):
            return re.sub(rf"\b{re.escape(m['old'])}\b", lambda _, n=m["new"]: n, task, flags=re.IGNORECASE)  # type: ignore[misc]
    new = details(text, bool(_TRAVELS.search(task)))
    if not _TRAVELS.search(task) and {"from", "to"} & set(new) and not {"from", "to"} & set(given(task)):
        return ""  # "to Bangalore" after "find a recipe"
    if {"day", "time"} & set(new) and not _TRAVELS.search(task) and not _DATED.search(task) and not {"day", "time"} & set(given(task)):
        return ""  # "tomorrow" after "look for shoes"
    return put_in(task, new) if new else ""


def next_step(text: str) -> bool:
    """Something to be done with what is on the screen now: "sort by price", "the cheapest one"."""
    return bool(_ON.fullmatch(bare(text)))


def with_step(task: str, text: str) -> str:
    """The task with that next step at its end: "... and sort by price"."""
    words = bare(text)
    return f"{task} and {words if re.match(r'(?:sort|filter|arrange|group|narrow|limit|order|select|choose|pick|take|open|show|suggest|tell|give|find|list|check|see|compare|recommend)\b', words, re.IGNORECASE) else 'tell me ' + words}"


def resumes(text: str) -> str | None:
    """"Go back to the bus search": "bus search"; "" for "continue"; None if it is something else."""
    m = _RESUME.fullmatch(" ".join(text.split()))
    return None if m is None else (m["what"] or "")
