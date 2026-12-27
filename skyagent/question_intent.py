"""Interpret one complete spoken turn about the current question, before ordinary command splitting."""
from __future__ import annotations

import re

_UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_NUMBERS = {word: i for i, word in enumerate(_UNITS)}
for _ten, _word in enumerate(("twenty", "thirty", "forty", "fifty"), 2):
    _NUMBERS[_word] = _ten * 10
    for _n in range(1, 10):
        _NUMBERS[f"{_word} {_UNITS[_n]}"] = _ten * 10 + _n
_COUNT = re.compile(r"\b(\d{1,4}|" + "|".join(_NUMBERS) + r") (?:multiple choice )?(?:questions?|mcqs?)\b")
_OBJECT = r"(?:questions?|mcqs?|quiz|multiple choice questions?|(?:practice|mock|mcq) (?:test|paper))"
_START = re.compile(
    r"^(?:(?:oh|hey|hi|okay|ok|first|now|so|please|uh|um|here|and|then|just|kindly|i want you to|"
    r"i need you to|you (?:need|have) to|can you|could you|would you|will you|are you able to) )*"
    r"(?:read|look|see|listen|first|you can see|answer|solve|complete|do|choose|click|select|mark|tick|pick|"
    r"take|keep|continue|start|go through|scroll|finish|attempt|find|check|tell me|what|which|is|how many|on (?:the|this) (?:page|screen|quiz))\b")
_CHOOSE = re.compile(  # "answer the correct answer", and what a recogniser makes of "tick"
    r"\b(?:click|select|choose|mark|tick|pick|take|tap|check|answer|put|enter|stick|thick|ticked|tik|tig|kick|attempt)(?: on| with)? (?:the |a )?(?:correct|right|best) (?:answer|option|choice)s?\b")
_CHOOSE_ONE = re.compile(  # said together with the word "question", so there is no doubt which options are meant
    r"\b(?:select|choose|mark|tick|pick|take) (?:the )?(?:(?:correct|right|best) ones?|answers?|options?)\b")
_SOLVE = re.compile(r"\b(?:answer(?:ing)?|solve|complete|do|choose|finish|attempt)(?: all| each| every)? (?:of )?(?:an? |the |these |this |those |my |visible |remaining |next )*(?:practice )?" + _OBJECT + r"\b")
_READ = re.compile(r"\b(?:read|see|show|tell me|look at|what is|what s|what are|is|how many|check) (?:me |out |out loud |the |this |that |my |a |current |visible |first |browser |on screen |quiz |multiple choice )*(?:question|questions|mcq|options|choices)\b")
_TO_THE_END = re.compile(r"\b(?:till|until|to|up to) the (?:very )?(?:end|last(?: one)?)\b|\b(?:go|carry|keep) on\b|\bone after (?:the other|another)\b|\bfor (?:all|every|each)\b")
_NEXT = re.compile(r"\b(?:click|press|go|move|tap|hit|choose|select)(?: on| to| over)* (?:the )?next\b|\b(?:next button|then next)\b")
_REPEAT = re.compile(r"\b(?:continue|keep|repeat|all|every|each|so on|one by one|until|quiz|mcqs|questions)\b")
_ORDER = {w: str(i) for i, w in enumerate("zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split())}
_N = r"(\d{1,3}|" + "|".join(sorted((*_NUMBERS, *_ORDER), key=len, reverse=True)) + r")(?:st|nd|rd|th)?"
_RANGE = re.compile(r"\b(?:from )?(?:the )?(?:questions? |mcqs? )?(?:number |no )?(?:the )?" + _N + r" (?:to|till|until|through|up to|and) (?:the )?(?:questions? |mcqs? )?(?:number |no )?(?:the )?" + _N + r"\b")
_ONE_ONLY = re.compile(r"\b(?:answer|solve|do|complete|attempt) (?:only |just )?(?:the )?(?:question|mcq) (?:number |no )?" + _N + r"\b")
_UNTIL = re.compile(r"\b(?:till|until|up to) (?:the )?(?:questions? |mcqs? )(?:number |no )?" + _N + r"\b|\b(?:till|until|up to) (?:the )?" + _N + r" (?:one|questions?|mcqs?)\b")
_LEAD_IN = re.compile(  # "See, I will be giving you a task. Okay, read this question …": what is said before the work is named
    r"^(?:(?:okay|ok|so|now|see|look|listen|hey|hi|well|alright|all right|sky|and|then|please|yes|yeah|uh|um|here) )*"
    r"(?:(?:i (?:will|am going to|ll|want to|shall|would like to)|i m going to) (?:be )?(?:giv(?:e|ing)|tell(?:ing)?) you (?:to do )?(?:a|one|some|this|the|another)? ?(?:new |small |simple |little )?(?:task|job|work|thing|something|quiz)s?(?: to do| now| then| here)*"
    r"|(?:here|this) is (?:a|the|your|my) (?:new )?(?:task|job|quiz)(?: for you)?|(?:do|can) you see (?:the|my|this) (?:screen|page|quiz)(?: right)?|you can see (?:the|my|this) (?:screen|page|quiz)(?: right)?)(?: |$)")
_LIKE_THAT = re.compile(r"^(?:(?:and|so|then|now|ok|okay|please|just|do) )*(?:in )?(?:like (?:that|this)|(?:the )?same (?:way|thing))(?: only| itself)? (?=\w)")  # "and like that only answer all the questions"
_ONLY_A_RANGE = re.compile(r"(?:(?:and|so|then|now|ok|okay|please|just|only|till|kill|tell|until|i mean|no) )*(?:from )?(?:the )?(?:questions?|mcqs?) (?:number |no )?" + _N + r" (?:to|till|until|through|up to) (?:the )?(?:questions? |mcqs? )?(?:number |no )?" + _N + r"(?: (?:only|please|now))*")
_IT_AND_ON = re.compile(r"\b(?:answer|solve) (?:it|this|that|them|all of them|all of these|everything)\b.{0,30}\bnext\b")
_ADVICE = re.compile(r"\b(?:how (?:do|can|should)|should i|if i|whether|why|instructions for|explain how|show me how|how to)\b")
_NO_ACTION = re.compile(r"\b(?:never|don t|dont|do not|avoid|without|no clicking|only read|read only|not click)\b")


def _number(word: str) -> int:
    return int(word) if word.isdigit() else int(_ORDER.get(word) or _NUMBERS.get(word) or 0)


def joins(running: str, words: str) -> bool:
    """"Just take the correct answer and then click next", said while all the questions are being answered: that is how it is done already."""
    now, more = interpret(running), interpret(words)
    return bool(now and more and now[0] == more[0] == "answer_choices" and now[1].get("repeat") and not more[1].keys() & {"until", "from", "limit"})


def interpret(text: str) -> tuple[str, dict[str, object]] | None:
    words = " ".join(re.findall(r"[a-z0-9]+", text.casefold()))
    while (m := _LEAD_IN.match(words)) and m.end() < len(words):
        words = words[m.end():]
    words = _LIKE_THAT.sub("", words)
    if (only := _ONLY_A_RANGE.fullmatch(words)) and 0 < (first := _number(only[1])) <= (last := _number(only[2])):  # said after "answer all the questions", or by itself
        return "answer_choices", {"repeat": True, "advance": True, "until": last, **({"from": first} if first > 1 else {})}
    if not _START.match(words) or _ADVICE.search(words) or re.match(r"(?:do|did|can) (?:i|we|they|people|students)\b", words):
        return None
    if re.search(r"\b(?:type|dictate|paste|send|write|search for) (?:the words |the text )?(?:read|choose|click|answer|solve)\b", words):
        return None
    read = bool(_READ.search(words))
    asks_answer = bool(re.search(r"\b(?:find|give me|tell me|what s|what is|which is|identify|work out) (?:the )?(?:(?:right|correct|best) )?(?:answer|option)\b", words))
    has_question = bool(re.search(r"\b" + _OBJECT + r"\b", words))
    requested = _COUNT.search(words)
    count = None
    if requested:
        count = int(requested[1]) if requested[1].isdigit() else _NUMBERS[requested[1]]
    next_step = bool(_NEXT.search(words))
    choose = bool(_CHOOSE.search(words) or has_question and _CHOOSE_ONE.search(words) or _SOLVE.search(words)
                  or re.search(r"\b(?:questions?|mcqs?|quiz)\b.{0,80}\b(?:answer|solve) (?:it|them|each|this|that)\b", words)
                  or re.search(r"\b(?:each|every) (?:question|mcq) (?:answered|solved) and\b", words)  # "answer it" is heard like that
                  or (count is not None and re.search(r"\b(?:answer|complete|finish|solve|attempt)\b", words))
                  or (has_question and asks_answer and next_step)
                  or (count is not None and re.search(r"(?:^|\b(?:please|now|then|and|you to) )do\b", words))
                  or _IT_AND_ON.search(words))
    span = _RANGE.search(words) if has_question else None
    until = _UNTIL.search(words) if span is None else None
    first, last = (_number(span[1]), _number(span[2])) if span else (0, _number(until[1] or until[2]) if until else 0)
    if not (span or until) and (one := _ONE_ONLY.search(words)):
        first = last = _number(one[1])
    asked = bool(re.match(r"(?:what|which|tell|read|give|show|find|is|how)\b", words))
    choose = choose or bool(last and not asked and re.search(r"\b(?:answer|solve|do|complete|finish|attempt)\b", words))
    if _NO_ACTION.search(words):
        return ("read_question", {}) if read and not re.match(r"(?:never|don t|do not|avoid)", words) else None
    if read and re.match(r"^(?:is|how many|what|which|can you see|see|you can see|are you able to see)\b", words) and not (_CHOOSE.search(words) or _CHOOSE_ONE.search(words) or next_step or re.search(r"\b(?:i want you to|now|then|please) (?:answer|solve|complete)\b", words)):
        return "read_question", {"suggest": True} if asks_answer else {}
    if choose:
        repeat = bool(_REPEAT.search(words) or _TO_THE_END.search(words) or (count and count > 1))
        args: dict[str, object] = {"repeat": repeat, "advance": repeat or next_step}
        if count is not None:
            args["limit"] = count
            if count == 1:
                args.update(repeat=False, advance=next_step)
        if last and last >= first:
            args.pop("limit", None)
            args.update(repeat=True, advance=True, until=last, **({"from": first} if first > 1 else {}))
        return "answer_choices", args
    if (read or (asks_answer and has_question)) and not re.search(r"\b(?:about|in my email|file|document|homework|how to)\b", words):
        return "read_question", {"suggest": True} if asks_answer else {}
    return None
