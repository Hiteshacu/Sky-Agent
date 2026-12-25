"""Is a sentence one clear command, or a job of several steps that depend on what the screen shows?"""

from __future__ import annotations

import re

from . import apps, instant, media, talk
from .dates import DAY

_GOAL = re.compile(
    r"\b(?:book|reserve|schedule|compare|fill (?:in|out|up)?|complete|order|add .{2,60} to (?:my |the )?(?:cart|basket|bag|list|calendar)|check (?:the )?(?:price|availability|status|timings?)|"
    r"find .{2,80}\b(?:on|from|to|under|below|for|in|near|between)\b|look for .{2,80}\b(?:on|from|under|for|in|near)\b|(?:the )?(?:cheapest|lowest|best rated|nearest|earliest|latest|top \w+)|"
    r"show me .{2,60} (?:on|from|under|for)|filter|sort (?:by|them)|go through|one by one|each (?:one|of)|every (?!(?:one\b|thing|day|time|week|month|year|morning|evening|night|hour|minute|\w+day))\w+|all (?:the )?\w+|until|keep (?:on )?\w+ing)\b", re.IGNORECASE)  # fmt: skip
_ONLY_SEARCH = re.compile(r"^(?:please |can you |could you )*(?:google|search (?:the web |the internet |google |online )?(?:for )?|look up|web search)\b", re.IGNORECASE)
_NOT_HERE = re.compile(r"\b(?:e-?mail|mail|message|whats\s?app|text(?! (?:files?|box\w*|fields?|documents?|size|in|on|of|from|here|below|above|is)\b)) (?:to )?\w+|\b(?:remind me|remember|joke|story|poem|essay|research)\b", re.IGNORECASE)

_TELLS = re.compile(r"^(?:(?:and|so|but|well|okay|ok|yes|no)[\s,]+)*(?:(?:i|we|he|she|they|you)(?:'(?:m|ll|ve|re|d|s))?|my|our|his|her|their)\b(?! (?:want|need|would like|'d like)(?: you)? to\b)", re.IGNORECASE)  # told, not asked for
_BEGINS = re.compile(r"^(?:(?:please|now|okay|ok|so|then|can you|could you|i (?:want|need) you to)[\s,]+)*(?:book|reserve|compare|fill|order|add|check|find|look|go|sort|filter|complete|schedule|open|select|choose|show)\b", re.IGNORECASE)
_MORE = re.compile(r"\b(?:cheapest|lowest|fastest|earliest|latest|best|tell me|sort|filter|select|choose|check|compare|after|before \d|under|below)\b", re.IGNORECASE)


_MINE = re.compile(r"^(?:(?:please|okay|ok|so|now)[\s,]+)*(?:how (?:much|many)|what|when|where|which)\b.{0,60}?\b(?:my|this|here)\b", re.IGNORECASE)
_ACCOUNT = re.compile(r"^(?:(?:please|okay|ok|so|now|sky|can you|could you|i (?:want|need|would like) (?:you )?to)[\s,]+)*(?:cancel|renew|reschedule|upgrade|downgrade|unsubscribe|recharge|track|return|pay|end|stop) (?:from )?(?:my|our|this|the) (?:[\w-]+ ){0,3}?"
                      r"(?:membership|subscription|plan|booking|reservation|appointment|order|ticket|trial|parcel|package|shipment|bill|phone|mobile|sim|insurance|policy|book|item|account|service|contract|newsletter|visit)s?\b", re.IGNORECASE)
_SENDS_BACK = re.compile(r"^(?:please |can you |could you |i (?:want|need|would like) to )*(?:return|send back|exchange|refund|reorder|cancel) (?:the|my|this|that) .{2,60}?\b(?:order|orders|purchase|purchases|too (?:small|large|big|long|short)|money back|broken|damaged)\b", re.IGNORECASE)
_TAKEN = frozenset("download open save click pay print send add cancel book renew track copy put write".split())
_PLACE = re.compile(r"^(?:in|on|from) (?:this|the|that) (?:\w+ ){0,2}?\w+(?:,\s*|\s+)", re.IGNORECASE)  # "in this table, mark ..."
# What makes one instruction more than one action: things to be filled in, and a second action.
_NAMED = re.compile(r"\b(?:called|named|titled|with the (?:name|title|number|date|time|text|price))\b", re.IGNORECASE)
_CLOCK = re.compile(r"\b(?:\d{1,2}(?::\d\d)?\s*[ap]\.?\s?m\b|\d{1,2}:\d\d\b|(?:at|from) (?:noon|midnight|\d{1,2}\b))", re.IGNORECASE)
_VALUE = re.compile(r"\b(?:age|size|quantity|colou?r|number|price|time|date|language|name|town|city|status|amount)\b.{0,20}?\b(?:to|is|of|above|below|over|under|\d+)\b|\b(?:in|of) size \w+", re.IGNORECASE)
_THEN = re.compile(r"(?:,|[.;!?]+(?=\s)|\n|\band\b|\bthen\b)\s*(?:(?:and|then|also|please|after that)\s+)*(?P<verb>[a-z]+)(?P<it>\s+(?:it|them|that one|those)\b)?", re.IGNORECASE)
_ALSO = re.compile(r"(?:mark|tick|untick|label|assign|sort|filter|answer|join|attach|apply|reserve|compare|expand|collapse)\b", re.IGNORECASE)  # acts too, but not worth a rule of their own in talk.py
_ASKED = re.compile(r"\b(?:you to|can you|could you|please|you (?:should|must|have to|need to))\b", re.IGNORECASE)


def _acts(text: str) -> bool:
    return bool(talk.ACTION.match(text) or _ALSO.match(text))


# "..., but do not book it": nothing to be done, but something that holds all the time. "Don't forget to save it" is an instruction.
_RULE = re.compile(r"(?:^|[,;.!?]\s*|\s(?=(?:and|but|so|also|please)\b))(?:(?:and|but|so|also|please)\s+)*(?P<rule>(?:do not|don'?t|never|make sure (?:that )?(?:you |to )?(?:do not|don'?t|not|never))\b(?!\s+(?:forget|hesitate|worry|mind|stop|only|just)\b)(?:[^.;!?\n]|[.!?](?=\S))*)", re.IGNORECASE)
_WITHOUT = re.compile(r"\bwithout (?:\w+ing)\b(?:[^.;,!?\n]|[.!?](?=\S))*?(?=$|[.;,!?\n]|\band\b|\bthen\b)", re.IGNORECASE)
_NOR = re.compile(r"(?:buy|pay|order|send|submit|delete|remove|sign|log ?in|confirm|post|book|reserve|purchase)\b", re.IGNORECASE)


def parts(text: str) -> list[str]:
    """The instructions in one sentence, in the words of the user: "change the language, switch off the newsletter and save it" has three."""
    return [part for piece in _pieces(text) if (part := _RULE.sub("", piece).strip(" ,.;"))]


def rules(text: str) -> list[str]:
    """What the user forbade: "do not book it"."""
    return [m["rule"].strip(" ,.;") for piece in _pieces(text) for m in _RULE.finditer(piece)] + [m[0].strip(" ,.;") for m in _WITHOUT.finditer(text)]


_CONDITION = re.compile(r"(?:^\s*|[,;.]\s*|\b(?:and|but|or|then)\s+)(?:only )?(?:if|unless|in case|as long as|when(?! (?:is|are|was|were|will|does|do|did|can|must|should)\b))\b[^,;.]*$", re.IGNORECASE)


def _pieces(text: str) -> list[str]:
    if re.match(r"\s*1[.)]\s", text):  # a list: "1. open the shop 2. search for a bottle"
        text = re.sub(r"(?:^|(?<=\s))\d{1,2}[.)]\s+", "\n", text)
    text = re.sub(r"(?m)^\s*[-*•]\s+", "", text)
    found, begin, looked = [], 0, 0
    for m in _THEN.finditer(text):
        if _acts(text[m.start("verb"):]) and _CONDITION.search(text[max(begin, looked):m.start()]):
            looked = m.start("verb")
            continue  # "if I am not free, then take the next hour": alone, the second half would be done in any case
        if re.match(r"\s*(?:and|,)", m[0]) and _NOR.match(m["verb"]) and (r := _RULE.search(text[begin:m.start()])) and r.end() == m.start() - begin:
            continue  # "do not add anything and pay": both are forbidden
        if _acts(text[m.start("verb"):]) or m["verb"].lower() in ("tell", "read", "say", "list", "suggest", "recommend", "summarise", "summarize", "show"):
            found.append(text[begin:m.start()])
            begin = m.start("verb")
    return [p for part in (*found, text[begin:]) if (p := part.strip(" ,.;"))]


def _parts(text: str) -> int:
    """How many things does this instruction name that have to be filled in or done one after the other?"""
    more = [m for m in _THEN.finditer(text) if _acts(m["verb"]) or m["verb"].lower() in ("tell", "read", "say")]
    chained = len(text.split()) >= 10  # "... and put it in the cart": the second action needs what came out of the first
    return sum(1 + bool(m["it"] and chained) for m in more) + sum(bool(p.search(text)) for p in (_NAMED, _CLOCK, _VALUE, DAY))


# A question on the page that needs more than a letter: code, a query, a text.
_SOLVE = re.compile(
    r"^(?:(?:please|now|okay|ok|so|then|can you|could you|i (?:want|need) you to)[\s,]+)*(?:solve|answer|work out|(?:write|type|give|find) (?:me )?(?:the |a |an )?(?:\w+ )?(?:code|quer(?:y|ies)|program|function|solution|answer)s? (?:for|to|of)) "
    r"(?:to )?(?:this|these|that|the|each|every|all)\b.{0,40}\b(?:questions?|problems?|exercises?|puzzles?|quer(?:y|ies)|one)\b", re.IGNORECASE)  # fmt: skip


# "Read my latest email and reply that I will come": what is answered has to be opened first.
_READ_THEN_ANSWER = re.compile(
    r"^(?:(?:please|now|okay|ok|can you|could you|i (?:want|need) you to)[\s,]+)*(?:read|open|check|go through|look at) .{0,60}?\b(?:e-?mails?|mails?|messages?|chats?|comments?|reviews?)\b.{0,60}?\b(?:and|then)\s+(?:then\s+|also\s+)?(?:reply|answer|respond|write back|forward)\b", re.IGNORECASE)  # fmt: skip


# "Which bus is the cheapest one after nine, open it": the question has to be answered from the screen before the second part can be done.
_FIND_THEN_ACT = re.compile(
    r"^(?:(?:please|now|okay|ok|so|then|tell me|see|check|find(?: out)?)[\s,]+)*(?:which|what|who|where|whichever)\b.{8,160}?[\s,.;?!]+(?:(?:and|then|please|just) )*(?:open|click|select|choose|pick|book|play|tick|mark|take|press)(?: on)? (?:it|that|that one|this one|them)\W*$", re.IGNORECASE)


# Work on the page in front that no single command does: read all of it, try it out, change how something plays, write a post in it.
_ON_THE_PAGE = re.compile(
    r"^(?:(?:please|now|okay|ok|so|then|can you|could you|i (?:want|need) you to)[\s,]+)*(?:"
    r"(?:search|look|find|check)(?: for| up)? .{5,120}?\b(?:and|then)\s+(?:list|compare|tell me|show me|give me) (?:me )?(?:all )?(?:of )?(?:the |your |their )?(?:options?|choices?|times?|prices?|connections?|offers?)\b.*|"
    r"(?:scroll|go|look|read|browse|skim) (?:through|down|over) .{3,60}?\b(?:and|then)\s+(?:tell me|list|sum|say|find|count|write down|show me)\b.*|"
    r"(?:test|try(?: out)?|check|review|inspect|audit) (?:the |this |my )?.{2,50}?\b(?:form|page|site|website|app|program|game|buttons?|links?|menu|screen|flow|sign ?up|log ?in|checkout)\b.{0,60}?\b(?:and|then)\s+(?:tell me|list|say|report|write down|show me)\b.*|"
    r"(?:play|run|watch|set|make|change)(?: (?:it|this|the (?:video|film|song|podcast|speed|playback speed)))?(?: play)?(?: to| at| with)?(?: a)? (?:double|half|normal|(?:\d(?:\.\d+)?|two|one and a half) ?(?:x|times))(?: the)?(?: speed)?|"
    r"(?:write|create|make|draft) (?:a |an |the )?(?:new )?(?:post|comment|review|reply) (?:here|on this (?:page|site)|in this (?:group|channel))\b.*)[ .!]*$", re.IGNORECASE)  # fmt: skip


# "Write a post in Instagram", "upload my latest photo to Facebook": for a site that is not a chat.
_POST = re.compile(
    r"^(?:(?:please|now|okay|ok|so|then|can you|could you|i (?:want|need) you to)[\s,]+)*(?:write|create|make|draft|prepare|upload|add|share|publish|post|put) .{0,160}?\b(?:post|story|reel|tweet|caption|photo|picture|image|screenshot|video|file|pdf|document)s?\b"
    r".{0,80}?\b(?:in|on|to|into) (?:my |the )?(?P<site>[a-z][\w.]*(?: [\w.]+)?)", re.IGNORECASE)  # fmt: skip
_CHATS = re.compile(r"whats\s?app|telegram|messenger|slack|discord|teams|g?mail|outlook|signal", re.IGNORECASE)


def for_a_site(text: str) -> bool:
    if not (m := _POST.match(text)) or _CHATS.search(m["site"]):
        return False
    first = m["site"].split()[0]
    return bool(apps.site_name(m["site"]) or apps.site_name(first)) or "." in first.strip(".")


_NOT_THERE = frozenset("name email mail address phone number password birthday favourite favorite latest newest about does come much many when where what which there here have this that with your from".split())


def on_the_page(text: str, shown: str) -> bool:
    """A question about something of the user ("where is my parcel, the number is ..."), while the page for it is open:
    then the answer is found there, and not in the head of an AI."""
    if not _MINE.match(text) or not re.search(r"\bmy\b", text, re.IGNORECASE):
        return False
    there = {w.rstrip("s") for w in re.findall(r"[^\W\d_]{4,}", shown.lower())}
    return any(w.rstrip("s") in there for w in re.findall(r"[^\W\d_]{4,}", text.lower()) if w not in _NOT_THERE)


_SEARCH_THEN = re.compile(r"^(?:please |can you |could you )*(?:search|look) for (?P<what>.+?),? (?:and|then|and then) (?P<verb>[a-z]+) (?:me )?(?:all |only )?(?:the ones?|those|them|it|the (?:first|second|third|last|cheapest|best|nearest|newest|latest))\b", re.IGNORECASE)


def search_then_act(text: str) -> bool:
    """"Search for python jobs and save the ones ...": what is found is worked with. Not if it names Google or the web."""
    return bool(_SEARCH_THEN.match(text)) and not re.search(r"\b(?:google|web|internet|online|bing|youtube)\b", text, re.IGNORECASE)


def is_job(text: str) -> bool:
    """Does this need several steps that depend on what the screen shows? Clear single commands stay as fast as they are."""
    words = text.split()
    if for_a_site(text):
        return True
    if _ON_THE_PAGE.match(text) and instant.parse(text) is None:
        return True
    if _SOLVE.match(text) and instant.parse(text) is None:
        return True
    if media.elsewhere(text) or _READ_THEN_ANSWER.match(text) or _FIND_THEN_ACT.match(text):
        return True
    if _ACCOUNT.match(text) or _SENDS_BACK.match(text):
        return True  # "cancel my membership here, it costs too much"
    if len(words) < 5 or _ONLY_SEARCH.match(text) and not re.search(r"\b(?:and|then)\b", text, re.IGNORECASE):
        return False
    if _NOT_HERE.search(text) or _TELLS.match(text):
        return False
    begins = _BEGINS.match(text)
    commands = instant.parse(text)
    if commands is not None:  # clear commands, unless a part was only made to fit, or more is wanted than the prepared way gives
        ways = {c.action for c in commands}
        return bool(_GOAL.search(text)) and (len(commands) > 1 and bool(ways & {"turn", "do_shown"}) or bool(ways & {"bus_search", "visit_site"}) and bool(_MORE.search(text)))
    if _MINE.match(text) and any(m["verb"].lower() in _TAKEN for m in _THEN.finditer(text)):
        return True  # "how much is my electricity bill, and download the one for November"
    if talk.clearly(text) and not begins:
        return False
    acts = _acts(_PLACE.sub("", talk.bare_instruction(text)))
    if not acts and not begins and not _ASKED.search(text) and talk.to_others(text):
        return False  # "the bus was late and then it broke down"
    if acts and _parts(text) >= 2:
        return True
    return bool(_GOAL.search(text)) or len(words) >= 12 and len(re.findall(r"\b(?:and|then|after|next|so)\b", text, re.IGNORECASE)) >= 2
