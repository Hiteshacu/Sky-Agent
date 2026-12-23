"""Is a sentence one clear command, or a job of several steps that depend on what the screen shows?"""

from __future__ import annotations

import re

from . import instant, talk

_GOAL = re.compile(
    r"\b(?:book|reserve|schedule|compare|fill (?:in|out|up)?|complete|order|add .{2,60} to (?:my |the )?(?:cart|basket|bag|list|calendar)|check (?:the )?(?:price|availability|status|timings?)|"
    r"find .{2,80}\b(?:on|from|to|under|below|for|in|near|between)\b|look for .{2,80}\b(?:on|from|under|for|in|near)\b|(?:the )?(?:cheapest|lowest|best rated|nearest|earliest|latest|top \w+)|"
    r"show me .{2,60} (?:on|from|under|for)|filter|sort (?:by|them)|go through|one by one|each (?:one|of)|all (?:the )?\w+|until|keep (?:on )?\w+ing)\b", re.IGNORECASE)  # fmt: skip
_ONLY_SEARCH = re.compile(r"^(?:please |can you |could you )*(?:google|search (?:the web |the internet |google |online )?(?:for )?|look up|web search)\b", re.IGNORECASE)
_NOT_HERE = re.compile(r"\b(?:e-?mail|mail|message|whats\s?app|text) (?:to )?\w+|\b(?:remind me|remember|joke|story|poem|essay|research)\b", re.IGNORECASE)

_TELLS = re.compile(r"^(?:(?:and|so|but|well|okay|ok|yes|no)[\s,]+)*(?:(?:i|we|he|she|they|you)(?:'(?:m|ll|ve|re|d|s))?|my|our|his|her|their)\b(?! (?:want|need|would like|'d like)(?: you)? to\b)", re.IGNORECASE)  # told, not asked for
_BEGINS = re.compile(r"^(?:(?:please|now|okay|ok|so|then|can you|could you|i (?:want|need) you to)[\s,]+)*(?:book|reserve|compare|fill|order|add|check|find|look|go|sort|filter|complete|schedule|open|select|choose|show)\b", re.IGNORECASE)
_MORE = re.compile(r"\b(?:cheapest|lowest|fastest|earliest|latest|best|tell me|sort|filter|select|choose|check|compare|after|before \d|under|below)\b", re.IGNORECASE)


def is_job(text: str) -> bool:
    """Does this need several steps that depend on what the screen shows? Clear single commands stay as fast as they are."""
    words = text.split()
    if len(words) < 5 or _ONLY_SEARCH.match(text) and not re.search(r"\b(?:and|then)\b", text, re.IGNORECASE):
        return False
    if _NOT_HERE.search(text) or _TELLS.match(text):
        return False
    begins = _BEGINS.match(text)
    commands = instant.parse(text)
    if commands is not None:  # clear commands, unless a part was only made to fit, or more is wanted than the prepared way gives
        ways = {c.action for c in commands}
        return bool(_GOAL.search(text)) and (len(commands) > 1 and bool(ways & {"turn", "do_shown"}) or bool(ways & {"bus_search", "visit_site"}) and bool(_MORE.search(text)))
    if talk.clearly(text) and not begins:
        return False
    return bool(_GOAL.search(text)) or len(words) >= 12 and len(re.findall(r"\b(?:and|then|after|next|so)\b", text, re.IGNORECASE)) >= 2
