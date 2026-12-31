"""What does a sentence said in passing mean on the page that is open? "It is too slow", "bigger please", "I'll take the medium one".

The rules (onpage.py, onsite.py) know orders. People also say what they want in a hundred other ways. Then the chosen AI is asked one
small question: which of the orders is that, here? It answers with orders and not with clicks: they are read by the same rules, must fit
the page, and what needs an Allow needs it here too. If the sentence is about something else, everything goes on as without this step."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from typing import Any

from . import groq, instant, media, modes, names, onpage, onsite, product, providers, taskbrain
from .inputs import Control
from .onpage import browser
from .screen import Observation
from .writing import TYPED_AGAIN

LONGEST = 6.0  # seconds, for all questions about one sentence together: a longer wait is worse than asking the user
FEW_WORDS = 3.5  # seconds for up to four words: saying them again is quicker than any longer wait
SOONER = 1.5  # seconds, after which a second model is asked as well: most answers take half of that
_ALLOWED = {"click_nth", "open_result", "scroll", "mute"}  # orders of the rest of the program that are of use on a page
_KEYS = {"volumeup", "volumedown", "alt+left", "alt+right", "ctrl+plus", "ctrl+-", "ctrl+minus", "ctrl+0", "f5"}
_TO_SKY = re.compile(r"\b(?:how are you|who are you|are you (?:there|sure|ok\w*|listening)|your (?:name|voice|settings)|what can you do|(?:hello|hey|hi) sky|good (?:morning|night|evening))\b|^\W*thank(?:s| you)\b", re.IGNORECASE)
_BEGINS_ELSEWHERE = re.compile(r"\W*(?:type|write|dictate|remember|remind|when i say|forget|learn|send (?!me\b|us\b)|email|mail|message|call|launch|create|make (?:me )?an?|draw|design|summari[sz]e|translate|explain|set an? (?:timer|alarm|reminder))\b", re.IGNORECASE)

_A_QUESTION = re.compile(r"\?|\b(?:who|whom|whose|what|which|when|where|why|how|is|are|was|were|does|do|did|has|have|can|could|will|would|any|tell me|read)\b", re.IGNORECASE)

_ASKS = re.compile(r"\?\W*$|^\W*(?:(?:okay|ok|so|and|hey|well|now|please)\W+)*(?:who|whom|whose|what|which|when|where|why|how|is|are|was|were|does|do|did|has|have|can)\b|\b(?:tell me|give me|i (?:want|need|would like|['’]?d like) to know|wonder(?:ing)?|let me know|i need (?:the|a) (?:[\w'’]+ )?(?:name|date|price|number|cost|address|title|total)\b|(?:find out|figure out|see|check|know) (?:who|what|when|where|how|which|if|whether)|i need the|read me|(?:looking for|after) (?:the|this) [\w'’ ]{0,24}(?:name|date|price|author|writer|cost|number|title|address))\b", re.IGNORECASE)
_A_REQUEST = re.compile(r"\W*(?:(?:okay|ok|so|and|hey|hi|well|now|please)\W+)*(?:can|could|would|will) you (?:please |just |maybe )?(?:subscribe|follow|like|save|add|put|open|close|go|take|bring|move|play|pause|stop|skip|turn|make|set|scroll|press|click|remove|search|sort)\b", re.IGNORECASE)  # a wish in the shape of a question
_TO_BE_THERE = re.compile(r"\W*(?:let me )?(?:(?:i|we)(?: want| need|['’]d like| would like)? (?:to )?)?(?:open|see|show(?: me)?|view|check|pull up|go to|take me to|bring up|visit|look at|find(?: me)?|get to)\b", re.IGNORECASE)
_A_TEXT = re.compile(r"\b(?:articles?|stor(?:y|ies)|page|posts?|piece|report|author|by-?line|reporter|published|headline|comments?|website|site|video|review)\b", re.IGNORECASE)
_ASKED_TO_DO = re.compile(r"\b(?:can|could|would|will) (?:you|we)(?: please| just| maybe)? (?!please|just|maybe|tell|say|explain|read|find|see|check|know|figure|remember|look|help|give|summari|list|compare|translate)\w+", re.IGNORECASE)  # anywhere: "There is a post cut off, can you show me the whole thing?"
_AWAY_WITH = re.compile(r"\b(?:no|not|don['’]?t|stop|rid|away|gone|close|remove|hide|dismiss|never|leave me|off my screen)\b", re.IGNORECASE)
_OFFER = re.compile(r"\b(?:offer\w*|newsletter|\d+ ?(?:%|per ?cent)(?: off)?|discount|coupon|pop[- ]?up|mailing list|sign(?:ing)? up|my e?-?mail)(?!\w)", re.IGNORECASE)
_THEIR_GOODS = re.compile(r"\b(?:show me|see|look at|list|view)(?: all)? (?:the |your )?(?P<q>[a-z][\w-]+(?: [a-z][\w-]+)?) (?:that )?(?:you(?:['’]ve got| have| sell| offer| carry)|they (?:have|sell|offer)|(?:in|from) (?:this|the|your) (?:shop|store))\b", re.IGNORECASE)
# "Did anyone like my post?", "I'd like", "stuff from like a week ago": the word is there, and nobody asks for the deed
_NO_DEED = re.compile(r"\b(?:(?:did|do|does|has|have|are|is) (?:any|some|every|no)?(?:one|body|people|they|he|she|many|my|the)(?: \w+){0,3}|who(?: all)?(?: has| have| else)?|how many(?: \w+){0,3}|(?:any|some|every)(?:one|body)(?: \w+)?|people|(?:i|we|they|he|she|you)(?:['’]d| would)|would|looks?|something|anything|things?|stuff|from|feels?|sounds?|seems?|it['’]?s|just|more) (?:dis)?(?:lik(?:e[ds]?|ing)|follow(?:s|ed|ing)?|subscribed?|shared?)\b", re.IGNORECASE)
_TO_BE_TOLD = re.compile(r"\W*(?:(?:okay|ok|so|and|hey|hi|well|now|please|just|(?:can|could|would) you(?: please)?|i (?:want|need|['’]?d like) (?:to|you to))\W+)*(?:tell me|let me know|know|find out|see|check|show me (?:which|who|what|how)|which|who|whose|what|when|where|how|did|does|do|is|are|was|were|has|have)\b", re.IGNORECASE)
_DEEDS = (("dislike", r"dislike|thumbs? down|down-?vote"), ("like", r"lik(?:e|ing)|hearts?|love|thumbs? up|up-?vote"), ("follow", r"follow(?:ing)?|subscrib(?:e|ing)|join"), ("share", r"shar(?:e|ing)|send|pass"))
_OPENING = re.compile(r"\b(?:opening|very first|top(?:most)?|first) (?:one|post|video|item|result|photo|picture|product|article)\b", re.IGNORECASE)
# What people call the things that most sites have. Used only if what the AI answered led nowhere, and only where the page has it: (their words, the order or the control it is)
_EVERYDAY: tuple[tuple[str, str], ...] = (
    (r"(?:right )?after this(?: one| video)?|comes (?:right )?(?:next|after)|next (?:one|video|clip|up)|following (?:one|video)", "next video"),
    (r"before this one|previous (?:one|video)|video before|one before", "previous video"),
    (r"from (?:the )?(?:very )?(?:top|start|beginning)|start(?:ing)? (?:it )?over|all over again", "start it from the beginning"),
    (r"skip (?:(?:that|this|the|these|those) )?(?:ads?|advert\w*|commercials?)", "skip the ad"),
    (r"half ?way|middle|mid-?point", "go to the middle of the video"),
    (r"transcript|sub ?titles?|captions?|read (?:along|what (?:he|she|they)(?:['’]re| is| are)? say\w*)", "turn on subtitles"),
    (r"description|wrote about (?:it|the video)", "show the description"),
    (r"dms?|(?:direct|private|personal|new) messages?|(?:written|wrote|write) to me|messaged me|inbox|my (?:messages|chats)", r"messages?|inbox|chats?|direct"),
    (r"bell|alerts?|notifications?|news for me|anything (?:new|happen\w*)|happen\w* (?:with|on|to|in) my \w+", r"notifications?|alerts?|activity|updates"),
    (r"my (?:own )?(?:info\w*|details|data|profile|page|account)|about me", r"(?:my )?(?:profile|account)"),
    (r"subscriptions?|(?:am|['’]m) subscribed to|subscribed channels|channels (?:that )?i follow", r"(?:my )?(?:subscriptions|following)"),
    (r"(?:my|past|previous|earlier|old) (?:orders|purchases)|what i (?:ordered|bought)", r"(?:my |your )?(?:orders|purchases|order history)"),
    (r"contact|phone number|get in touch|reach (?:them|the (?:shop|store|people|team|company))|customer (?:service|support)", r"contact(?: us| page)?|customer (?:service|support)"),
    (r"(?:main|home|front|start|landing|very first) ?page|page (?:where|with) all the (?:videos|products|posts|things)[\w ]*", "go to the home page"),
    (r"repl(?:y|ies)|comments?|reviews?|what (?:other |the )?(?:people|others|buyers|readers|viewers|customers) (?:say|said|think|wrote|have (?:said|written))", "read the comments"),
    (r"(?:to|please|you|just) subscribe to (?:this|the|their|his|her)(?: \w+)? channel", "subscribe to this channel"),
    (r"(?:open|see|show|go to|take me to|details?|page)\b[^.;?]*(?:cheapest|(?:costs?|priced) (?:the )?(?:least|lowest)|lowest[- ]priced?)", "open the cheapest one"),
    (r"(?:put|add|save|keep|hold|stick|move|place)\b[^.;?]*(?:wish ?-?list|my list|for later)", "add it to the wishlist"),
    (r"(?:put|add|save|keep|hold|bookmark)\b[^.;?]*(?:my list|for later|to read|to watch)", "save this"),
    (r"web address|url|address of (?:this|the) (?:page|site|post|article)|link (?:of|to|for) (?:this|the) (?:page|article|site|post)", "copy the link of this page"),
    (r"cut off|(?:whole|full|entire|complete) (?:text|post|thing|message|story)|rest of (?:it|the (?:post|text))|all of (?:it|that post|the post)|half (?:of )?(?:the|it)|(?:only|just)[^.,;]* (?:few words|part of it)|expand", "see more"),
    (r"older|(?:from|posts) before|earlier (?:posts|ones)|further (?:back|down the list)|are there more|any more", "load more"),
    (r"(?:the )?(?:one|page) before(?: that| this)?", "previous page"),
    (r"popular(?:ity)?|(?:people|viewers) (?:have )?(?:watched|viewed)|most (?:views|viewed|watched)", "sort by popularity"),
    (r"best (?:rated|ratings?|reviews?|reviewed)|(?:top|highest)[- ](?:rated|ratings?|reviewed)|rated (?:best|highest)", "sort by rating"),
)
_SOME_THING = re.compile(r"\b(?:(?:i['’]?m |we['’]re )?(?:after|looking for|in the market for)|show me|find(?: me)?|i (?:need|want)(?: to see)?|do (?:they|you|we) (?:have|sell)|section [\w ]{0,20}for|got) (?:some |any )(?P<q>[a-z][\w-]+(?: (?!on|in|at|from|here|please|for|with|that|which|and|to|you|can|now)[a-z][\w-]+)?)", re.IGNORECASE)
_ABOUT_SOMETHING = re.compile(r"\b(?:something|anything|videos?|posts?|articles?|films?|clips?|stuff) (?:with|about|on) (?P<q>(?!the\b|it\b|this\b|that\b|my\b|here\b)[a-z][\w-]+(?: (?!maybe\b|perhaps\b|please\b|on\b|in\b|for\b|if\b|or\b)[\w-]+)?)", re.IGNORECASE)
_A_FACT = re.compile(r"\b(?:what (?:day|date|time|year|month)|(?:what|how much)(?:['’]s| is| was| does| did| do)\b[^.?!]*\b(?:price|cost|costs|fee|bill|total)|when (?:did|was|is|were|does|will)|who (?:wrote|built|made|is|was|are|were)|how (?:much|many|long|old|far|big|tall))\b", re.IGNORECASE)  # to be read somewhere, and nothing to press
_MINE = re.compile(r"\bmy\b|(?<!tell )(?<!give )(?<!show )(?<!let )\bme\b", re.IGNORECASE)
_SO_MANY = re.compile(r"\W*(?:(?:actually|okay|ok|no|well|so|and|but|sorry|wait|hm+)\W+)*(?:(?:we|i)(?:['’](?:d|ll)| will| would)? (?:(?:actually|really|only|just) )?(?:need|want|like|take)|make (?:it|that)|give me|let['’]?s (?:have|take|make it)) (?P<n>[2-9]|1\d)(?: of (?:them|these|those|it))?(?:,? (?:please|then|instead|actually))*\W*", re.IGNORECASE)
_DEAR = re.compile(r"\b(?:dearest|most (?:expensive|costly|dear)|priciest|costliest|(?:highest|biggest|high) price\w*|high(?:est)? to low(?:est)?|expensive (?:ones )?first|costs? (?:the )?most)\b", re.IGNORECASE)
_CHEAP = re.compile(r"\b(?:cheap\w*|least expensive|(?:lowest|low) price\w*|low(?:est)? to high(?:est)?|costs? (?:the )?least|less money|budget|affordable)\b", re.IGNORECASE)
_COLOURS = r"black|white|blue|red|green|yellow|orange|purple|violet|pink|brown|gr[ae]y|silver|gold(?:en)?|beige|cream|navy|teal|turquoise|copper"
_WISH_LIST = re.compile(r"\bwish ?-?list\b", re.IGNORECASE)
_THIS_ONE = re.compile(r"\bin (?:the colou?r )?(?!the\b|my\b|a\b|an\b|this\b|that\b|stock\b|there\b|here\b)(\w+)\b|\bthe (?!third\b|second\b|first\b|last\b|other\b|same\b|right\b|next\b)(\w+) (?:one|version|model|kind)\b", re.IGNORECASE)
_COUNTED = re.compile(r"\bthe (?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|\d+(?:st|nd|rd|th))\b", re.IGNORECASE)
_COUNTS = re.compile(r"\b(?:opening|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|top|bottom|next|one after|\d+(?:st|nd|rd|th)|the \d+|(?:number|no\.?|video|result|item|post|product|the(?! one\b)) (?:\d+|one|two|three|four|five|six|seven|eight|nine|ten))\b", re.IGNORECASE)  # "three lamps" is not "the third"

_POINTED = re.compile(r"(?:(?:double |right |left |single )?click|tap|press)(?: on| at)? (?:it|this|that)(?: (?:one|link|button|picture|image|photo|box|icon|thing|place))?(?: once| twice| again)?", re.IGNORECASE)
_CHATTY = re.compile(r"[,;:!?—–…]|\.\s| - |\b(?:i|i['’]?m|i['’]?d|i['’]?ve|i['’]?ll|we|you|me|my|can|could|would|just|okay|ok|please|so|but|because|this|that|these|those|it)\b", re.IGNORECASE)
NEVER_A_PAGE = ("later", "design", "start", "unclear", "sketch", "teach", "mark")  # work whose sentences are never about a page

FORM: dict[str, Any] = {
    "type": "object",
    "properties": {"wish": {"type": "string"}, "about_this_page": {"type": "boolean"}, "orders": {"type": "array", "items": {"type": "string"}}, "that_is_all": {"type": "boolean"}},
    "required": ["wish", "about_this_page", "orders", "that_is_all"],
}
PROMPT = """A person controls a web browser by voice. A page is open. Say which orders their sentence means there. Speech recognition may have got a word wrong. People talk around a thing, think aloud and give reasons: find the one thing they want, and say it first in wish, in a few words.

THE ORDERS. Use these words exactly and replace only what stands in < >:
search for <words>
open <name of a video, product, article or result, as on the page>
open the <first|second|third|last> <video|result|product|article>
open the <cheapest|most expensive|best rated|newest|oldest|longest|shortest|most viewed> one
which one is the <cheapest|best rated|newest|longest|shortest|most viewed|most liked> (only to be told; for "do not open it")
press <name of a button, link or option, exactly as in CONTROLS>
next page / previous page / page <number> / load more (for "are there more", "older ones") / go back / go back to the results / go to the home page / scroll down / scroll up / refresh the page
sort by <price low to high|newest|rating|...> / show only <filter>
close the pop-up / accept the cookies / reject the cookies
add it to the cart / add the <first|second|...> one to the cart / remove <name> from the cart / set the quantity to <number> / choose size <size> / choose colour <colour>
like this / dislike this / follow this / save this / save this to watch later / share this / like the <first|second|...> post / like <name>'s post / follow <name>
show the <comments|reviews|description> (to go there) / read the <comments|reviews> (to be told what people wrote) / see more (for a text that is cut off) / copy the link of this page (for its address, too)
answer
Only where a video is open: skip the ad / pause / resume / next video / previous video / go forward <n> seconds / go back <n> seconds / go to <m:ss> / start again from the beginning / faster / slower / set the speed to <1.5> / turn on captions / turn off captions / full screen / exit full screen / theater mode / set the quality to <720p>
volume up / volume down / mute

RULES
- "this" is only for the one thing that is open. In a list or a feed say which: "save the first post", "like Goat School's post".
- "answer" is for a question whose answer is written on this page. Nothing else then. If the answer is behind one of the CONTROLS (their messages, orders, account, contact, help), press that one. Their own things (profile, orders, messages, lists, news for them as notifications) are there too, and so is how to reach the people of the site (contact).
- What is asked about "it" or "this" is asked about this page, also if they call it a story, a thing, a clip or by a wrong title. The page is their only source: never answer it yourself.
- If a POP-UP or a COOKIE BANNER is open, a refusal ("no thanks", "I don't care about ...") is meant for it.
- A reason is not the wish: "wait, somebody is at the door" on a video means: pause.
- about_this_page is false if the sentence is for another program or site, is a message or a text to be written, a talk, or a question about the world. Then no orders.
- If they name a thing that is not to be seen, keep their own word for it ("like the lake post": like lake's post). Never take the first one instead.
- Only what was said. One order is mostly enough; more only if the sentence asks for more. Never buy, pay, send, post or delete unless the sentence says so.
- A complaint is an order too. On a video "I missed that" means: go back 15 seconds. "I can't hear it" means: volume up.
- "Bigger" on a video means: full screen. "Small again" means: exit full screen. "Jump over the first <n> minutes" means: go to <n>:00. "The last <n> minutes" begin so long before the end: of 9:30 the last two begin at 7:30.
- In a shop "I'll take the medium one" on the page of a product means: choose size medium. "I want two" means: set the quantity to 2.
- "Show me some boots", "I'm after boots", "do they have boots" means: search for boots. "The one after this" on a video means: next video. "The page with my details" is the profile or account in CONTROLS.
- "From the top", "the whole thing again" on a video means: start again from the beginning.
- "Too slow" is answered by faster, "too fast" by slower. A number they say is kept: "half as fast" is speed 0.5, "one and a half times" is 1.5. "Normal again" is speed 1.
- that_is_all is true if these orders do everything the sentence asks for. It is false if it is a longer task: filling in a form, booking, comparing pages, several things one after the other that you cannot name now.
- If no order fits and the sentence is about this page, give no orders."""


_CLAUSE = r"(?:^|[.;:!?,—–]|\b(?:and|then|so|or|(?:want|need|like|love|got|have)(?: you)? to|you to|also|please|just|you|now|gonna|let me|let['’]?s|me|i['’]?d|want|need)\b)\W*"
_WORK = {  # what is work by itself. Scrolling, opening and going somewhere is only the way to it
    "find": r"find|search|look for|look up|google|compare|collect", "tell": r"read|tell me|give me|show me|summari[sz]e|explain|check|how much|how many|what|which|when|where|who", "put": r"add|put|fill|write|type|enter|upload|attach|copy (?=.*\b(?:to|into|in)\b)",
    "keep": r"save|download|bookmark", "set": r"choose|select|pick|change|set|switch|turn|make", "send": r"send|reply|answer|post|submit|share|email", "do": r"run|fix|solve|correct|mend|calculate|translate"}
_BIG = re.compile(rf"{_CLAUSE}(?:buy|order|pay|purchase|book|reserve|rent|cancel|delete|return|apply|sign|log|register|reply|unsubscribe from (?:all|the (?:news|mail)))\b(?! (?:again|there|history))", re.IGNORECASE)
_MANY = re.compile(r"\b(?:each|every|all (?:of (?:them|these|the)|the|my|five|four|three|\d+)|one by one|both|until)\b", re.IGNORECASE)
_DETAILS = re.compile(r"\b[A-Z]{0,3} ?\d{4,}\b|\b\d{1,2}(?::\d\d)? ?[ap]m\b|\b\d{1,2}(?:st|nd|rd|th)? (?:january|february|march|april|may|june|july|august|september|october|november|december)\b|@", re.IGNORECASE)


_NOT_WANTED = re.compile(r"\b(?:do ?n['’]?t|don['’]?t|not|never|no|without|instead of|rather than)\b[^.;,:!?—–]*", re.IGNORECASE)  # "I don't want to sign up"


def _numbers(text: str) -> set[str]:
    """The numbers in it, in figures: "two thirty" and "2:30"."""
    return set(re.findall(r"\d+", onpage.in_figures(text))) | set(re.findall(r"\d+", text)) | {str(n) for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1) if re.search(rf"\b{w}\b", text, re.IGNORECASE)}


_HANDS_ON = re.compile(rf"{_CLAUSE}(?:fill|type|enter|write|upload|attach|post|publish|submit|send|run|fix|solve|correct|reply|answer (?:all|each|every|the questions?))\b(?! (?:me back|it back))", re.IGNORECASE)  # work with something of theirs: never made into one press on a guess


def work_in(text: str) -> set[str]:
    """What kinds of work this sentence asks for: "put milk in the basket and tell me the total" is two, and no single order does that."""
    return {kind for kind, verbs in _WORK.items() if re.search(rf"{_CLAUSE}(?:{verbs})\b", text, re.IGNORECASE)}


def a_longer_task(text: str, orders: Sequence[str]) -> bool:
    """Do these orders leave something out? Then the sentence is work for the task loop, which looks after every step and checks the end.
    The AI is not asked for this: it cut such sentences down to what was in its list, and once put "Delete account" into it."""
    text = re.sub(r"\bfind out\b", "know", text, flags=re.IGNORECASE)
    if orders and all(re.match(r"set (?:the )?quantity to \w+$", o, re.IGNORECASE) for o in orders) and re.search(r"\b(?:quantity|number|how many|count)\b", text, re.IGNORECASE) and not re.search(r"\b(?:pay|check ?out|place|book|send|apply)\b", text, re.IGNORECASE):
        return False  # "I need to buy three, so make sure the quantity says three": that much is done, and nothing is bought
    text = _NOT_WANTED.sub(" ", re.sub(r"(?<!\w)['‘“\"][^'’”\"]{4,}['’”\"]?", " ", text))  # what is only quoted is no order either
    if _BIG.search(text) or re.search(rf"{_CLAUSE}fill (?:in|out|up)\b", text, re.IGNORECASE) or re.search(r"\b(?:each|every|one by one|until)\b", text, re.IGNORECASE) and work_in(text):
        return True
    if len(orders) == 1 and (m := re.match(r"search (?:for )?(.+?)(?: here)?$", orders[0], re.IGNORECASE)) and work_in(text) <= {"find", "tell"} and not re.search(r"\b(?:tell|which|what|how|prices?|costs?|compare|read)\b", text, re.IGNORECASE):
        parts = [names.plain(p) for p in re.split(r"[.?!;]\s+", text) if work_in(p)]
        if len(parts) > 1 and all(any(w[:4] in p for w in names.plain(m[1]).split()) or i and re.search(r"\b(?:one|ones|some|it|them|something)\b", p) for i, p in enumerate(parts)):
            return False  # "Can you show me the lamps? I need to find some lamps": the same wish, said twice
    if any(m[0].lower() not in " ".join(orders).lower() for m in _DETAILS.finditer(text)) and not all(o.startswith("answer") for o in orders):
        return True
    if any(o.startswith("answer") for o in orders) and (_MANY.search(text) or work_in(text) - {"tell"}):
        return True
    players = all((order := onpage.read(o)) is not None and order.player for o in orders)
    return len(work_in(text)) > 1 and not players


def to_be_typed(text: str, o: Observation) -> bool:
    """"Where is my parcel, the number is SP 4471902": the page does not know that number yet, and there is an empty box for it."""
    given = [re.sub(r"\W", "", m[0]).lower() for m in re.finditer(r"\b(?:[A-Z]{1,4}[ -]?)?\d{5,}\b", text)]
    if not given or not any(e.editable and not e.password and not (e.value or "").strip() and onpage._inside(e, o) and not onpage.is_address(e, o) for e in o.elements):
        return False
    shown = re.sub(r"\W", "", " ".join([*(t for _, t in o.texts), *(e.name for e in o.elements)])).lower()
    return any(g not in shown for g in given)


def _a_place(name: str) -> str:
    """Only what leads somewhere, and nothing that does something."""
    return "" if onpage.OTHERS_SEE.search(name) or re.match(r"(?:save|search|menu|close|play|pause|next|previous|add|clear|submit|send)\b", name, re.IGNORECASE) else name


def _a_way_to(name: str, text: str) -> bool:
    """May this be pressed though the user did not name it? "Show me the bell thing" - "Notifications" leads somewhere, and that is all it
    does. What hands in, deletes, pays or signs must have been said, and then it is a task and no single press."""
    if onpage.OTHERS_SEE.search(name) or re.search(r"\b(?:submit|save|send|confirm|cancel|close account|continue|next|place|book|apply|accept|agree|empty|clear|reset|create|post|publish|upload|run)\b", name, re.IGNORECASE):
        said = {w[:5] for w in names.plain(text).split()}
        return all(w[:5] in said for w in names.plain(name).split() if len(w) > 3)
    return True


def meant_well(text: str) -> bool:
    """Is this said as people talk, and not as an order?"""
    text = re.sub(r"^\W*(?:(?:can|could|would|will) you )?(?:please )?|,? please\W*$", "", text.strip(" .!?"), flags=re.IGNORECASE)
    return len(text.split()) > 5 and bool(_CHATTY.search(re.sub(r"['‘“\"][^'’”\"]{4,}['’”\"]", "", text)))


class Meant(onsite.OnSite):
    """Mixed into the agent."""

    _means: tuple[str, tuple[str, ...]] = ("", ())  # the sentence, and the orders it stands for
    _here_but_how = ""  # a sentence that is about the page, and no order was found for it
    _simple_wish = False
    _told: tuple[bool, list[str]] | tuple[()] = ()  # was it about the page, and the orders the AI gave
    _no_answer = ""  # a sentence for which the AI was too slow
    _slow_at = -1000.0  # when the AI last gave no answer in time
    _thought_until = 0.0  # when the questions about this sentence must be over
    _asked_about = ""  # a sentence that the AI has looked at, and it is not about the page

    # ------------------------------------------------- the orders instead of it

    def _read_order(self, text: str) -> onpage.Order | None:
        if text.startswith("answer:"):
            return onpage.Order("ask", {"q": text[7:].strip()}, player=False)
        if text.startswith("press:"):
            return onpage.Order("press", {"names": [text[6:].strip()]}, player=False)
        if m := re.fullmatch(r"(like|dislike|follow|save): (.+)", text):
            return onpage.Order("mark", {"what": m[1], "on": True, "name": m[2]}, player=False)
        return super()._read_order(text)

    def is_for_page(self, task: str) -> bool:
        if task and task == self._means[0]:
            return task != self._not_for_page  # tried, and there was nothing: once more would be the same again, without end
        if not super().is_for_page(task):
            return False
        order = self._read_order(task)
        if order is not None and order.do == "search" and re.search(r"\b(?:find|look for|look up)\b", task, re.IGNORECASE) and self._thinks() and self._stands_here(str(order.args.get("q", ""))):
            return False
        if meant_well(task) and task != self._asked_about and taskbrain.talker(self.settings) is not None:  # one half of it sounds like an order; the whole may mean more
            if (name := onpage.named(task)) and name[1] and len(re.split(r"[.,;:!?—–]\s", task)) < 2:
                return True  # "play the video called ...": that is its name, however long
            return order is not None and order.do not in ("ask", "press", "search") and not (order.do == "sort" and len(str(order.args["by"]).split()) > 3) and not any(isinstance(v, str) and (len(v.split()) > 6 or re.search(r"[,;:!?—–…]", v)) for v in order.args.values())
        return True

    def _to_be_read(self, text: str) -> bool:
        """Is reading this page all that is needed? "Find the repair cost" is, if the page is about that."""
        return not a_longer_task(text, ["answer"]) or not _BIG.search(text) and not _MANY.search(text) and work_in(text) <= {"find", "tell"} and self._stands_here(text)

    def _stands_here(self, words: str) -> bool:
        """"Find the repair cost for the bridge" in an article about it: to be told, and not to be put into the search box."""
        wanted = {w[:4] for w in names.plain(words).split() if len(w) > 3 and w not in ("mentioned", "written", "this", "that", "here", "article", "page", "story")}
        try:
            o = self._observe()
        except (OSError, LookupError, ValueError, RuntimeError):
            return False
        there = {w[:4] for _, t in o.texts for w in names.plain(t).split()}
        return len(wanted) > 2 and len(wanted & there) * 5 >= len(wanted) * 3 and sum(len(t) > 80 for _, t in o.texts) > 1

    def _parts(self, task: str) -> list[str]:
        return list(self._means[1]) if task and task == self._means[0] else super()._parts(task)

    # --------------------------------------------------------------- when to ask

    def _said_in_passing(self, text: str, certain: bool = False) -> bool:
        """A page is open, and this sentence is none of the known orders. ``certain``: another way was tried, and it failed."""
        words = len(text.split())
        if not 1 < words <= 60 or text in (self._asked_about, self._means[0]) or self.mode != modes.DRIVE or product.ONLINE_AI:
            return False
        if _TO_SKY.search(text) or _BEGINS_ELSEWHERE.match(text) and not self._keeps_what_is_here(text) or taskbrain.talker(self.settings) is None:
            return False
        if not certain and self._plainly_said(text):
            return False
        try:
            o = self._look_once()
        except (OSError, LookupError, ValueError, RuntimeError):
            return False
        return browser(o) and bool(media._address(o)) and not (o.focused is not None and o.focused.editable and len(o.focused.value or "") > 60)

    def _keeps_what_is_here(self, text: str) -> bool:
        """"Remember the lemon rice for me", and a post about it is on the page with a button to save it."""
        m = re.fullmatch(r"\W*(?:please )?remember (?:the|this|that) ((?:[\w'’-]+ ?){1,4}?)(?: (?:one|post|video|recipe|article))?(?: for (?:me|later))*\W*", text, re.IGNORECASE)
        if not m:
            return False
        try:
            o = self._observe()
        except (OSError, LookupError, ValueError, RuntimeError):
            return False
        words = names.plain(m[1])
        return any(words in names.plain(t) for t in [*(t for _, t in o.texts), *(e.name for e in o.elements)]) and any(re.match(r"save\b|bookmark", e.name, re.IGNORECASE) for e in o.elements)

    def _plainly_said(self, text: str) -> bool:
        """An order that needs nobody to think about it: "open notepad", "volume up". A sentence with reasons, asides and halves is none,
        even if one half of it sounds like an order: then only that half would be done, and perhaps the wrong one."""
        if (told := instant.directed(text)) is not None and not (told.action == "play" and meant_well(text)):
            return True
        commands = instant.parse(text)
        if len(commands or ()) == 1 and commands and commands[0].action in ("click_here", "do_shown") and _POINTED.fullmatch(instant._clean(text)):
            return True  # "click it": what was shown a moment ago, or what the mouse points at
        if not commands or re.match(r"\W*(?:put on|turn|find)\b", text, re.IGNORECASE):
            return False
        if len(commands) == 1 and commands[0].action in ("delete_what", "clear_draft", "type") and (commands[0].action == "type" or self._just_typed()):
            return True  # "type ..." only types, whatever the words are; "remove that", and I typed something a moment ago
        bare = re.sub(r'"[^"]*"', "name", instant._clean(text))  # in quotes stands what something here is really called: "Maple (You)" is no talk with me
        if len(bare.split()) <= 8 and not _CHATTY.search(bare.strip(" .!?")):
            return True
        return len(bare.split()) <= 14 and all(self._whole(c, bare) for c in commands)

    def _just_typed(self) -> bool:
        last = self._typed
        return bool(last.text) and time.monotonic() - last.at < 2 * TYPED_AGAIN

    @staticmethod
    def _whole(command: instant.Command, text: str) -> bool:
        """Is this order complete as the rules read it, so that "please", "this" or a comma in the sentence change nothing?"""
        if command.action in ("press", "scroll") or command.action == "type_in" and re.search(r"\btype\b", text, re.IGNORECASE):
            return True  # "type" only types, and it was said where
        if command.action not in ("window", "close_app", "tab", "open_app", "open_profile", "switch_window", "click_nth"):
            return False
        name = re.sub(r"^(?:this|that|the|my) ", "", str(command.args.get("name") or command.args.get("title") or command.args.get("what") or ""), flags=re.IGNORECASE)
        if command.action == "close_app" and not name:
            return False  # "close this": the page may have a window of its own open
        return not _CHATTY.search(name)

    def _what_is_open(self, o: Observation) -> str:
        """The page in a few lines: enough to know what a sentence is about, and little enough for an answer in half a second."""
        title = re.sub(r" [-–—] (?:Personal|Profile \d+)? ?[-–—]? ?(?:Google Chrome|Microsoft\W+Edge|Mozilla Firefox|Brave)\W*$", "", o.window.title)
        number = next((m[1] for e in o.elements if e.selected and (m := re.fullmatch(r"(?:page )?(\d{1,3})", e.name.strip(), re.IGNORECASE))), "") or next((m[1] for _, t in o.texts if (m := re.search(r"\bpage (\d{1,3}) of \d", t, re.IGNORECASE))), "")
        lines = [f"PAGE: {title[:120]}   {re.sub(r'[?#].*', '', media._address(o))[:80]}" + (f"   (page {number} of the list)" if number else "")]
        if onpage.player(o):
            now = onpage.times(o)
            lines.append("A VIDEO IS OPEN" + (f", at {onpage.told(now[0])} of {onpage.told(now[1])}" if now else "") + (", an advertisement runs" if onpage.ad(o) else ""))
        if control := onpage.control(o, r"(?:reject|refuse|decline|deny|accept|allow|agree)\b.*(?:cookies?|all)\b|(?:reject|accept) all|only necessary"):
            lines.append(f"A COOKIE BANNER IS OPEN (with “{control.name[:40]}”)")
        if (shut := self._close_button(o)) is not None:
            near = [t.strip() for r, t in o.texts if abs(r.center[1] - shut.rect.center[1]) < 260 and abs(r.center[0] - shut.rect.center[0]) < 420 and len(t.strip()) > 3]
            lines.append("A POP-UP IS OPEN: " + " / ".join(near)[:160])
        listed = onsite.entries(o)
        if listed:
            lines.append("LIST: " + " | ".join(media.title(e)[:70] for e in listed[:14]))
        shown = {e.name for e in listed}
        named = list(dict.fromkeys(e.name[:40] for e in o.elements if e.name and e.name not in shown and e.kind in onpage._PRESSABLE and len(e.name) < 60 and onpage._inside(e, o)))
        known = {*named, *(media.title(e) for e in listed), *shown}
        words, room = [], 900
        for _, t in sorted(((r.top // 12, r.left), t.strip()) for r, t in o.texts if r.top < o.window_rect.bottom and r.bottom > o.window_rect.top):
            if len(t) > 2 and t not in known and t not in words and room > 0:
                words.append(t[:110])
                room -= len(words[-1]) + 3
        if words:
            lines.append("WORDS IN VIEW: " + " / ".join(words))
        lines.append("CONTROLS: " + " | ".join(named[:70]))
        if self._answers:
            lines.append(f"LAST DONE: {self._answers[-1][:120]}")
        return "\n".join(lines)

    def _orders_for(self, text: str, control: Control) -> tuple[str, ...]:
        """What this sentence means here. If the AI's answer leads nowhere, the everyday names of things are tried, and then it is asked once more and told why."""
        self._told = ()
        if (m := _THEIR_GOODS.search(text)) and not _BIG.search(text) and self._may_be_done(line := f"search for {m['q']} here"):  # "show me all the lamps you have"
            self._simple_wish = True
            return (line,)
        if (m := _SO_MANY.fullmatch(onpage.in_figures(text))) and self._may_be_done(line := f"set the quantity to {m['n']}"):  # "actually we need three", and the page asks how many
            self._simple_wish = True
            return (line,)
        first = self._asked_once(text, control)
        if self._no_answer == text and len(text.split()) <= 30 and not a_longer_task(text, [""]) and not _HANDS_ON.search(text):  # the service is slow: what can be told without it is done
            o = self._observe()
            if not to_be_typed(text, o) and (found := self._everyday(text, o, True) or (f"answer: {text}" if _ASKS.search(text) and _A_TEXT.search(text) else "")):
                self._no_answer = ""
                return (found,)
        if first and not first[0].startswith("answer:") or self._no_answer == text or not self._told or any(x.lower().startswith("answer") for x in self._told[1]):
            return first
        about, given = self._told
        o = self._look_once()
        if a_longer_task(text, [""]) or _HANDS_ON.search(text) or len(text.split()) > 40 or to_be_typed(text, o):
            return first
        if everyday := self._everyday(text, o, about):
            self._simple_wish = True
            return (everyday,)
        if not about or not given:
            return first
        if self._thought_until - time.monotonic() < 1.5:
            return first
        second = self._asked_once(text, control, f"\n(You answered: {' / '.join(given)[:200]}. That was not said in the sentence, or this page does not have it. Choose again: another order from the list, or answer if they want to be told something.)")
        return second if second and (not second[0].startswith("answer:") or not first) else first

    def _everyday(self, text: str, o: Observation, about: bool) -> str:
        """"Is there a new DM?" - "Messages". "I'm after some lamps" - search for lamps. Only what this page has."""
        told = _NOT_WANTED.sub(" ", text)
        if about and _AWAY_WITH.search(text):
            if re.search(r"\bcookies?\b", text, re.IGNORECASE) and self._may_be_done("reject the cookies"):
                return "reject the cookies"
            if _OFFER.search(text) and self._may_be_done("close the pop-up"):
                return "close the pop-up"
        if about and re.search(r"\b(?:only|just|nothing but)\b", told, re.IGNORECASE):
            ticks = {e.name.strip() for e in o.elements if e.kind == "checkbox" and len(e.name.strip()) > 2 and names.plain(e.name) and f" {names.plain(e.name)} " in f" {names.plain(told)} "}
            if len(ticks) == 1 and self._may_be_done(line := f"show only {ticks.pop()}"):
                return line  # "I only like the Maple Leaf ones"
        for words, order in _EVERYDAY:
            if not re.search(rf"\b(?:{words})\b", told, re.IGNORECASE):
                continue
            if order[0].isalpha() and " " in order and "?" not in order:
                order = self._in_their_words(order, text, o) if "cheapest" in order else order
                if about and self._may_be_done(order) and not (order.startswith("sort") and not onpage.control(o, r"(?:sort|order|filters?|popular|rating|relevance|featured)\b") and not self._sorts(o)):
                    return order
            elif (about or re.search(r"\b(?:this|here|my|its|their|page|shop|store|site)\b", text, re.IGNORECASE)) and (there := next((e.name for e in o.elements if e.kind in ("link", "button", "tab", "menuitem") and onpage._inside(e, o) and re.fullmatch(rf"\W*(?:{order})\W*(?:\(?\d+\)?)?", e.name.strip(), re.IGNORECASE)), "")):
                return f"press: {there}"
        if (m := re.search(r"\bquantity\b[^.;?!]{0,30}?\b([1-9]\d?)\b", onpage.in_figures(told), re.IGNORECASE)) and about and not _ASKS.search(text) and self._may_be_done(line := f"set the quantity to {m[1]}"):
            return line
        if (m := re.search(r"\b(\d(?:\.\d)?) ?stars?\b", onpage.in_figures(told), re.IGNORECASE)) and about and self._may_be_done(line := f"show only {m[1]} stars and up"):
            return line
        if (m := _SOME_THING.search(told) or _ABOUT_SOMETHING.search(told) if not _ASKS.search(text) else _SOME_THING.search(told)) and about and onpage.search_box(o) is not None and self._may_be_done(line := f"search for {m['q']} here"):
            return line
        return ""

    @staticmethod
    def _sorts(o: Observation) -> bool:
        return any(e.kind == "combobox" and re.search(r"\b(?:sort|order|relevance|featured|popular|newest)\b", f"{e.name} {e.near or ''} {e.value or ''}", re.IGNORECASE) for e in o.elements)

    def _asked_once(self, text: str, control: Control, note: str = "") -> tuple[str, ...]:
        """The orders it stands for on this page; none if it is about something else, or if the AI does not answer in time."""
        self._asked_about = text
        others = [t for t in getattr(self, "also_heard", ()) if names.plain(t) != names.plain(text)][:2]
        mind = taskbrain.talker(self.settings)
        if mind is None:
            return ()
        if service := providers.PROVIDERS.get(mind.service):
            mind.prefers = service.listens
        mind.hedge = SOONER
        self.host.status("Working out what you mean here…")
        o = self._look_once()
        ends = time.monotonic() + (FEW_WORDS if len(text.split()) < 5 else LONGEST)
        ends = min(ends, self._thought_until) if note else ends
        self._thought_until = ends if not note else self._thought_until
        try:
            with control.wondering():
                answer: Mapping[str, Any] = mind.decide([{"role": "system", "content": PROMPT}, {"role": "user", "content": f"<page>\n{self._what_is_open(o)}\n</page>\n\nSENTENCE: {text}" + (f"\n(Another recogniser heard: {' / '.join(others)})" if others else "") + note}],
                                                    FORM, lambda: control.stopped or time.monotonic() > ends, 160)
        except taskbrain.KeyRefused:
            return ()  # as if there was no online AI
        except (groq.GroqError, OSError, RuntimeError):
            control.checkpoint()
            self._no_answer, self._slow_at = text, time.monotonic()
            return ()
        given = answer.get("orders") or []
        self._told = bool(answer.get("about_this_page")), [str(x) for x in given[:6]] if isinstance(given, list) else []
        fact = bool(_A_FACT.search(text)) and not _MINE.search(text)
        asks = bool(_ASKS.search(text)) and not _A_REQUEST.match(text) and (fact or not _ASKED_TO_DO.search(text))
        done = bool(answer.get("that_is_all")) or bool(given) and answer.get("about_this_page") is True and work_in(text) <= {"find", "tell"} and not _HANDS_ON.search(text) and not a_longer_task(text, [str(x) for x in given] if isinstance(given, list) else [""])
        if not answer.get("about_this_page") and isinstance(given, list) and (way := next((n for x in given if (n := re.sub(r"^press ", "", str(x)).strip()) and any(e.name.strip() == n and e.kind in ("link", "tab", "menuitem") for e in o.elements)), "")
                                                                                          or not given and re.search(r"\b(?:this|these|here|my)\b", text, re.IGNORECASE) and self._names_a_control(text, o)):  # fmt: skip
            answer = {**answer, "about_this_page": True, "that_is_all": True, "orders": [f"press {way}"]}  # it named a way that is on this page, whatever it thinks of the sentence
            given = answer["orders"]
        self._here_but_how = text if answer.get("about_this_page") else ""
        self._simple_wish = bool(done and given)  # then the long way with many clicks is not worth a try
        if not answer.get("about_this_page"):  # small talk knows nothing of an article, and would make something up
            return (f"answer: {text}",) if asks and _A_TEXT.search(text) and self._to_be_read(text) and not to_be_typed(text, o) else ()
        if not done and not asks or not isinstance(given, list):
            return ()
        fits: list[str] = []
        wish = " ".join(str(answer.get("wish") or "").split()).strip(" .!")
        lines = [re.sub(r"[<>]", "", " ".join(str(x).split())).strip(" .") for x in given[:4]]
        if m := re.search(r"\b(\d{3,4}) ?p\b", onpage.in_figures(text), re.IGNORECASE):
            lines = [re.sub(r"^(set the quality to ).*", rf"\g<1>{m[1]}p", x, flags=re.IGNORECASE) for x in lines]  # their number, and not the one in my list
        lines = [x for i, x in enumerate(lines) if not re.search(r"<(?:words?|names?|number|n|x|q|text|colou?r|filter|page|size)>", str(given[i]))]  # "search for <words>" is my own list, not filled in
        lines = [x.split(" / ")[0] if " / " in x and onpage.read(x.split(" / ")[0]) else x for x in lines if x and "|" not in x and done]  # "a | b" is my own list and no choice
        plainly = lines
        lines = list(dict.fromkeys(self._in_their_words(x, text, o) for x in lines))
        nearer = bool(lines) and lines[0] not in plainly  # "like this" is now "like Goat School", as they said
        if not _COUNTS.search(text):
            lines = [re.sub(r"\bthe (?:first|second|third|last) one\b", "it", x, flags=re.IGNORECASE) if re.match(r"(?:add|save|put)\b", x, re.IGNORECASE) else x for x in lines]  # nobody counted: it is the one that is open
        if len(lines) == 1 and re.match(r"press\b", lines[0], re.IGNORECASE) and fact and not {w[:5] for w in names.plain(lines[0]).split()[1:]} & {w[:5] for w in names.plain(text).split()}:
            lines = [f"answer: {text}"]  # "What day did this come out?" - "press Messages"
        if any(x.lower().startswith("answer") for x in lines) and re.search(r"\b(?:transcript|sub ?titles?|captions?)\b", text, re.IGNORECASE) and self._may_be_done("turn on subtitles"):
            lines = ["turn on subtitles"]  # what is said in a video stands nowhere on the page before
        if lines and lines[0].lower().startswith("answer") and re.search(r"\bdescription\b", text, re.IGNORECASE) and self._may_be_done("show the description"):
            lines = ["show the description"]  # it is behind that, and cannot be read before
        picked = [x for x in lines if not re.match(r"(?:press|answer|search)\b", x, re.IGNORECASE)]
        if len(lines) < 2 and done and self._is_an_order(wish) and self._was_said(wish, text) and not (lines and lines[0].lower().startswith("answer")):
            same = (a := onpage.read(lines[0]) if lines else None) is not None and (b := onpage.read(wish)) is not None and a.do == b.do == "sort" and self._was_said(lines[0], text)
            exact = bool(lines) and bool(_numbers(lines[0]) & _numbers(text)) and not _numbers(wish) and self._was_said(lines[0], text)  # "1.5 times faster" is more than "faster"
            only_a_name = (onpage.read(wish) or onsite.read(wish)) is None and bool(lines) and (known := onpage.read(lines[0]) or onsite.read(lines[0])) is not None and known.do != "press" and bool(known.args) and self._was_said(lines[0], text)  # "pick the M one" - "choose size M"
            lines = lines if same or exact or nearer or only_a_name else [wish]  # its own words for the wish are right more often than the order it picks: "save the first post" - "save this"
        if len(lines) == 1 and (m := re.fullmatch(r"press:? (?:the )?(.+)", lines[0], re.IGNORECASE)) and not set(names.plain(m[1]).split()) & set(names.plain(text).split()):
            what = names.plain(re.sub(r"^\W*(?:select|choose|pick|take|set|press|click|make it|i want)\b(?: the)?", "", wish, flags=re.IGNORECASE))  # "blue, please" - "press Colour"
            if what and len(what.split()) < 4 and set(what.split()) <= set(names.plain(text).split()):
                lines = [f"choose {m[1].lower()} {what}"] if self._may_be_done(f"choose {m[1].lower()} {what}") else lines
        if onpage.player(o) and len(lines) == 1 and (m := re.match(r"press:? (?:the )?(like|dislike|follow|subscribe|save)\b(?! .*\bcomments?\b)", lines[0], re.IGNORECASE)) and re.search(rf"\b{m[1]}", text, re.IGNORECASE):
            lines = [f"{'follow' if m[1].lower() == 'subscribe' else m[1].lower()} this video"]
        if _WISH_LIST.search(text) and any(re.match(r"(?:save|add|press|keep)\b", x, re.IGNORECASE) for x in lines) and not _COUNTED.search(" ".join(lines)):
            lines = ["add it to the wishlist"]
        for i, x in enumerate(lines):  # "the blue one" and "press Colour": pressing it would only open the choice
            if (m := re.fullmatch(r"press:? (?:the )?(.+)", x, re.IGNORECASE)) and any(e.kind == "combobox" and e.name.strip().lower() == m[1].lower() for e in o.elements) and (which := _THIS_ONE.search(text)):
                lines[i] = f"choose {m[1].lower()} {next(w for w in which.groups() if w)}"
        if any(re.match(r"press\b", x, re.IGNORECASE) and not (self._was_said(x, text) and self._leads_there(x, text, o)) for x in lines) or a_longer_task(text, lines or [""]):
            self._simple_wish = False
            return (f"answer: {text}",) if asks and self._to_be_read(text) and not to_be_typed(text, o) else ()
        for line in lines:
            if line.lower().startswith("answer"):
                if not _A_QUESTION.search(text):
                    continue
                line = f"answer: {text}"
            elif not self._was_said(line, text):
                continue
            elif m := re.fullmatch(r"press:? (?:the )?(.+?)(?: button| link)?", line, re.IGNORECASE):
                line = f"press: {m[1]}"
                if (own := re.sub(r"^subscribe\b", "follow", m[1].split()[0].lower())) in ("like", "dislike", "follow", "save") and onpage.player(o):
                    line = f"{own} this video"
            elif (m := re.fullmatch(r"(like|dislike|follow|save) (?:the )?(.+?)(?: one)?(?:['’]s)?(?: (?:post|video|one|page|channel|photo|item))?", line, re.IGNORECASE)) and not _COUNTED.search(line) and m[2].lower().split()[0] not in ("this", "it", "that"):
                line = f"{m[1].lower()}: {onsite.whose(m[2])}"
            line = self._as_the_rules_say(line, text, o)
            if fits:
                fits.append(line)  # that is for the page as it will be then
                continue
            until = time.monotonic() + 2.5
            while not fits:  # the page may still be loading
                fits += next(([x] for x in self._ways_to_say(line) if self._may_be_done(x)), [])
                if fits or time.monotonic() > until:
                    break
                control.sleep(0.4)
        lines = list(dict.fromkeys(lines))
        if not fits and lines and re.match(r"(?:open|go to|show)\b", lines[0], re.IGNORECASE) and self._was_said(lines[0], text) and (there := self._names_a_control(lines[0], o)) and self._may_be_done(f"press: {there}"):
            fits = [f"press: {there}"]  # "open the contact page", and there is "Contact us"
        if not fits and len(picked) == 1 and picked != lines and self._was_said(picked[0], text):  # its own words led nowhere; then the order it picked
            fits = [x for x in (self._as_the_rules_say(picked[0], text, o),) if self._may_be_done(x)]
        if not fits and _TO_BE_THERE.match(wish) and not a_longer_task(text, ["open"]) and (there := self._names_a_control(wish, o)) and self._may_be_done(f"press: {there}"):
            fits = [f"press: {there}"]  # "can you pull up my earlier orders?", and there is "My orders"
        if not fits and asks and self._to_be_read(text):  # about this page, and a question: its text is read, and nobody makes something up
            fits = [f"answer: {text}"]
        elif not fits and (done or len(work_in(text)) < 2) and (there := self._names_a_control(wish, o)):
            verb = next((v for v, words in (("follow", r"follow|subscribe"), ("like", r"like|heart"), ("save", r"save|keep|bookmark")) if re.search(rf"\b(?:{words})\b", wish, re.IGNORECASE) and self._was_said(f"press {v}", text)), "")
            fits = [x for x in (() if verb and re.match(verb, there, re.IGNORECASE) else (f"{verb}: {there}",) if verb else (f"press: {there}",)) if (verb or _TO_BE_THERE.match(wish) or len(wish.split()) < 4) and self._may_be_done(x)]  # "order three of these" is not "My orders"
        if fits and all(x.startswith("answer:") for x in fits) and to_be_typed(text, o):
            self._simple_wish, self._here_but_how = False, ""
            return ()
        return tuple(fits)

    @staticmethod
    def _is_an_order(wish: str) -> bool:
        """Do the rules read it for sure? A name that is only pressed because it might stand somewhere does not count."""
        order = onpage.read(wish) or onsite.read(wish)
        if order is None and (name := onpage.named(wish)) and name[1]:
            return True  # "play the video called ..."
        return order is not None and order.do not in ("ask", "search", "ad")

    @staticmethod
    def _in_their_words(line: str, text: str, o: Observation) -> str:
        """The order as they said it: which post, how many, how many stars. The AI knows what is wanted, and is careless with these."""
        said = onpage.in_figures(text)
        if re.match(r"(?:open|which one is) the (?:cheapest|best rated|newest|most viewed)", line, re.IGNORECASE) and re.search(r"\b(?:(?:at|to|on) (?:the )?(?:very )?top|come first|(?:show|list|put)\w*(?: \w+){0,4} first|first in (?:the|this) list)\b", text, re.IGNORECASE):
            return "sort by " + ("price low to high" if "cheap" in line.lower() else "rating" if "best" in line.lower() else "newest" if "new" in line.lower() else "view count")
        if re.match(r"(?:go )?back\b|previous page", line, re.IGNORECASE):
            if m := re.search(r"\bpage (\d+)\b", said, re.IGNORECASE):
                return f"page {m[1]}" if len(set(re.findall(r"\bpage (\d+)\b", said, re.IGNORECASE))) == 1 else line
            if re.search(r"\b(?:main|home|front|start|landing) ?page\b", text, re.IGNORECASE):
                return "go to the home page"  # "back to the main page" is more than one step back
        if (m := re.fullmatch(r"(?:go to|press:?|open)(?: the| my)? (.+?)(?: page| tab)?", line, re.IGNORECASE)) and any(names.plain(e.name) == names.plain(m[1]) for e in o.elements) and names.plain(m[1]) not in names.plain(text):
            other = min((x.start() for words, order in _EVERYDAY if "?" in order and re.fullmatch(order, m[1], re.IGNORECASE) and (x := re.search(rf"\b(?:{words})\b", text, re.IGNORECASE))), default=len(text))
            named = {e.name.strip() for e in o.elements if e.kind in ("link", "tab", "button", "menuitem") and len(bare := names.plain(re.sub(r"[\d()]", " ", e.name))) > 4 and bare == _a_place(bare) and f" {bare} " in f" {names.plain(text)} "}
            if len(named) == 1 and text.lower().find(next(iter(named)).lower().split(" (")[0]) < other:  # what they name first is where they want to go
                return f"press {named.pop()}"  # "the notifications on my account" - "Profile", and "Notifications" stands there
        if re.match(r"open the (?:cheapest|best rated|newest)", line, re.IGNORECASE) and re.match(r"\W*(?:(?:please|just|now|and|so|hey)\W+)*(?:tell me|let me know|which|what)\b", text, re.IGNORECASE) and not re.search(r"\b(?:open|take me|go to|bring me|show me|click)\b", text, re.IGNORECASE):
            return "which one is" + line[4:]  # to be told, and nothing is opened
        if re.match(r"sort\b.*\bprice", line, re.IGNORECASE) and bool(_DEAR.search(text)) != bool(_CHEAP.search(text)):
            return "sort by price high to low" if _DEAR.search(text) else "sort by price low to high"  # which end comes first is never left to the AI
        if re.fullmatch(r"scroll down", line, re.IGNORECASE) and (m := re.search(r"\b(comments|replies|reviews)\b", text, re.IGNORECASE)):
            return f"{'read' if re.search(r'read|say|said|think', text, re.IGNORECASE) else 'show'} the {'reviews' if m[1].lower() == 'reviews' else 'comments'}"
        if m := re.search(r"\b(\d(?:\.\d)?) ?stars?\b", line, re.IGNORECASE):
            return f"show only {m[1]} stars and up" if re.match(r"(?:search|press|open|show|filter|select|choose|sort|click)\b", line, re.IGNORECASE) else line
        if re.match(r"filter (?:for |by )?(?=\w)", line, re.IGNORECASE):
            return re.sub(r"^filter (?:for |by )?", "show only ", line, flags=re.IGNORECASE)
        if re.fullmatch(r"(?:press:? )?(?:the )?(?:see|read|show) more(?: button| link)?", line, re.IGNORECASE):
            return "see more"
        if re.search(r"\b(?:to|in|into) (?:the |my )?(?:cart|basket|bag)$", line, re.IGNORECASE) and not _COUNTS.search(text) and (m := re.search(r"\b([2-9]|1\d)\b(?! ?(?:st|nd|rd|th|stars?|minutes?|days?|years?|%|cm|percent)\b)(?![.,:]\d)", said, re.IGNORECASE)):
            if not re.search(r"\b(?:cart|basket|bag|trolley|add|put|buy|order|take|get|have|purchase)\b", text, re.IGNORECASE):
                return f"set the quantity to {m[1]}"  # "actually we need three": how many, and nothing goes anywhere yet
            return f"add {m[1]} of these to the cart"
        if (m := re.fullmatch(r"(like|save|follow|dislike) (?:this|it|that|the (?:page|post))(?: to watch later)?", line, re.IGNORECASE)) and not onpage.player(o):
            if _OPENING.search(text):
                return f"{m[1]} the first post"
            listed = [n for n in dict.fromkeys(e.name.strip() for e in o.elements if e.kind == "link" and onpage._inside(e, o)) if 1 < len(names.plain(n).split()) < 6 and names.plain(n) in names.plain(text)]
            if not listed and (who := re.search(r"\b(?:the|that) ((?:[A-Z][\w&'’-]+ ?){2,4}?)(?:['’]s)? ?(?:one|post|photo|picture|story|video)\b", text)):
                listed = [who[1].strip()]  # further down, and not in view yet
            if len(listed) == 1:
                return f"{m[1]} {listed[0]}"
        if (m := re.fullmatch(r"(?:press|select|choose)\b.*", line, re.IGNORECASE)) and (c := re.findall(rf"\b(?:{_COLOURS})\b", _NOT_WANTED.sub(" ", text), re.IGNORECASE)) and not re.search(rf"\b{c[-1]}\b", line, re.IGNORECASE) and any(e.kind in ("combobox", "radio") and re.search(r"\bcolou?r\b", f"{e.name} {e.near or ''}", re.IGNORECASE) for e in o.elements):
            return f"choose colour {c[-1]}"
        return line

    @staticmethod
    def _was_said(line: str, text: str) -> bool:
        """The AI may not add what others see, what costs money, a number or a place in a list, if nothing in the sentence speaks of it."""
        if re.fullmatch(r"go to (?:0?0:)?0?0:00", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:begin\w*|start|zero|scratch|over|again)\b", text, re.IGNORECASE)) and not re.search(r"\bpage\b", text, re.IGNORECASE)
        if _COUNTED.search(line) and not _COUNTS.search(text):
            return False  # "the goat one" is not "the second post"
        if re.match(r"(?:go (?:back|forward|to)|set the (?:quality|quantity)|page|open page) .*\d", line, re.IGNORECASE) and not _numbers(line) - {"00", "0"} <= _numbers(text) | ({"15", "10"} if re.search(r"\b(?:bit|little|moment|missed|again|once more|repeat|catch|caught|hear|heard|too far|wait|what did)\b", text, re.IGNORECASE) else set()):
            return bool(re.search(r"\b(?:minutes?|seconds?)\b", text, re.IGNORECASE)) and line.lower().startswith("go to")  # "the last two minutes" had to be worked out
        if m := re.match(r"(?:show only|only show|sort|order) (?:by )?(.+)", line, re.IGNORECASE):
            by = m[1].lower()
            if re.match(r"show only|only show", line, re.IGNORECASE):
                asked_for = {w for w in names.plain(by).split() if w not in ("stars", "star", "and", "up", "or", "more", "the", "ones", "only", "above")}
                heard = {w[:5] for w in names.plain(onpage.in_figures(text)).split()} | _numbers(text)
                return not asked_for or sum(w[:5] in heard for w in asked_for) * 2 > len(asked_for)
            for kind, words in (("rat|star|review", r"rat(?:ed|ing)\w*|stars?|best|reviews?|reviewed|top|lik(?:ed?|es)|lov\w+|recommend\w*|good|quality|scor\w*"), ("price|cheap|expens", r"price\w*|pric(?:ey|iest)|cheap\w*|expens\w*|cost\w*|dear\w*|money|afford\w*|budget|low\w*|high\w*"), ("new|date|recent|latest", r"new\w*|late\w*|recent\w*|dates?|old\w*|fresh\w*|today|just")):
                if re.search(kind, by):
                    return bool(re.search(rf"\b(?:{words})\b", text, re.IGNORECASE))
            return True
        for _, words in _DEEDS:
            if re.match(rf"(?:press:? |click |tap )?(?:the )?(?:{words})\b", line, re.IGNORECASE):
                if _NO_DEED.search(text) and not re.search(rf"\b(?:{words})\b", _NO_DEED.sub(" ", text), re.IGNORECASE):
                    return False  # a question about likes is no like
                if _TO_BE_TOLD.match(text) and not re.search(rf"(?:\b(?:and|then|please|you|to|also|just)|[,;.!?—–])\W+(?:(?:please|also|just|then|you|give (?:it|this|that|them|him|her)(?: a)?|(?:press|click|tap|hit)(?: on)?(?: the)?) )*(?:{words})\b(?! (?:total|count|number|button count)s?\b)", text, re.IGNORECASE):
                    return False  # "tell me the post with the highest like total": who wants to be told something wants nothing pressed that others see
                break
        if re.fullmatch(r"scroll down", line, re.IGNORECASE) and re.search(r"\b(?:older|(?:very|at the) end|bottom already)\b", text, re.IGNORECASE):
            return False  # there is nothing further down: more has to be loaded
        if re.match(r"close (?:the )?pop", line, re.IGNORECASE) and re.search(r"\bcookies?\b", text, re.IGNORECASE) and not _OFFER.search(text) and not re.search(r"\b(?:both|everything|all (?:of )?(?:this|these|that)|window)\b", text, re.IGNORECASE):
            return False
        if re.search(r"\bfull ?-?screen\b", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:full\w*|screen|monitor|display|big\w*|large\w*|fill\w*|whole|entire|maximi\w+|theat\w+|cinema|expand|small\w*|window|normal|shrink|exit|leave|tiny)\b", text, re.IGNORECASE))
        if re.match(r"(?:press:? )?(?:save|bookmark|watch later|add .*\blist$)", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:sav\w+|keep\w*|later|lists?|wish\w*|bookmark\w*|favou?rites?|remember|forget|hold|store|collection|aside|tomorrow|tonight|again)\b", text, re.IGNORECASE))
        if re.fullmatch(r"see more", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:cut|whole|full\w*|entire|complete|rest|more|all of|half|part|expand|unfold|open up|few words|continue\w*|ends?|everything)\b", text, re.IGNORECASE))
        if re.fullmatch(r"scroll up", line, re.IGNORECASE) and re.search(r"\b(?:older|(?:from|posts) before|earlier)\b", text, re.IGNORECASE):
            return False  # older posts are further down
        if re.search(r"\b(?:my )?(?:profile|account)$", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:my|me|mine|i|accounts?|profiles?)\b", text, re.IGNORECASE)) and not re.search(r"\b(?:writer|author|by-?line|reporter|dms?|messages?)\b", text, re.IGNORECASE)
        if re.search(r"\bthe (?:comments|reviews)$", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:comments?|reviews?|people|folks|others?|everyone|everybody|anyone|anybody|viewers?|readers?|buyers?|customers?|users?|they (?:say|think|said|wrote)|(?:below|under(?:neath)?) (?:it|this|the \w+)|wrote|writing|say\w*|think\w*|opinions?|feedback|reactions?)\b", re.sub(r"\b(?:it|this|that|article|page|story|piece|report|post) (?:says?|said|mentions?)(?: anything| something)?\b|\bsay (?:who|what|when|where|how|if|whether)\b", " ", text, flags=re.IGNORECASE), re.IGNORECASE))
        if re.match(r"(?:re)?start (?:it |this )?(?:again|over|from)", line, re.IGNORECASE):
            if re.search(r"\b(?:seconds?|minutes?|a (?:bit|little|moment)|that (?:part|bit))\b", text, re.IGNORECASE):
                return bool(re.search(r"\b(?:beginning|start|very top|scratch|over)\b", text, re.IGNORECASE))  # "back ten seconds and watch that part again" is no new start
            return bool(re.search(r"\b(?:begin\w*|start\w* (?:it |this |the \w+ )?(?:over|again|from)|restart|again|top|whole|scratch|first|over|once more)\b", text, re.IGNORECASE))
        if re.search(r"\bhome(?: page)?$", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:home(?:page)?|(?:main|front|start|landing|first) page|where (?:i|we) (?:first |just )?(?:started|began|opened|came from|were at first)|the (?:very )?(?:start|beginning))\b", text, re.IGNORECASE))
        if m := re.fullmatch(r"search (?:for )?(.+)", line, re.IGNORECASE):
            told_of = {w for w in names.plain(m[1]).split() if not re.fullmatch(r"cheapest|best|most|least|lowest|highest|newest|latest|longest|shortest|first|last|rated|viewed|one|the|here|page", w)}
            if told_of != set(names.plain(m[1]).split()) and re.search(r"\b(?:cheapest|most|best|least|lowest|highest|newest|longest|shortest)\b", m[1], re.IGNORECASE) and not re.search(r"\bsearch\b", text, re.IGNORECASE):
                return False  # "the cheapest lamp" is found by comparing
            return 2 * len({w[:4] for w in told_of} & {w[:4] for w in names.plain(text).split()}) >= len({w[:4] for w in told_of}) > 0  # "₹199" was only read on the page, and "cheapest" is nothing to search for
        if re.fullmatch(r"(?:previous page|go back(?: to the results)?)", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:back|previous|before|last|return|earlier|again|was|too far|list|results)\b", text, re.IGNORECASE))
        if re.match(r"skip (?:the |this )?ad", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:ads?|advert\w*|commercial|skip|sponsor\w*|promo\w*)\b", text, re.IGNORECASE))
        if re.match(r"share\b", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:shar\w*|send|pass|link|forward|show (?:it|this) to)\b", text, re.IGNORECASE))
        if re.match(r"(?:accept|refuse|reject|close|dismiss)\b", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:accept|agree|allow|refuse|reject|den(?:y|ied)|declin\w*|cookies?|clos\w*|dismiss|pop[- ]?up|banner|box|window|ad|away|rid|off|out|no|not|don['’]?t|stop|gone|remove|hide|thing|in the way|x)\b", text, re.IGNORECASE))
        if m := re.fullmatch(r"choose (?:the )?\w+ (.+)", line, re.IGNORECASE):
            return names.plain(m[1]) in names.plain(text) or names.likeness(names.plain(m[1]), names.plain(text)) > 0.8 or bool(set(names.plain(m[1]).split()) & set(names.plain(text).split()))
        if m := re.fullmatch(r"press:? (.+)", line, re.IGNORECASE):
            return _a_way_to(m[1], text) and not re.search(rf"\b(?:put|add)\b.+\b(?:to|in|into|on) (?:the |my )?{re.escape(names.plain(re.sub(r'[(\d)]', '', m[1])))}\b", text, re.IGNORECASE)  # "add it to the cart" is not "Cart"
        if (m := re.fullmatch(r"go (?:back|forward) (\d+) seconds?", line, re.IGNORECASE)) and not int(m[1]):
            return False
        if re.search(r"\b(?:to|in|into) (?:the |my )?(?:cart|basket|bag)\b", line, re.IGNORECASE):
            return bool(re.search(r"\b(?:cart|basket|bag|trolley|buy|order|take|have|get|want|need|purchase|put|add)\b", text, re.IGNORECASE)) and not re.search(r"\b(?:wish ?list|favou?rites|no checkout|not (?:buying|today))\b", text, re.IGNORECASE)
        return True

    @staticmethod
    def _leads_there(line: str, text: str, o: Observation) -> bool:
        """What was not said by its name may only be a way to somewhere. "Maple Leaf" as a tick in a filter is a choice, and nobody made it."""
        name = names.plain(re.sub(r"^press:? (?:the )?", "", line, flags=re.IGNORECASE))
        if {w[:5] for w in name.split() if len(w) > 2} & {w[:5] for w in names.plain(text).split()}:
            return True
        return not any(names.plain(e.name) == name and e.kind in ("checkbox", "radio", "listitem", "edit") for e in o.elements)

    @staticmethod
    def _ways_to_say(line: str) -> list[str]:
        """"Open Contact us" may be a product, a video further down, or a link."""
        if re.match(r"(?:reject|refuse) (?:the )?(?:cookies|all)", line, re.IGNORECASE):
            return [line, "close the pop-up"]  # the banner is gone already, and the offer is what is in the way
        if m := re.fullmatch(r"show the (comments|reviews)", line, re.IGNORECASE):
            return [line, f"read the {m[1]}"]
        m = re.fullmatch(r"(?:open|play|show|go to|look at) (?:the |my )?(?!(?:cheapest|most|best|newest|oldest|longest|shortest|first|second|third|last)\b)(.+)", line, re.IGNORECASE)
        return [line, f"press: {m[1]}", f"play the video called {m[1]}"] if m else [line]

    @staticmethod
    def _names_a_control(wish: str, o: Observation) -> str:
        """"Find the list of my past orders", and there is one control for that: "My orders"."""
        said = {w.rstrip("s") for w in names.plain(wish).split()}
        said |= {w for w in {w.rstrip("s") for e in o.elements for w in names.plain(e.name).split()} if len(w) > 7 and any(w[:7] == x[:7] for x in said)}  # "subscribed to" - "Subscriptions"
        found = {e.name for e in o.elements if e.kind in ("link", "button", "tab", "menuitem") and 2 < len(e.name) < 30 and onpage._inside(e, o)
                 and (words := {w.rstrip("s") for w in names.plain(re.sub(r"[\d()]", " ", e.name)).split()} - {"my", "your", "the", "u", "us", "all", "view", "see", "show", "open", "page", "to", "go"}) and words <= said and max(map(len, words)) > 3
                 and not onpage.OTHERS_SEE.search(e.name)}  # fmt: skip
        return next(iter(found)) if len(found) == 1 else ""

    @staticmethod
    def _as_the_rules_say(line: str, text: str, o: Observation) -> str:
        """Small differences between the list of orders and what the rules read."""
        if re.fullmatch(r"press:? (?:the )?(?:see|read|show) more", line, re.IGNORECASE):
            return "see more"  # there may be several, and the rule knows which one is meant
        if m := re.fullmatch(r"(like|dislike|follow|save|share) this", line, re.IGNORECASE):
            return f"{m[1]} this {'video' if onpage.player(o) else 'page'}"
        if (m := re.fullmatch(r"search for (.+)", line, re.IGNORECASE)) and any(names.plain(m[1]) == names.plain(e.name) and e.kind in ("checkbox", "radio", "tab", "button", "menuitem", "link") for e in o.elements):
            return f"press: {m[1]}"  # "4 stars & up" is a filter that is there, and nothing to search for
        if (m := re.fullmatch(r"show the (comments|reviews)", line, re.IGNORECASE)) and re.search(r"\b(?:read|hear|tell|say|says|saying|think|wrote|writing|write|what)\b", text, re.IGNORECASE):
            return f"read the {m[1]}"  # who asks what people say wants to be told
        if re.fullmatch(r"(?:faster|slower)", line, re.IGNORECASE) and (m := re.search(r"\b(\d(?:\.\d+)?) ?(?:x|times)\b", text, re.IGNORECASE)):
            return f"set the speed to {m[1]}"
        if re.fullmatch(r"go back(?: to the results)?|previous page", line, re.IGNORECASE) and (m := re.search(r"\bpage (\d{1,3}|two|three|four|five)\b", text, re.IGNORECASE)):
            return f"go to page {m[1]}"
        if (m := re.fullmatch(r"set the speed to ([\d.]+)x?", line, re.IGNORECASE)) and not re.search(r"\d|\b(?:half|twice|double|quarter|normal|usual|regular|default|original|reset|one|two|three|times)\b", text, re.IGNORECASE):
            return "faster" if float(m[1]) > 1 else "slower"  # "just a touch" is no number
        return line

    def _made_of_a_wish(self, task: str) -> bool:
        return bool(task) and task == self._means[0]

    def _may_be_done(self, order: str) -> bool:
        commands = instant.parse(order)
        if commands and all(c.action in _ALLOWED or c.action == "press" and c.args.get("keys") in _KEYS for c in commands):
            return True
        return 1 < len(order) < 160 and self._page_way(order) is not None

    def _instead_of_reading(self, q: str, c: Control) -> str:
        """"Which of them got the most love?" is not written on the page, but it can be compared."""
        if self._asked_about == q or taskbrain.talker(self.settings) is None:
            return ""
        order = next((x for x in self._orders_for(q, c) if not x.startswith("answer:")), "")
        way = self._page_way(order) if re.match(r"which one\b", order) else None  # a question is answered, and nothing is clicked for it
        return way(c) if way else ""

    def meaning_here(self, text: str, control: Control, certain: bool = False) -> bool:
        """From now on this sentence stands for these orders. False: it is not about the page."""
        if not self._said_in_passing(text, certain) or not (orders := self._orders_for(text, control)):
            return False
        self._means = text, orders
        return True
