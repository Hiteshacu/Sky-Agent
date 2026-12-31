"""Parts of a text, the way people name them: "the last two sentences", "from Rain is water to the end", "the paragraph
about history", "everything after good morning". ``part`` reads the name, ``find`` finds the place in the text.
Nothing here touches the screen."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

Span = tuple[int, int]

_N = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "couple of": 2, "to": 2, "too": 2}
_NTH = {"first": 1, "1st": 1, "top": 1, "opening": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5, "sixth": 6, "6th": 6, "seventh": 7, "7th": 7, "eighth": 8, "8th": 8,
        "last": -1, "final": -1, "latest": -1, "bottom": -1, "closing": -1}  # fmt: skip
_UNIT = r"(?P<unit>letters?|characters?|words?|sentences?|lines?|paragraphs?|paras?|bullet points?|bullets?|points?)"
_NTHS = r"(?P<nth>(?:second|third)[ -]last|last but one|" + "|".join(_NTH) + ")"
_COUNT = r"(?P<count>\d{1,3}|couple of|" + "|".join(k for k in _N if k not in ("a", "couple of")) + ")"
_YOU = r"(?:that |which |whatever )?(?:you|i|u|we|sky)(?:'ve| have| had)?(?: just| already)? (?:wrote|written|write|typed|type|entered|put|added|inserted|said|dictated)(?: (?:just )?(?:now|there|here|in|down|before))*"
HOLDER = r"(?:the |this |that |my |your )?(?:whole |entire |open )?(?:text|document|doc|page|web ?page|web ?site|article|e-?mail|mail|message|note|notes|notepad|word|letter|file|chat|conversation|answer|reply|response|box|screen|tab|window|story|essay|post)"
_THAT = re.compile(r"(?:it|that|this|them|these|those|that one|this one|the selection|the selected (?:text|part|words?)|what(?:'s| is| i(?: have|'ve)?)? selected|(?:that|this|the) (?:text|part|bit|thing|stuff))$", re.IGNORECASE)
_MINE = re.compile(rf"(?:(?:it|everything|all|whatever|what|(?:all (?:of )?)?the (?:last |whole |entire )?(?:text|words?|thing|part|bit|stuff|sentences?|lines?|paragraphs?|one)|that (?:text|sentence|line|word|paragraph)|the last thing) )?{_YOU}$|(?:your|the last) (?:last )?(?:writing|typing|dictation)$|your (?:last )?(?:text|words?|sentences?|lines?|paragraphs?)$", re.IGNORECASE)
_ALL = re.compile(rf"(?:everything|all|it all|all(?: of)? (?:it|that|this|the text|the words)|all the (?:text|words)|(?:the |this |that )?(?:whole|entire|full|complete) (?:thing|text|page|document|doc|article|note|letter|e-?mail|message|story|essay|post|web ?page)|(?:the|this|that) (?:page|web ?page|document|article|story|essay))(?: (?:here|there|(?:on|in|from) {HOLDER}))?$", re.IGNORECASE)
_ANSWER = re.compile(r"(?:the |that |this |its |his |her |your )?(?:(?:last|latest|newest|whole|full|complete|entire|new|first|second|third) )*(?:answer|reply|response|output)(?: (?:it|he|she|chat ?gpt|claude|gemini|the ai) (?:gave|wrote|said)(?: me)?)?$", re.IGNORECASE)
_AI = r"chat ?gpt|claude|gemini|copilot|perplexity|grok|deep ?seek|mistral|the ai|the assistant"
_ANSWER_OF = re.compile(rf"(?:what (?P<a>{_AI})(?: has|'s)?(?: just)? (?:said|wrote|written|answered|replied|told me|gave me|given me)|(?P<b>{_AI})'s (?:(?:last|latest|whole|full|entire) )*(?:answer|reply|response|output|text|message))$", re.IGNORECASE)
_CODE = re.compile(r"(?:the |that |this )?(?:(?:whole|full|complete|entire|last|first|second) )?(?:code|program|script|command|query|snippet)(?: block| snippet)?$", re.IGNORECASE)
_NAMED = re.compile(rf"(?:the |my |your )?{_NTHS} (?:{_COUNT} )?{_UNIT}$", re.IGNORECASE)
_NAMED_AFTER = re.compile(rf"(?:the )?{_UNIT} (?:number )?(?P<count>\d{{1,3}}|two|three|four|five|six|seven|eight|nine|ten|one)$", re.IGNORECASE)
_THIS_UNIT = re.compile(rf"(?:this|that|the|the current|the whole|this whole|this entire|the same) {_UNIT}(?: here| there| (?:where )?(?:the |my )?(?:cursor|mouse)(?: is)?)?$", re.IGNORECASE)
_SAYS = re.compile(rf"(?:the |that |this )?{_UNIT} (?:(?:that|which|where it) )?(?P<how>says?|said|saying|reads?|(?:starts?|starting|begins?|beginning) (?:with|from|at)|ends?(?:ing)? (?:with|in|on)|contain(?:s|ing)?|has|having|with|about|on|mention(?:s|ing)|called|named|talks? about|talking about)(?: the words?| the text)? (?P<words>.+)$", re.IGNORECASE)
_WORDS = re.compile(r"(?:the |that |this )?(?:words?|phrase|text|name|number|term|sentence|line|expression) (?P<words>.+)$", re.IGNORECASE)
_QUOTED = re.compile(r"[\"“”'‘](?P<words>[^\"“”]+)[\"“”'’]$")
_IT_ALL = r"(?:(?:everything|all|it|the (?:text|words|part|lines?|sentences?|paragraphs?|rest)|that|text|words)(?: that)? ?)?"
_BEGIN = r"(?:(?:which )?(?:start(?:s|ing)?|begin(?:s|ning)?|go(?:es|ing)?) )?(?:right )?"
_TO = r",? (?:(?:and )?(?:end(?:s|ing)?|stop(?:s|ping)?|finish(?:ing)?) (?:at|with|in|on|by)|(?:up |all the way |right )?(?:to|till|until|til|unto|through)|up ?till)(?: the words?| the text)? "
_FROM_TO = re.compile(rf"{_IT_ALL}{_BEGIN}(?:from|with|at)(?: the words?| the text)? (?P<a>.+?){_TO}(?P<b>.+)$", re.IGNORECASE)
_BETWEEN = re.compile(rf"{_IT_ALL}(?:in )?between (?P<a>.+?) and (?P<b>.+)$", re.IGNORECASE)
_AFTER = re.compile(rf"(?:everything|all|anything|the (?:text|rest|part|words|lines?|sentences?|paragraphs?))(?: (?:that|which) (?:comes?|is|stands?))? (?P<side>after|below|under|following|beneath|before|above|until|till|up to|over) (?P<a>.+)$", re.IGNORECASE)
_ONWARDS = re.compile(rf"{_IT_ALL}{_BEGIN}(?:from|with|at) (?P<a>.+?)(?: on| onwards?| down(?:wards?)?| and (?:everything )?(?:after|below)(?: (?:it|that))?)$", re.IGNORECASE)
_STARTING = re.compile(rf"{_IT_ALL}(?:start(?:s|ing)?|begin(?:s|ning)?) (?:from|with|at) (?P<a>.+)$", re.IGNORECASE)
_REST = re.compile(r"(?:the rest|everything else|the remaining (?:text|part|words))(?: of (?:it|that|the (?:text|page|document|answer)))?$", re.IGNORECASE)
_END = re.compile(rf"(?:the )?(?:very |last )*(?:end|bottom|last|finish|ending)(?: (?:of|in|on) (?:{HOLDER}|it|that|everything))?(?: (?:part|one))?$", re.IGNORECASE)
_TOP = re.compile(rf"(?:the )?(?:very )*(?:beginning|start|top|begin)(?: (?:of|in|on) (?:{HOLDER}|it|that|everything))?$", re.IGNORECASE)
_END_OF_UNIT = re.compile(r"(?:the )?end of (?:the |this |that |its )?(?P<unit>word|sentence|line|paragraph)$", re.IGNORECASE)
_HERE = re.compile(r"(?:here|there|this(?: (?:point|place|spot|part|word))?|the cursor|my cursor|the mouse|where (?:the|my) (?:cursor|mouse) is|where i am(?: now)?)$", re.IGNORECASE)
_TAIL = re.compile(rf"^(?P<part>.+?),? (?:of|in|on|from|inside|at) (?P<where>{HOLDER}|(?:the |my )?[\w. ]{{2,30}}?(?: tab| window| page| app| chat)?)$", re.IGNORECASE)
_FIRST = re.compile(r"(?:the |my |your )", re.IGNORECASE)


@dataclass(frozen=True)
class Part:
    """What: that (selected, or what was meant last), mine (what Sky wrote), all, answer, code, unit (the n-th, count of them),
    this (the unit at the cursor), says (the unit with these words), words, from (start to end), top, end, here, end of unit, rest."""

    what: str
    unit: str = ""
    n: int = 0
    count: int = 1
    words: str = ""
    how: str = ""
    start: Part | None = None
    end: Part | None = None
    where: str = ""  # the document or program that was named with it: "of this page", "from ChatGPT"


class Several(LookupError):
    """The words are there more than once."""

    def __init__(self, words: str, spans: list[Span]) -> None:
        super().__init__(f"“{words[:50]}” is there {len(spans)} times")
        self.spans = spans


def _unit(said: str) -> str:
    low = said.lower().rstrip("s")
    return {"para": "paragraph", "character": "letter", "bullet": "line", "bullet point": "line", "point": "line"}.get(low, low)


def _number(said: str | None) -> int:
    return 1 if not said else int(said) if said.isdigit() else _N.get(said.lower(), 1)


def _bare(words: str) -> str:
    return re.sub(rf"(?<=\w)[\"”']? (?:in|on|from|of) {HOLDER}$", "", words.strip(" \"“”'‘’.,;:!?"), flags=re.IGNORECASE).strip(" \"“”'‘’.,;:!?")


def _edge(said: str) -> Part:
    """One end of "from … to …". Anything that is no name of a place is taken as words of the text."""
    said = said.strip(" ,.;:!?")
    if _TOP.match(said):
        return Part("top")
    if m := _END_OF_UNIT.match(said):
        return Part("end of", _unit(m["unit"]))
    if _END.match(said):
        return Part("end")
    if _HERE.match(said):
        return Part("here")
    if (found := part(said)) and found.what in ("unit", "this", "says", "words", "mine", "that"):
        return found if found.what != "that" else Part("here")
    return Part("words", words=_bare(said))


def part(said: str) -> Part | None:
    """The part of a text that these words name; None if they name none."""
    said = " ".join(said.replace("’", "'").split()).strip(" ,.;:!?")
    if not said:
        return None
    if m := _QUOTED.match(said):
        return Part("words", words=m["words"].strip())
    if _MINE.match(said):
        return Part("mine")
    if _THAT.match(said):
        return Part("that")
    if _ALL.match(said):
        return Part("all")
    if (m := _SAYS.match(said)) and not re.search(r" (?:to|till?|until|upto) the (?:very )?(?:end|bottom)\b", m["words"], re.IGNORECASE):
        how = m["how"].lower()
        return Part("says", _unit(m["unit"]), words=_bare(m["words"]), how="starts" if re.match("start|begin", how) else "ends" if how.startswith("end") else "about" if re.search("about|on$|mention", how) else "has")
    if m := _FROM_TO.match(said):
        return Part("from", start=_edge(m["a"]), end=_edge(m["b"]))
    if m := _BETWEEN.match(said):
        return Part("from", start=_edge(m["a"]), end=_edge(m["b"]))
    if m := _AFTER.match(said):
        edge = _edge(m["a"])
        side = m["side"].lower()
        if side in ("after", "following"):
            return Part("from", start=edge, end=Part("end"), how="after")
        if side in ("below", "under", "beneath"):  # from the next line on
            return Part("from", start=edge, end=Part("end"), how="below")
        return Part("from", start=Part("top"), end=edge, how="above" if side in ("above", "over") else "before")
    if m := _ONWARDS.match(said) or _STARTING.match(said):
        return Part("from", start=_edge(m["a"]), end=Part("end"))
    if _REST.match(said):
        return Part("from", start=Part("here"), end=Part("end"))
    if _ANSWER.match(said):
        return Part("answer")
    if m := _ANSWER_OF.match(said):
        who = m["a"] or m["b"]
        return Part("answer", where="" if who.lower().startswith("the ") else who)
    if _CODE.match(said):
        return Part("code", n=next((v for k, v in _NTH.items() if re.search(rf"\b{k}\b", said, re.IGNORECASE)), 0))
    if m := _NAMED.match(said):
        nth, count = m["nth"].lower().replace("-", " "), _number(m["count"])
        n = -2 if nth in ("second last", "last but one") else -3 if nth == "third last" else _NTH[nth]
        return Part("unit", _unit(m["unit"]), n, count)
    if m := _NAMED_AFTER.match(said):
        return Part("unit", _unit(m["unit"]), _number(m["count"]))
    if _THIS_UNIT.match(said):
        m = _THIS_UNIT.match(said)
        assert m is not None
        return Part("this", _unit(m["unit"]))
    if (m := _WORDS.match(said)) and not re.match(r"(?:of|in|on|from|at|to|for|is|and|that|which)\b", m["words"], re.IGNORECASE):
        return Part("words", words=_bare(m["words"]))
    if (m := _TAIL.match(said)) and (found := part(m["part"])) and found.what not in ("words", "that"):
        return replace(found, where=_FIRST.sub("", m["where"], count=1) if not re.fullmatch(HOLDER, m["where"], re.IGNORECASE) else m["where"].lower())
    return None


# ------------------------------------------------------------- units of a text

_SHORT = re.compile(r"(?:\b(?:mr|mrs|ms|dr|prof|sr|jr|st|no|nos|vs|etc|e\.g|i\.e|eg|ie|approx|fig|inc|ltd|rs|a\.m|p\.m)|\b[A-Z])\.$", re.IGNORECASE)
_STOP = re.compile(r"[.!?…]+[\"”’)\]]*(?=\s|$)|\n")


def units(text: str, unit: str) -> list[Span]:
    """The places of all words, sentences, lines or paragraphs, without the space around them."""
    if unit == "letter":
        return [(i, i + 1) for i, c in enumerate(text) if not c.isspace()]
    if unit == "word":
        return [m.span() for m in re.finditer(r"\S+", text)]
    if unit == "line":
        return [_trimmed(text, *m.span()) for m in re.finditer(r"[^\n]+", text) if m[0].strip()]
    if unit == "paragraph":  # blocks between empty lines; without empty lines each line is one
        pattern = r"(?:[^\n]*\S[^\n]*(?:\n|$))+" if re.search(r"\S[^\n]*\n[ \t]*\n+[^\n]*\S", text) else r"[^\n]+"
        return [_trimmed(text, *m.span()) for m in re.finditer(pattern, text) if m[0].strip()]
    found, begin = [], 0
    for m in _STOP.finditer(text):
        if m[0] != "\n" and _SHORT.search(text[begin : m.end()]) and text[m.end() :].strip():
            continue
        if text[begin : m.end()].strip():
            found.append(_trimmed(text, begin, m.end()))
        begin = m.end()
    if text[begin:].strip():
        found.append(_trimmed(text, begin, len(text)))
    return found


def _trimmed(text: str, a: int, b: int) -> Span:
    while a < b and text[a].isspace():
        a += 1
    while b > a and text[b - 1].isspace():
        b -= 1
    return a, b


def around(text: str, at: int, unit: str) -> Span:
    """The unit at this place; the one before it if it lies in the space behind."""
    all_of = units(text, unit)
    if not all_of:
        raise LookupError("there is no text here")
    return next((s for s in all_of if s[0] <= at < s[1]), None) or max((s for s in all_of if s[1] <= at), default=all_of[0], key=lambda s: s[1])


# --------------------------------------------------------------- words in a text

_TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")


def _plain(token: str) -> str:
    return token.lower().replace("’", "").replace("'", "")


def places(words: str, text: str) -> list[Span]:
    """Where these words stand. Case, points and commas do not count. If they are nowhere, the place that sounds most like
    them, because a recogniser wrote them down; [] if none does."""
    wanted = [_plain(t) for t in _TOKEN.findall(words)]
    tokens = [(m.start(), m.end(), _plain(m[0])) for m in _TOKEN.finditer(text)]
    if not wanted:
        found = text.find(words.strip()) if words.strip() else -1
        return [(found, found + len(words.strip()))] if found >= 0 else []
    n, plain = len(wanted), [t[2] for t in tokens]
    exact = [(tokens[i][0], tokens[i + n - 1][1]) for i in range(len(tokens) - n + 1) if plain[i : i + n] == wanted]
    if exact or len("".join(wanted)) < 4:
        return exact
    said, first = "".join(wanted), set(wanted)
    ranked: list[tuple[float, int, int]] = []
    for size in {max(1, n - 1), n, n + 1}:
        for i in range(len(tokens) - size + 1):
            here = plain[i : i + size]
            if n > 3 and not first & set(here):
                continue
            match = SequenceMatcher(None, said, "".join(here), autojunk=False)
            if match.real_quick_ratio() > 0.75 and match.quick_ratio() > 0.75 and (r := match.ratio()) > 0.78:
                ranked.append((r, i, size))
    if not ranked:
        return []
    ranked.sort(reverse=True)
    best = ranked[0]
    rivals = [r for r in ranked[1:] if r[0] > best[0] - 0.06 and (r[1] >= best[1] + best[2] or r[1] + r[2] <= best[1])]
    kept: list[tuple[float, int, int]] = [best]
    for rival in rivals:
        if all(rival[1] >= k[1] + k[2] or rival[1] + rival[2] <= k[1] for k in kept):
            kept.append(rival)
    return sorted((tokens[i][0], tokens[i + size - 1][1]) for _, i, size in kept)


def _one(words: str, text: str) -> Span:
    found = places(words, text)
    if not found:
        raise LookupError(f"I do not find “{words[:60]}” in this text")
    if len(found) > 1:
        raise Several(words, found)
    return found[0]


def _about(words: str, text: str, unit: str) -> Span:
    """The unit that says most about something."""
    wanted = {_plain(t) for t in _TOKEN.findall(words)} - {"the", "a", "an", "of", "and", "in", "it", "is", "to"}
    ranked = []
    for span in units(text, unit):
        here = {_plain(t) for t in _TOKEN.findall(text[slice(*span)])}
        hit = sum(1 for w in wanted if w in here or len(w) > 4 and any(h.startswith(w[:-1]) or len(h) > 4 and w.startswith(h[:-1]) for h in here))
        if hit:
            ranked.append((hit, span))
    if not ranked or not wanted:
        raise LookupError(f"I find no {unit} about “{words[:60]}” in this text")
    most = max(h for h, _ in ranked)
    best = [s for h, s in ranked if h == most]
    if len(best) > 1:
        raise Several(words, best)
    return best[0]


Here = Callable[[], int | None]


def _nowhere() -> int | None:
    return None


def find(p: Part, text: str, here: Here = _nowhere, mine: Span | None = None, prose: bool = False) -> Span:
    """The place of a part. ``here``: where the cursor or the mouse is, asked only if it is needed. ``mine``: what Sky wrote.
    ``prose``: a web page, where menus and buttons are no paragraphs. LookupError says what is missing, ``Several`` that it is unclear."""
    if p.what == "all":
        return _trimmed(text, 0, len(text))
    if p.what == "mine":
        if mine is None:
            raise LookupError("I have not written anything here that is still as I wrote it")
        return mine
    if p.what == "unit":
        inside = text[slice(*mine)] if mine and p.how == "mine" else text
        shift = mine[0] if mine and p.how == "mine" else 0
        all_of = [(a + shift, b + shift) for a, b in units(inside, p.unit)]
        if prose and p.unit in ("paragraph", "sentence"):
            all_of = [s for s in all_of if len(text[slice(*s)].split()) >= (8 if p.unit == "paragraph" else 4) or p.unit == "sentence" and " " in text[slice(*s)] and text[s[1] - 1] in ".!?"] or all_of
        first = p.n - 1 if p.n > 0 else len(all_of) + p.n - (p.count - 1 if p.n == -1 else 0)
        last = first + p.count - 1
        if not all_of or first < 0 and p.count > len(all_of) or last >= len(all_of) or first < 0:
            raise LookupError(f"there {'are' if len(all_of) != 1 else 'is'} only {len(all_of)} {p.unit}{'s' if len(all_of) != 1 else ''} here")
        return all_of[first][0], all_of[last][1]
    if p.what in ("this", "here"):
        at = here()
        if at is None:
            raise LookupError("I cannot tell which place you mean. Click there first, or say the words it starts with")
        return around(text, at, p.unit) if p.what == "this" else (at, at)
    if p.what == "at":  # the user chose it from a list
        return p.n, p.count
    if p.what == "words":
        return _one(p.words, text)
    if p.what == "says":
        if p.how == "about":
            return _about(p.words, text, p.unit)
        spans = places(p.words, text)
        whole = list(dict.fromkeys(around(text, a, p.unit) for a, _ in spans))
        if p.how == "starts":
            whole = [s for s in whole if any(a - s[0] < 3 for a, _ in spans)] or whole
        if p.how == "ends":
            whole = [s for s in whole if any(0 <= s[1] - b < 3 for _, b in spans)] or whole
        if not whole:
            return _about(p.words, text, p.unit) if p.how == "has" and len(p.words.split()) > 2 else _one(p.words, text)
        if len(whole) > 1:
            raise Several(p.words, whole)
        return whole[0]
    if p.what == "from":
        assert p.start is not None and p.end is not None
        a = 0 if p.start.what == "top" else _side(p.start, text, here, mine, prose, p.how == "after")
        if p.how == "below":
            a = around(text, a, "line")[1]
        if p.end.what == "end":
            b = len(text)
        elif p.end.what == "end of":
            b = around(text, a, p.end.unit)[1]
        elif p.how in ("before", "above"):
            b = find(p.end, text, here, mine, prose)[0]
            b = around(text, b, "line")[0] if p.how == "above" else b
        else:
            try:
                b = find(p.end, text, here, mine, prose)[1]
            except Several as several:  # the first one behind the beginning is meant
                behind = [s for s in several.spans if s[1] > a]
                if not behind:
                    raise
                b = behind[0][1]
            if b <= a and p.end.what in ("words", "says"):
                raise LookupError(f"“{p.end.words[:50]}” does not come after the beginning you named")
        if b < a:
            a, b = b, a
        return _trimmed(text, a, b)
    raise LookupError("I do not know which part of the text you mean")


def _side(p: Part, text: str, here: Here, mine: Span | None, prose: bool, after: bool) -> int:
    span = find(p, text, here, mine, prose)
    return span[1] if after else span[0]


def tidy(text: str, span: Span, unit: str = "") -> Span:
    """The place that has to go so that no double space or empty line stays behind."""
    a, b = span
    if (a == 0 or text[a - 1] == "\n") and (b == len(text) or text[b] == "\n") and unit != "letter":
        if b < len(text):
            while b < len(text) and text[b] == "\n":
                b += 1
        else:
            while a > 0 and text[a - 1] == "\n":
                a -= 1
        return a, b
    if b < len(text) and text[b] == " " and (a == 0 or text[a - 1].isspace()):
        return a, b + 1
    while a > 0 and text[a - 1] == " " and (b == len(text) or text[b] in "\n .,;:!?"):
        a -= 1
    return a, b


def without(text: str, span: Span) -> str:
    return text[: span[0]] + text[span[1] :]


def shown(text: str, most: int = 44) -> str:
    """Begin and end of a text, for the answer to the user."""
    one = " ".join(text.split())
    return one if len(one) <= 2 * most + 3 else f"{one[:most].rstrip()} … {one[-most:].lstrip()}"
