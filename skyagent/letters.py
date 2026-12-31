"""Understand requests to message or email somebody, without the AI.

"Open WhatsApp, later find Hitesh U and type hello" -> message Hitesh U "hello" in WhatsApp.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import names

CHAT_APPS = {
    "whatsapp": "whatsapp", "whats app": "whatsapp", "what's app": "whatsapp", "whatsapp web": "whatsapp", "telegram": "telegram",
    "instagram": "instagram", "messenger": "messenger", "teams": "teams", "slack": "slack", "discord": "discord",
}  # fmt: skip
MAIL_APPS = {"gmail": "gmail", "google mail": "gmail", "outlook": "outlook", "hotmail": "outlook"}


@dataclass(frozen=True, slots=True)
class Message:
    person: str
    text: str = ""
    app: str = ""  # "" = the chat app in front
    ask_text: bool = False  # a message was wanted, but its words were not said


@dataclass(frozen=True, slots=True)
class Email:
    to: str = ""
    subject: str = ""
    body: str = ""
    exact: bool = False  # the body holds the user's own words; otherwise it says what to write about
    app: str = ""
    told: bool = False  # "saying that I am late": own words, but told to Sky and not dictated for the email


_APP = "|".join(sorted(map(re.escape, CHAT_APPS), key=len, reverse=True))
_MAIL = "|".join(sorted(map(re.escape, MAIL_APPS), key=len, reverse=True))
_LINK = r"(?:\s*[,.;]\s*|\s+)(?:(?:and|then|later|later on|after that|now|also|please|just|next)[,\s]+)*"
_OPEN_APP = re.compile(
    rf"(?:open|go to|go back to|start|launch|use|switch to|come to|in|on)(?: up)?\s+(?:the |my )?(?P<app>{_APP})(?: app| web| tab| window)?{_LINK}(?P<rest>.+)", re.IGNORECASE | re.DOTALL)
_IN_APP = re.compile(rf"\s+(?:in|on|from|using|through|via|over)\s+(?:the |my )?(?P<app>{_APP})(?: app| web| tab)?(?=$|[\s,.;:])", re.IGNORECASE)
_WHO = r"(?P<who>[^\s,.;:]+(?:\s+[^\s,.;:]+){0,4}?)"
_CHAT = r"(?:'s)?(?:\s+(?:chat|contact|conversation|number))?"
_SAYING = r"(?:\s*[:,]\s*|\s+)(?:(?:saying|and say|say|to say|and tell|telling)(?: (?:him|her|them))?(?: that)?|that|as|the message|with the message|with the text)?\s*[:,]?\s*"
_SAID = r"(?:\s*:\s*|\s*,?\s+(?:saying(?: that)?|and say(?: that)?|to say(?: that)?|and tell (?:him|her|them)(?: that)?|telling (?:him|her|them)(?: that)?|that|with the (?:message|text)|the message)\s*[:,]?\s+)"
_WRITE = r"(?:type|write|send|say|tell|message|text|drop|put|reply)(?: to)?(?: (?:him|her|them|it|there))?"
_A_MESSAGE = r"(?:\s+(?:a |an |the |this |some |any |one )?(?:message|messages|msg|text|texts|something))?"
_NOBODY = re.compile(
    r"(?:me|us|him|her|them|it|you|this|that|there|here|everyone|someone|somebody|people|the|a|an|my|and|to|out|up|down|for|in|on|of|word|"
    r"new|unread|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d+(?:st|nd|rd|th)|last|next|cheapest|best|nearest|latest|all|mail|email|e-mail|something|anything|chat|chats|message|messages|text|file|files|document|page|tab|link|result|website|video)\b(?!\s+\w)|"
    r".*\b(?:and|then|website|page|tab|file|folder|document|button|video|link|result|results|settings|notepad|google|chrome|browser|box|field|bar|menu|icon|app|window|word|calculator|how|what|where|when|why|the way)\b", re.IGNORECASE)

_PATTERNS = [re.compile(p, re.IGNORECASE | re.DOTALL) for p in (
    # find Hitesh U and type hello
    rf"(?:find|search(?: for)?|look for|open|go to|select|choose|click(?: on)?)\s+(?:the |my |chat of |contact )?{_WHO}{_CHAT}{_LINK}{_WRITE}{_A_MESSAGE}(?:{_SAYING}(?P<text>.+))?",
    # send a message to Hitesh saying hello / send Hitesh the message: hello
    rf"(?:send|type|write|drop|leave)\s+(?:a |an |the |some |one )?(?:quick |new |test |short |small |nice |sweet |birthday |good morning |good night )?(?:message|msg|text)(?P<in> (?:in|on) \w+)?\s+(?:to|for)\s+(?:the |my )?{_WHO}{_CHAT}(?:{_SAID}(?P<text>.+))?",
    rf"send\s+(?:the |my )?{_WHO}\s+(?:a |the |this |some )?(?:message|msg|text)(?:{_SAYING}(?P<text>.+))?",
    # message Hitesh that ...
    rf"(?:message|msg|whatsapp|ping|dm)\s+(?:to )?(?:the |my )?{_WHO}(?:\s*[:,]\s*|\s+(?:that|saying|to say|and say|and tell (?:him|her|them)(?: that)?|as)\s+)(?P<text>.+)",
    rf"(?:tell|inform)\s+(?:the |my )?{_WHO}\s+that\s+(?P<text>.+)",
    r"(?:message|whatsapp|ping|dm)\s+(?:to )?(?:the |my )?(?P<both>[^,.;:]+)",
    # send happy birthday to the D sec boys
    r"send\s+(?!(?:a|an|the|this|that|it|my)\b)(?P<text>.+)\s+to\s+(?:the |my )?(?P<who>[^\s,.;:]+(?:\s+[^\s,.;:]+){0,4})",
)]  # fmt: skip
_ONLY_WITH_APP = [re.compile(p, re.IGNORECASE | re.DOTALL) for p in (
    r"tell\s+(?:the |my )?(?P<who>\S+)\s+(?:to\s+)?(?P<text>.+)",
    r"(?:message|msg|text|send|ping|dm)\s+(?:to )?(?:the |my )?(?P<who>\S+)\s+(?P<text>.+)",
    rf"(?:message|msg|text|ping|dm)\s+(?:to )?(?:the |my )?{_WHO}",
)]  # fmt: skip
_FIND = re.compile(rf"(?P<verb>find|search(?: for)?|look for|open|go to|select|choose|click(?: on)?|show(?: me)?)\s+(?:me )?(?:the |my |chat of |chat with |contact )?{_WHO}(?P<chat>{_CHAT})", re.IGNORECASE)
_NO_WORDS = re.compile(r"(?:(?:a|an|the|some|any|this|one)\s+)?(?:message|messages|msg|text|something|anything)(?: to (?:him|her|them))?", re.IGNORECASE)


_TO_SOMEBODY = re.compile(r"\b(?:chat|contact|conversation|message|msg|him|her|them)\b", re.IGNORECASE)


def message(text: str) -> Message | None:
    """The message, or the chat to open, if that is all the request is."""
    app, rest = "", text.strip().rstrip()
    if m := _OPEN_APP.fullmatch(rest):
        app, rest = CHAT_APPS[m["app"].lower()], m["rest"].strip()
    # "... in WhatsApp" may stand before or after the words, but the message itself keeps its own.
    if m := re.match(rf"(?P<a>(?:send|write|type|drop)\s+(?:a |an |the )?(?:new )?)(?P<app>{_APP})\s+(?P<b>(?:message|msg|text)\b.+)", rest, re.IGNORECASE | re.DOTALL):
        app, rest = CHAT_APPS[m["app"].lower()], m["a"] + m["b"]  # "send a WhatsApp message to ..."
    elif m := re.match(rf"(?P<a>(?:send|write|drop)\s+(?!(?:a|an|the)\s)\S+(?:\s\S+){{0,3}}?\s+(?:a |an |the )?)(?P<app>{_APP})\s+(?P<b>(?:message|msg|text)\b.*)", rest, re.IGNORECASE | re.DOTALL):
        app, rest = CHAT_APPS[m["app"].lower()], m["a"] + m["b"]  # "send Maple a WhatsApp message that ..."
    if m := _IN_APP.search(rest):
        inside = CHAT_APPS[m["app"].lower()]
        if not app or app == inside:
            app, rest = inside, (rest[: m.start()] + rest[m.end() :]).strip(" ,")
    rest = re.sub(r"^(?:and|then|later|please|you|you should|you can|go and|to)\s+", "", rest, flags=re.IGNORECASE)
    for pattern in (*_PATTERNS, *(_ONLY_WITH_APP if app else ())):
        m = pattern.fullmatch(rest)
        if m and "both" in m.groupdict():
            who, said = _name_first(m["both"])
            if _NOBODY.match(who):
                continue
            return Message(names.initials(who), said, app or "whatsapp", not said)
        if not m or _NOBODY.match(m["who"]):
            continue
        if not app and (re.match("search", rest, re.IGNORECASE) or re.match("open|go to|select|choose|click", rest, re.IGNORECASE) and not _TO_SOMEBODY.search(rest)):
            continue  # "search for laptops and write a summary", "open Calculator and type 5"
        said = (m.groupdict().get("text") or "").strip().strip('"“”').strip()
        if _NO_WORDS.fullmatch(said):
            said = ""
        return Message(_person(m["who"]), said, app or "whatsapp", not said)
    m = _FIND.fullmatch(rest)
    if m and not _NOBODY.match(m["who"]) and (app or _is_name(m)) and (app or m["chat"].strip(" 's") or re.match("find|look", m["verb"], re.IGNORECASE)):
        # Without the app's name this only counts when a chat app is in front.
        return Message(_person(m["who"]), "", app or ("whatsapp" if m["chat"].strip(" 's") else ""))
    return None


def _person(who: str) -> str:
    return names.initials(re.sub(r"['’]s$", "", who.strip()))


def _is_name(m: re.Match[str]) -> bool:
    """"Find Hitesh U", not "find the price": without the app's name only a real name counts."""
    before = m.string[: m.start("who")].lower().split()
    return len(m["who"].split()) < 4 and (m["who"][:1].isupper() and before[-1:] != ["the"] or bool(m["chat"].strip(" 's")))


def _name_first(text: str) -> tuple[str, str]:
    """"Hitesh U hello there" -> the name and the words: a name goes on as long as its words are written large."""
    words = text.split()
    n = 1
    if words[0][:1].isupper():
        while n < min(len(words), 4) and (words[n][:1].isupper() and words[n] not in ("I", "I'm", "I'll", "Hi", "Hello", "Hey", "Good") or n == 1 and words[n].lower() in ("you", "u")):
            n += 1
    return " ".join(words[:n]), " ".join(words[n:])


# ----------------------------------------------------------------------- email

_START = re.compile(
    rf"(?:(?:open|go to|start|launch|use|in|on)\s+(?:the |my )?(?:new )?(?P<app>{_MAIL}|e-?mails?|mails?|mail ?box|inbox)(?: app| website| tab)?{_LINK})?(?P<rest>.+)", re.IGNORECASE | re.DOTALL)
_NEW = re.compile(
    r"(?:(?:write|send|compose|draft|type|make|create|prepare)\s+(?:me )?(?:(?:a|an|the|one|some)\s+)?(?:new |quick |short |formal |leave )?(?:e-?mails?|mails?)|(?:e-?mail|mail))\b(?P<rest>.*)", re.IGNORECASE | re.DOTALL)
_ADDRESS = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
_TO = re.compile(rf"\s*(?:to|for)?\s+(?:the |my )?(?P<to>{_ADDRESS}|[^\s,.;:]+(?:\s+[^\s,.;:]+){{0,3}}?)(?P<rest>$|[\s,.;:].*)", re.IGNORECASE | re.DOTALL)
_SUBJECT = re.compile(
    r"^[\s,.;]*(?:and\s+)?(?:with\s+)?(?:the\s+|a\s+)?subject\s*(?:line\s*)?(?:is|as|should be|of|:)?\s*(?P<s>.+?)(?:[\s,.;]*(?:and|with|,|\.)\s*(?:the\s+)?(?P<how>body|message|text|content|say|saying|write|tell|telling)\b\s*(?:is|as|:)?\s*(?P<b>.+))?$", re.IGNORECASE | re.DOTALL)
_BODY = re.compile(
    r"^[\s,.;]*(?:and\s+)?(?P<how>saying(?: that)?|say(?: that)?|to say(?: that)?|with the (?:text|message|body)|the message is|:|"
    r"that|telling(?: (?:him|her|them))?(?: that)?|tell (?:him|her|them)(?: that)?|informing(?: (?:him|her|them))?(?: that)?|asking(?: (?:him|her|them))?(?: (?:for|to|if|about))?|ask(?: (?:him|her|them))?(?: (?:for|to|if))?|"
    r"requesting(?: for)?|about|regarding|on|for)\s*[:,]?\s+(?P<b>.+)$", re.IGNORECASE | re.DOTALL)
_BREAK = r"(?:saying|say|to say|with|the|that|telling|tell|informing|asking|ask|requesting|about|regarding|on|for|subject|and|:|,)"


_SEND_IT = re.compile(
    r"(?P<sep>\s*[,.;]+\s*|\s+)(?:(?:and|then|also|after that|now|finally|please|just|once (?:it is |it's )?done)[,\s]+)+(?:please |just )*(?:send|mail|shoot|deliver)(?: off)?(?: (?:it|this|that|the (?:e-?mail|mail|message)))?(?: off)?(?: to (?:him|her|them))?(?: now| please| right away| directly| for me)*[\s.!]*$", re.IGNORECASE)
_MANNER = re.compile(  # how it should be written, not what it should say
    r"\s*(?:[,.;]\s*(?:and\s+)?|\s+and\s+)(?:(?:also|please|then)\s+)*(?:(?:keep|make|write) (?:it|this|the (?:e-?mail|mail|message|tone))(?: (?:very|a bit|a little|more|nice(?:ly)?|and|short|brief|polite(?:ly)?|formal(?:ly)?|friendly|professional(?:ly)?|simple|clear(?:ly)?|proper(?:ly)?))+"
    r"|(?:write|add|give|put|make|choose|use)(?: it)? (?:a |an |the )?(?:(?:good|proper|suitable|nice|short|clear|fitting) )*subject(?: line)?(?: (?:too|also|properly|clearly|yourself|as well|for it|accordingly))*)(?=\s*[,.;]|\s*$|\s+and\b)", re.IGNORECASE)


def only_what_it_says(text: str) -> str:
    """"I cannot come, keep it polite, and send it" -> "I cannot come": instructions to Sky are no part of the email.
    "Asking her to sign it and send it" stays: there it is said to the receiver."""
    m = _SEND_IT.search(text)
    if m and (re.search(r"[,.;]", m["sep"]) or not re.search(r"\b(?:to|please|can you|could you) (?!be\b|have\b|say\b|you\b|me\b|the\b|my\b|our\b)[a-z]+ [^,.;]*$", text[: m.start()], re.IGNORECASE)):
        text = text[: m.start()]
    while (shorter := _MANNER.sub("", text)) != text:
        text = shorter
    return text.rstrip(" ,;")


def email(text: str) -> Email | None:
    text = address(text.strip())
    start = _START.fullmatch(text)
    if not start:
        return None
    new = _NEW.fullmatch(start["rest"].strip())
    if not new:
        return None
    app = MAIL_APPS.get((start["app"] or "").lower(), "")
    rest = only_what_it_says(new["rest"])
    if m := re.search(rf"\s+(?:in|on|from|using|with|through)\s+(?:the |my )?(?P<app>{_MAIL})(?= |,|$)", rest, re.IGNORECASE):
        app, rest = MAIL_APPS[m["app"].lower()], rest[: m.start()] + rest[m.end() :]
    if not rest.strip(" ,."):
        return Email(app=app)
    to = ""
    m = re.match(rf"\s*(?:to|for)?\s+(?:the |my )?(?P<to>{_ADDRESS}|(?!{_BREAK}\b)[^\s,.;:]+(?:\s+(?!{_BREAK}\b)[^\s,.;:]+){{0,3}})(?=$|[\s,.;:])", rest, re.IGNORECASE)
    if m:
        to, rest = m["to"], rest[m.end() :]
        if re.fullmatch(r"(?:me|it|him|her|them|this|that|is|was|has|app|from|to|and|open|check|read|search|find)(?:\s.*)?", to, re.IGNORECASE):
            return None
    if re.search(r"[.;,]?\s+(?:and then|then|after that)\s+(?:open|search|go|close|click)\b", rest, re.IGNORECASE):
        return None  # more work follows: that needs a plan
    subject = ""
    if s := _SUBJECT.match(rest):
        subject, body = s["s"].strip(" ,."), (s["b"] or "").strip()
        how = (s["how"] or "").lower()
        exact = bool(body) and how not in ("telling", "tell", "write")
        if how in ("telling", "tell"):
            body = re.sub(r"^(?:(?:him|her|them)\b\s*)?(?:that\b\s*)?", "", body, flags=re.IGNORECASE)
        return Email(to, _capital(subject), body, exact, app, how in ("say", "saying"))
    if not rest.strip(" ,."):
        return Email(to, app=app)
    b = _BODY.match(rest)
    if not b:
        return None
    how = b["how"].lower()
    exact = how.startswith(("saying", "say", "to say", "with the", "the message", ":"))
    body = b["b"].strip()
    if how.startswith(("ask", "request")):
        body = f"{how} {body}"
    return Email(to, "", body, exact, app, how.startswith(("say", "to say")))


_SPOKEN_DOMAIN = re.compile(
    r"(?:\s+(?:at(?: the rate(?: of)?)?|and|ut)\s+|\s*@\s*)"
    r"(?P<domain>[\w-]+(?:\s*(?:\.|\bdot\b|\bpoint\b)\s*[\w-]+)+)", re.IGNORECASE)


def _spelled_last(local: str) -> str:
    """"Maple Leaf, m a p l e a c u": who says the name and then spells it means the letters, also if the name was heard a little differently."""
    words = [w for w in re.split(r"[\s,]+", re.sub(r"(?<=\b[A-Za-z])[-.](?=[A-Za-z]\b)", " ", local)) if w]
    at = len(words)
    while at and (len(words[at - 1]) == 1 or at == len(words) and len(words) > 1 and words[at - 1].isdigit()):
        at -= 1
    letters = words[at:]
    before = [w for w in words[:at] if w.lower() not in ("as", "in", "that", "is", "spelled", "spelt", "spelling", "it's", "i", "mean", "so")]
    spelled = "".join(letters)
    if len(letters) < 3 or not before or names.likeness("".join(before), spelled) < 0.5:
        return local.strip(" ,")
    return spelled


def dictated_address(text: str) -> str | None:
    """One candidate to read back to the user. Empty means incomplete or conflicting spellings.

    Only used for an address field. Never turn ordinary prose into an address.
    """
    text = text.strip(" .,!?")
    if re.fullmatch(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", text):
        return text if ".." not in text and ".@" not in text and not text.startswith(".") else ""
    domains = list(_SPOKEN_DOMAIN.finditer(text))
    if not domains:
        return "" if "@" in text or re.search(r"\b(?:at|dot)\b|\.\s*(?:com|net|org)\b", text, re.IGNORECASE) else None
    choices = set()
    start = 0
    for part in domains:
        local = text[start:part.start()].strip(" ,.")
        start = part.end()
        local = re.sub(r"\s+(?:dot|point)\s+", ".", local, flags=re.IGNORECASE)
        local = re.sub(r"\s+under ?score\s+", "_", local, flags=re.IGNORECASE)
        local = re.sub(r"\b([a-z])[,.]? (?:for|as in|like in|like)[,.]? [a-z]{3,}\b", r"\1", local, flags=re.IGNORECASE)  # "m for mango"
        local = re.sub(r"\bdouble ([a-z0-9])\b", r"\1 \1", local, flags=re.IGNORECASE)
        local = _spelled_last(local)
        # Commas and dashes separating individual dictated letters are not recipients.
        local = re.sub(r"\b(?:[A-Za-z][,.-]\s*){2,}[A-Za-z]\b",
                       lambda m: "".join(re.findall("[a-z]", m[0], re.IGNORECASE)), local)
        # A person can give the name followed by the same spelling in one breath.
        words = local.split()
        if len(words) > 64 or "@" in local:
            return ""
        for split in range(1, len(words)):
            right = "".join(words[split:])
            if len(right) >= 3 and "".join(words[:split]).casefold() == right.casefold():
                local = right
                break
        if not re.fullmatch(r"[\w.+'-]+(?:\s+[\w.+'-]+)*", local) or re.search(r"\b(?:and|then|send|click|at)\b", local, re.IGNORECASE):
            return ""
        domain = re.sub(r"\s*(?:\.|\bdot\b|\bpoint\b)\s*", ".", part["domain"], flags=re.IGNORECASE)
        candidate = "".join(local.split()).lower() + "@" + domain.lower()
        if ".." in candidate or ".@" in candidate or not re.fullmatch(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", candidate):
            return ""
        choices.add(candidate)
    return choices.pop() if len(choices) == 1 and not text[start:].strip(" .,!?") else ""


def address(text: str) -> str:
    """Spoken addresses: "rahul dot k at gmail dot com" -> "rahul.k@gmail.com"."""
    def join(m: re.Match[str]) -> str:
        spoken = re.sub(r"\s+(?:dot|point)\s+", ".", m[0], flags=re.IGNORECASE)
        spoken = re.sub(r"\s+(?:underscore|under score)\s+", "_", spoken, flags=re.IGNORECASE)
        spoken = re.sub(r"\s+(?:at the rate(?: of)?|at)\s+", "@", spoken, flags=re.IGNORECASE)
        return spoken.replace(" ", "").lower()

    return re.sub(
        r"\b[\w.+-]+(?:\s+(?:dot|point|underscore)\s+[\w-]+)*\s+(?:at the rate(?: of)?|at)\s+(?:gmail|yahoo|outlook|hotmail|icloud|[\w-]+)(?:\s*(?:\.|\s(?:dot|point)\s)\s*[\w-]+)+(?!\w)",
        join, text, flags=re.IGNORECASE)  # fmt: skip


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def plain_email(to: str, body: str) -> tuple[str, str]:
    """Subject and body without any AI, for when none can be reached."""
    line = _capital(re.sub(r"^asking(?: (?:him|her|them))? (?=for|to|if|about)", "I would like to ask you ", body.strip(), flags=re.IGNORECASE).strip())
    line = re.sub(r"\bi\b", "I", line)
    if line[-1:] not in ".!?":
        line += "."
    subject = " ".join(re.sub(r"^(?:asking(?: (?:him|her|them))? (?:for|to|if|about)|that)\s+", "", body.strip(), flags=re.IGNORECASE).split()[:7])
    name = f" {to.split()[0]}" if to[:1].isupper() and "@" not in to else ""
    return _capital(subject.rstrip(",.")), f"Hello{name},\n\n{line}\n\nThank you."
