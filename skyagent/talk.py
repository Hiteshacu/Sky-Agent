"""Talking with the user: what is a sentence to be answered and what is an instruction, and the answer itself.

"Can you hear me?" is answered, "can you open Chrome" is done, "open Chrome and tell me a joke" is both. Which of
them it is, is decided by the shape of the sentence, not by the model. The answer comes from the AI on this PC;
it cannot act, so whatever it says about having done something is taken out again.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from .groq import GroqError

if TYPE_CHECKING:
    from .brain import Brain
    from .memory import Memory

# -------------------------------------------------------------------- what is it?

_ACTS = (
    "open|close|start|stop|launch|click|press|tap|type|write|send|message|mail|email|search|find|look|go|come|scroll|move|drag|select|choose|pick|copy|paste|cut|save|delete|remove|erase|clear|rename|create|make|add|insert|fill|"
    "reply|forward|call|play|pause|mute|unmute|turn|switch|show|hide|minimi[sz]e|maximi[sz]e|restore|download|upload|install|update|change|set|edit|format|book|buy|order|check|read|summari[sz]e|run|print|share|sign|log|draw|"
    "put|take|bring|get|remind|schedule|research|collect|note|prepare|draft|increase|decrease|reduce|lower|raise|refresh|reload|undo|redo|zoom|visit|browse|watch|listen|pull|fire|hit|enter|shut|lock|exit|quit|cancel|discard|focus|jump|return|bookmark"
)
ACTION = re.compile(rf"(?:{_ACTS})\b", re.IGNORECASE)
# Ways to begin an instruction that are not its first word: "I want you to ...", "is it possible to ...".
_LEAD = re.compile(
    r"^(?:(?:hi|hello|hey|yes|no|bro|sir|dude|buddy|sky|please|okay|ok|now|so|and|also|then|just|well|maybe|quickly|first)[\s,.!]+|next,\s*|"
    r"(?:(?:i|we) (?:really )?(?:want|need|would (?:like|love)|wanna|have|wish)(?: you)?(?: to)?|i'd (?:like|love)(?: you)?(?: to)?|you (?:should|must|can|could|may|need to|have to)|(?:can|could|will|would|may|shall) (?:you|u|i|we)(?: please| kindly| just| quickly| also| maybe| perhaps| possibly| now| then)*|(?:can|could|will|would)(?: please| kindly| just| quickly| also| now)+|"
    r"(?:please |can you |could you )?help me(?: out)?(?: to)?|let me|let us|let's|is it possible(?: for you)? to|are you able to|(?:do|would) you mind|why don'?t you|how about(?: you)?|try(?: to| and)?|go ahead and|i am asking you to|be able to)[\s,]+"
    rf"(?=(?:(?:please|just|kindly|also|quickly|now)[\s,]+)*(?:{_ACTS}|{'|'.join(('opening', 'closing', 'clicking', 'typing', 'writing', 'sending', 'searching', 'scrolling', 'going', 'showing', 'playing', 'muting', 'turning', 'switching'))})\b))",
    re.IGNORECASE)  # fmt: skip
_ING = {"opening": "open", "closing": "close", "clicking": "click", "typing": "type", "writing": "write", "sending": "send", "searching": "search", "scrolling": "scroll", "going": "go", "showing": "show", "playing": "play", "muting": "mute", "turning": "turn", "switching": "switch"}
_CHAT_WORDS = {"u": "you", "r": "are", "ur": "your", "pls": "please", "plz": "please", "wat": "what", "whats": "what's", "thx": "thanks", "dont": "don't", "cant": "can't", "im": "I'm"}

_GREETING = re.compile(r"(?:hi+|hello+|hey+|hiya|yo|namaste|good (?:morning|afternoon|evening|night)|bye+(?: bye)?|goodbye|see you(?: later| soon| tomorrow)?)(?: (?:there|sky|bro|buddy|dude|man|sir|friend|everyone|again))*", re.IGNORECASE)
_REACTION = re.compile(r"(?:(?:oh|ah|wow|haha+|lol|okay|ok|fine|nice|great|cool|awesome|super|perfect|amazing|wonderful|good|excellent|brilliant|thanks?|thank you|sorry|welcome|really|seriously|exactly|correct|right|true|not bad|well done|good job|got it|i see|no problem|never ?mind|hmm+|so much|very much|a lot|bro|sky|man|dude|buddy|sir|for that|for your help|for helping(?: me)?|work|one|very|that's|it's|is|job|all right|alright)\b[\s,.!?]*)+", re.IGNORECASE)
_ASKS_SKY = re.compile(
    r"(?:(?:so|and|but|okay|ok|well|then|sky|hey|hi|hello|bro|please|also)[\s,]+)*(?:"
    r"(?:can|could|will|would) (?:you|we) (?:please |also |even |really |actually |still )*(?:hear|see|speak|talk|understand|help|remember|know|think|feel|be|do|tell|explain|suggest|sing|guess|believe|learn|teach|give|say|have|recommend|advise|chat|discuss|joke|dance|love|describe|define|compare|motivate|answer|listen)\b"
    r"|(?:do|did|are|were|have|don'?t|aren'?t|didn'?t|haven'?t|am|was) (?:you|i|we|they|he|she|it)\b"
    r"|(?:who|what|whats|what's|when|where|why|which|whose|whom|how|is|are|was|were|does|did|has|should|shall|would|could|can|will|may)\b"
    r")", re.IGNORECASE)  # fmt: skip
_SPEAK = re.compile(
    r"(?:(?:please|now|okay|ok|and|then|just|so|also)[\s,]+)*(?:tell (?:me|us)|give (?:me|us) (?:\w+ ){0,3}?(?:advice|tips?|ideas?|suggestions?|reasons?|examples?|facts?|joke|jokes|riddle|quiz|quote|quotes|answers?|hints?|names?|poem|story|motivation|explanation|definition|opinion|compliment|recipe|information|info)|"
    r"teach me|sing\b|say something|suggest\b|advise\b|recommend\b|explain\b|describe\b|define\b|talk (?:to|with|about)|speak (?:to|with|about)|chat (?:to|with|about)|discuss\b|guess\b|motivate me|wish me|cheer me|entertain me|compare\b|imagine\b|let's (?:talk|chat|discuss|play)|answer (?:me|my question|this)|ask me|"
    r"(?:continue|go on|more|tell me more|explain more|in (?:short|detail|simple words|hindi|english))$|(?:list|name) (?:some|five|three|ten|a few|the|two|four|\d+)\b)", re.IGNORECASE)  # fmt: skip
_STATES = re.compile(r"(?:(?:no|yes|well|so|and|but|actually|okay|ok|oh|hey|sky|because|also)[\s,]+)*(?:i|i'm|i've|i'd|i'll|im|we|we're|you|you're|your|my|it's|it|that's|that|this is|there (?:is|are)|today|tomorrow|yesterday|nobody|everybody|everyone|life|people|(?:he|she|they)(?='(?:s|re|ll|d|ve)|\s+\w+)|(?:his|her|their)(?=\s+\w+\s+(?:is|was|are|were|has|had|did|does)))\b[\s,']+\S", re.IGNORECASE)
_OTHERS = re.compile(r"\W*(?:(?:and|so|but|then|yeah|because)[\s,]+)*(?:he|she|they|his|her|their|it|we|the|those|these|this|that|there|i (?:was|told|said|had|went)|you (?:know|guys|see))\b", re.IGNORECASE)
# Statements that are wishes: "I need my mail", "it is too loud", "I am done with Notepad".
_WISH = re.compile(
    r"(?:i (?:guess|think|believe|suppose) )?(?:(?:i|we) (?:really |just )?(?:need|want|require|wanna (?:see|hear|watch)|would like|'d like|have to (?:see|check|open))\b(?! (?:to )?(?:talk|speak|know|learn|sleep|cry|become|be|understand|say|tell|ask|thank|help|advice|some (?:help|advice|sleep|rest)|your (?:help|advice|opinion))\b)|i'd like\b|(?:it|this|that|the \w+)(?:'s| is) (?:too|so|very|a bit|a little) (?:loud|quiet|low|high|small|big|large|tiny|dark|bright|noisy|soft)|"
    r"i(?:'m| am) (?:done|finished) with|i (?:can'?t|cannot|can not) (?:hear|see|read) (?:it|this|that|the|anything)|take me|bring me|get me|let me (?:see|hear|watch|listen|look|check|read|have)|give me (?:my|the)|can (?:we|i) (?:see|have|get|look|watch|hear|listen))\b", re.IGNORECASE)  # fmt: skip


def words_of(text: str) -> str:
    """Without the shorthand of chats: "can u hear me"."""
    return re.sub(r"\b\w+\b(?!['’.@])", lambda m: _CHAT_WORDS.get(m[0].lower(), m[0]), " ".join(text.replace("’", "'").split())).strip()


def bare_instruction(text: str) -> str:
    """"Hi, would you mind opening Chrome" is "open Chrome". Other sentences stay as they are."""
    return lead(words_of(text))


def lead(text: str) -> str:
    """The same for words that are to be kept as they are."""
    before = text
    while (shorter := _LEAD.sub("", text, count=1)) != text:
        text = shorter
    first, _, rest = text.partition(" ")
    return f"{_ING[first.lower()]} {rest}" if text != before and first.lower() in _ING and rest else text


# "I'll just minimize the browser": said about oneself, but on a laptop that listens it is an instruction, if there is
# such a thing here (sense.py looks) and it is not about the rest of life.
_MYSELF = re.compile(
    r"(?:(?:ok|okay|so|now|and|well|sky|hey|please|then|no|yes|first|alright|all right)[\s,]+)*(?:(?:i|we|you)(?:'ll| will|'m going to|'re going to| am going to| are going to|'m gonna| am gonna|'re gonna| gonna| can(?= \w+ )| should| must)|you(?= just)|(?:i'm|i am|we're|we are)(?= (?:just |now |also )*\w+ing\b))"
    r"(?:[\s,]+(?:just|now|quickly|also|please|then|first|have to|need to|be))*[\s,]+(?P<rest>(?P<verb>\w+)\b.*)", re.IGNORECASE | re.DOTALL)  # fmt: skip
_SCREEN_ACTS = frozenset("open launch start close minimize minimise maximize maximise restore hide click press tap select type scroll search google switch refresh reload zoom mute unmute pause copy paste undo remove shut quit exit".split())
MOVES = frozenset("put bring take move get write enter fill add send go".split())  # these count only if they are about a box, a window or a tab that is here
_SCREEN_ING = {**_ING, "minimizing": "minimize", "minimising": "minimize", "maximizing": "maximize", "launching": "launch", "starting": "start", "removing": "remove", "pressing": "press", "refreshing": "refresh", "hiding": "hide"}
_LIFE = re.compile(
    r"\b(?:tomorrow|tonight|later|soon|some ?day|one day|(?:next|this|every) (?:week|month|year|summer|weekend|morning|evening|\w+day)|in (?:the (?:morning|evening|afternoon|night|future)|(?:a|an|\w+) (?:minutes?|hours?|days?|weeks?|months?|years?))|"
    r"at (?:night|\d{1,2}\b|(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon)\b)|on (?:\w+day|the way)|when (?:i|we|he|she|they|it)|(?:before|after|until|if|because|since) (?:i|we|he|she|they|you|it|my|the)|my own|him|her|them|early today)\b", re.IGNORECASE)  # fmt: skip


def announced(text: str) -> str:
    """What somebody says they are about to do, as an instruction: "open Excel" for "I'll be opening Excel"; else ""."""
    m = _MYSELF.fullmatch(words_of(text).rstrip(" .!?"))
    if not m or m["verb"].lower() not in ("type", "typing") and _LIFE.search(m["rest"]):
        return ""
    verb = _SCREEN_ING.get(m["verb"].lower(), m["verb"])
    return verb + m["rest"][len(m["verb"]) :] if verb.lower() in _SCREEN_ACTS | MOVES and " " in m["rest"] else ""


def greeting(text: str) -> bool:
    return bool(_GREETING.fullmatch(text.strip(" .,!?")))


def wish(text: str) -> bool:
    return bool(_WISH.match(words_of(text)))


def is_talk(text: str) -> bool:
    """Is this said to Sky as to a person? Instructions have been looked for before."""
    return clearly(text) or bool(_STATES.match(_after_greeting(text))) and not wish(text) and not ACTION.match(bare_instruction(text))


def _after_greeting(text: str) -> str:
    text = words_of(text).strip(" .,!")
    m = re.match(rf"{_GREETING.pattern}[\s,.!]+(?=\S)", text, re.IGNORECASE)
    return text[m.end() :] if m else text


def clearly(text: str) -> bool:
    """A question, a greeting or "tell me ...": not a mere statement, which may be an instruction heard wrongly."""
    text = words_of(text).strip(" .,!")
    if not text or wish(text):
        return False
    bare = text.rstrip("? ")
    if _GREETING.fullmatch(bare) or _REACTION.fullmatch(bare):
        return True
    text = _after_greeting(text)
    if ACTION.match(bare_instruction(text)) and not _SPEAK.match(text):
        return False
    return bool(_SPEAK.match(text) or _ASKS_SKY.match(text) or text.endswith("?"))


def to_others(text: str) -> bool:
    """A sentence about somebody or something else, as people in the room say it."""
    return bool(_OTHERS.match(text)) and "?" not in text and len(text.split()) > 5


# -------------------------------------------------------------------- the answer

CHAT = """You are Sky, a friendly voice assistant inside the user's Windows laptop. Answer in one or two short, plain sentences and react to what the user just said.
Your name is Sky, short for Sky Agent. You hear the user through the microphone and also read what they type. You are a computer program that runs on this laptop, without internet.
You only talk. Another part of you works on the laptop when the user says a command such as "open Chrome". Never say that you did, are doing or will do something on the laptop.
If you do not know something about the user, say that they have not told you. Do not end with an offer of help.
Examples:
"Can you hear me?" - "Yes, I can hear you well."
"Thank you!" - "You're welcome!"
"I am bored." - "How about some music, a short walk or a game? I can also tell you a joke."
"I like tea." - "Good choice! Tea is nice at any time of the day."
"Can you open YouTube for me?" - "Yes, just say: open YouTube."
"""
KNOW = """You are Sky, an assistant that explains things. Answer the user in one to four short, plain sentences, without lists. If you really do not know it, say so."""
_KNOWS = re.compile(r"\W*(?:(?:please|can you|could you|and|now)[\s,]+)*(?:tell me (?:about|more)|explain|teach|suggest|recommend|advise|describe|define|compare|give (?:me|us)|continue|go on|more|why|how (?:do|can|should|to)|what (?:should|can|do) (?:i|we)|should (?:i|we)|in (?:short|detail|simple))\b", re.IGNORECASE)

_WHEN = re.compile(r"\b(?:time|date|day|days|today|tonight|tomorrow|yesterday|now|week|month|year|morning|evening|night|hours?|when|old|late|early|weekend|season|\w+day)\b", re.IGNORECASE)
_THANKS = re.compile(r"(?:(?:ok|okay|great|good|nice|perfect|cool|yes|no)[, ]+)*(?:thanks?(?: you)?|thank u|many thanks|thx)(?:[, ]+(?:so much|very much|a lot|again|sky|for (?:that|your help|the help|helping(?: me)?)|dear|buddy|bro|man))*", re.IGNORECASE)
_COMPLAINS = re.compile(
    r"\b(?:you(?:'re| are)? (?:not|never|don'?t|didn'?t|did not|do not|can'?t|cannot) (?:\w+ )?(?:listen|hear|understand|work|do|help|answer|follow|respond|open|get)\w*|you (?:did|got|heard|are|were) (?:it |that |me |this )?(?:wrong|mistaken)|"
    r"(?:that|this|it)(?:'s| is| was) (?:not (?:what|right|correct|it)|wrong|incorrect)|not what i|you(?:'re| are) (?:so |very |too )?(?:slow|bad|dumb|stupid|useless|idiot))\b", re.IGNORECASE)
_DID = re.compile(r"\b(?:I|I've|I'll|I'm|we)(?: have| will| am| can now| just| now| already| going to)* (?:open|clos|sent\b|send|search(?:ed|ing)|click|typ(?:ed|ing)|delet|play(?:ed|ing)|download|launch|sav(?:ed|ing)|switch|turn(?:ed|ing)|set (?:a|an|the|your)|book|call(?:ed|ing)|look(?:ed|ing)? (?:it|that) up|remind|schedul)\w*", re.IGNORECASE)
_QUESTION = re.compile(r"\W*(?:who|whom|whose|what|which|when|where|why|how|is|are|was|were|does|do|did|has|have|can|could|will|would|should)\b|.*\?\W*$", re.IGNORECASE | re.DOTALL)
_AS_IF_DONE = re.compile(r"\bI(?:'ve| have)(?: now| just| already)? (?!learn|notic|heard|read\b|seen|been|never|not\b|always|remember)\w+(?:ed|en|t)\b|\b(?:has|have)(?: now| already)? been \w+(?:ed|en)\b|^(?:(?:okay|ok|alright|all right|sure|done|great)\W+)?(?:Skipped|Blocked|Liked|Followed|Dismissed|Closed|Opened|Clicked|Pressed|Sent|Added|Removed|Selected|Set|Changed|Turned|Applied|Saved|Searched|Chose|Picked|Moved|Scrolled|Started|Stopped|Paused|Played|Deleted|Done)\b", re.IGNORECASE)
_BEGINS_AS_IF = re.compile(r"\W*(?:(?:okay|ok|sure|done|great|alright)\W+)?(?:sorted|opened|clicked|searched|saved|added|sent|deleted|removed|closed|liked|followed|subscribed|filtered|selected|scrolled|copied|downloaded|posted|moved|booked|ordered|switched|turned|paused|skipped|played|muted) (?!by\b|in \d)", re.IGNORECASE)  # "Sorted the results by view count": a report, and nothing was done
_CAN = re.compile(r"\b(?:can|could|able to)\b", re.IGNORECASE)
_EMPTY = re.compile(
    r"(?:(?:so|now|and|then|well)[, ]+)?(?:how (?:can|may|else can) I (?:help|assist)|what (?:would|do|can|should) (?:you|I|we) (?:like|need|want|help|do|talk)|what are we|is there (?:anything|something)|let me know|feel free|I(?:'m| am) (?:here|ready|always here) (?:to|if|for|and)|"
    r"(?:just )?(?:tell|ask) me (?:if|what|anything)|if you (?:need|have|want)|what(?:'s| is) (?:on your mind|next)|do you (?:have any|need|want)|how about we|what (?:else|kind)|don't hesitate|can I help|would you like)\b.*", re.IGNORECASE)  # fmt: skip


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def tidy(text: str, question: str) -> str:
    """The answer without empty offers, and without claims about things that were not done."""
    text = re.sub(r"[*_#`]+|[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F]", "", text).strip().strip('"“”').strip()
    said = _sentences(text)
    kept: list[str] = []
    for s in said:
        if _DID.search(s) and not _CAN.search(s) and not re.search(r"\b(?:joke|story|poem|once|he|she)\b", s, re.IGNORECASE):
            continue
        if _AS_IF_DONE.search(s) and not _KNOWS.match(question) and not _QUESTION.match(question):
            continue
        if _BEGINS_AS_IF.match(s) and not re.match(r"\W*(?:who|whom|whose|what|which|when|where|why|how)\b", question, re.IGNORECASE):
            continue
        if _EMPTY.fullmatch(s) and (kept or len(said) > 1):
            continue
        kept.append(re.sub(r",? (?:Sky|User)(?=[?!.]$)", "", s))
    return " ".join(kept)


NOTHING = "I am not sure what to say to that. If you want me to do something, say it like “open Chrome” or “search for …”."


def fixed(words: str) -> str:
    """Where the small model often says something silly: thanks and complaints."""
    bare = words_of(words).strip(" .,!?")
    if _THANKS.fullmatch(bare):
        return "You're welcome!"
    if len(bare.split()) <= 12 and _COMPLAINS.search(bare):
        return "I am sorry about that. Please say once more what you want, in a few words, and I will try again."
    return ""


def reply(brain: Brain, memory: Memory, words: str, about_me: str, cancelled: Callable[[], bool], show: Callable[[str], object] = lambda _: None, matter: bool = False) -> str:
    """What the AI on this PC says to that, with the facts and the last sentences in mind. ``matter``: a question about the world, not about Sky or the user."""
    facts, before = memory.for_ai(words)
    known = "\n".join(filter(None, (about_me.strip(), facts)))
    now = datetime.now()
    system = (KNOW if matter or _KNOWS.match(words) else CHAT).strip() + (f"\nWhat you know about the user:\n{known}" if known else "")
    if _WHEN.search(words):  # otherwise the small model likes to tell the time with everything
        system += f"\nNow it is {now:%A}, {now.day} {now:%B %Y}, {now:%H:%M}."
    so_far = ""

    def on_text(piece: str) -> None:
        nonlocal so_far
        so_far += piece
        if piece.rstrip().endswith((".", "!", "?")) and (shown := tidy(so_far, words)):
            show(shown)

    messages = [{"role": "system", "content": system}, *before, {"role": "user", "content": words_of(words)}]
    for warm in (0.4, 0.8):
        so_far = ""
        text = tidy(brain.chat((), messages, max_tokens=260, temperature=warm, cancelled=cancelled, on_text=on_text).content, words)
        if text and text != memory.last_answer():
            return text
    if not text:
        raise GroqError("The offline AI had no answer. Please say it in other words.")
    return text
