"""Working with text that is there: "remove the last sentence", "take back what you wrote", "copy from Rain is water to the
end and paste it in Notepad", "replace tomorrow with on Monday", "write see you soon in Word", "put it back".

``understood`` reads the sentence. The class does it, the same way in every program: read the whole text, find the part,
select it, read back what is selected, act, and read the text again. Nothing is changed that was not found exactly, nothing
is sent, and what was removed can be put back."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from . import apps, browse, inputs, instant, modes, names, offline, product, safety, sayings, screen, skills, spans, winapi
from .fields import Typed, boxes, in_browser, is_address, same_box, same_words, words_in
from .safety import Declined, Level, Risk, Unverified
from .spans import HOLDER, Part, Several, Span, part
from .writing import SHORT, _choice

if TYPE_CHECKING:
    from typing import Any as _Base  # the agent, whose methods are used here

    from .inputs import Control
else:
    _Base = object

KEYS = 3000  # as many arrow keys as are pressed to reach a place, in a program that does not let its text be selected otherwise
_PROGRAM = r"(?P<app>note ?pad|notebook|note ?book|(?:ms |microsoft )?word(?! ?press)|word ?pad|google docs?|one ?note|libre ?office(?: writer)?|google)"
_NEW = r"(?P<new>(?:a |an |the |my )?(?:brand )?(?:new|empty|blank|fresh|separate|another) )?(?:the |my |a |an )?"
_PLACE = rf"{_NEW}(?:{_PROGRAM}(?: (?:document|doc|file|page|window|app))?|(?P<doc>document|doc|text file|file|page))"
_WRITE_IN = re.compile(rf"(?:write|type|put|note|enter|jot)(?: down)?,? (?P<t>.+?),? (?:in|into|on|inside|to) {_PLACE}(?: (?:app|please|for me))*$", re.IGNORECASE | re.DOTALL)
_IN_WRITE = re.compile(rf"(?:in|into|on|inside) {_PLACE},? (?:please |now |just )*(?:write|type|put|note|enter)(?: down)?:? (?P<t>.+)$", re.IGNORECASE | re.DOTALL)
_MADE_UP = re.compile(r"(?:me |us )?(?:(?:a|an|some|one|two|three|four|five|few|a few|\d+|another|one more|something|anything)\b.*?\b(?:sentences?|lines?|paragraphs?|words?|poems?|stor(?:y|ies)|essays?|letters?|notes?|e-?mails?|mails?|applications?|messages?|speech|lists?|jokes?|quotes?|articles?|report|summary|code|program|script|function|recipe|plan|introduction|intro|invitation|wish(?:es)?|captions?|posts?|facts?|points?|tips|ideas|questions?|text|something|anything)\b|(?:about|on|regarding) )", re.IGNORECASE)
_THAT = re.compile(r"(?:it|that|this|them|these|those|everything|all(?: of (?:it|that|this))?|the (?:result|answer|summary|text|notes?|report|information|details|list|table|poem|letter|story))$", re.IGNORECASE)

_SPOT = rf"(?:(?:at|to|on|in|from) (?:the )?(?:very )?(?P<spot>top|beginning|start|end|bottom|last)(?: (?:of|in|on) (?:{HOLDER}|it|that|everything))?)"
_NEXT_TO = r"(?:(?:right |just )?(?P<side>after|before|below|above|under|behind|in front of) (?P<by>.+))"
_BACK = re.compile(r"(?:put|bring|get|add|write|type) (?:it|that|this|them|(?:the|that|my) (?:text|words?|sentences?|lines?|paragraphs?|part)|everything)(?: all)? back(?: (?:again|in|there|where it was))?|(?:restore|recover) (?:it|that|this|them|the (?:text|words?|sentences?|lines?|paragraphs?))|undo(?: (?:it|that|this|the (?:last )?(?:delete|deletion|deleting|removal|removing|change|edit)))?|(?:i want|give me) (?:it|that) back|undelete(?: (?:it|that))?", re.IGNORECASE)
_CLIP = re.compile(r"(?:what (?:did i|have i|did you|is|'s) (?:just )?(?:copy|copied|(?:on|in) (?:my |the )?clip ?board)|what's (?:on|in) (?:my |the )?clip ?board|(?:show|read|tell)(?: me)? (?:what (?:i|you)(?: have|'ve)? (?:just )?copied|(?:my |the )?clip ?board)|what (?:i|you) copied)", re.IGNORECASE)
_GO_BACK = re.compile(r"(?:just |no |wait |please )*go back(?: (?:or|and|then|and then) (?:just )?(?:remove|delete|erase|undo|clear|take)(?: (?:it|that|this|everything|what you wrote|it out|it back|the text|the sentence))?)?|(?:remove|delete|undo) (?:it |that )?(?:or|and) go back", re.IGNORECASE)
_SCRATCH = re.compile(r"(?:no,? )?(?:scratch|strike|drop) (?:that|it|this)(?: out)?|(?:take|get|leave) (?:that|it|this) (?:out|off|away)(?: again)?|take (?:that|it|this|what you (?:wrote|typed)|the last (?:sentence|line)) back|not that(?: one)?,? remove it", re.IGNORECASE)
_REMOVE = re.compile(r"(?:remove|delete|erase|get rid of|cross out|strike(?: out)?|scratch(?: out)?|take out|take away|wipe(?: out)?|clear|drop|cut out|backspace|take back) (?P<p>.+)", re.IGNORECASE)
_REMOVE_OUT = re.compile(r"(?:take|cut|leave|cross|strike) (?P<p>.+) (?:out|away|off|back)(?: (?:of|from) (?:it|there|the (?:text|document|page)))?", re.IGNORECASE)
_COPY = re.compile(r"(?:copy|get me a copy of|make a copy of)(?: (?:me|down|out))? (?P<p>.+?)(?: (?:to|onto|into) (?:the |my )?clip ?board| for me)?", re.IGNORECASE)
_COPY_TO = re.compile(rf"copy (?P<p>.+?) (?P<place>(?:in|into|to|onto) (?:(?:the |my |a |an |this |that )?.{{2,40}}))", re.IGNORECASE)
_CUT = re.compile(r"cut (?P<p>.+)", re.IGNORECASE)
_SELECT = re.compile(r"(?:select|highlight|mark) (?P<p>.+)", re.IGNORECASE)
_MOVE = re.compile(rf"(?:move|put|shift|bring|place) (?P<p>.+?) (?:{_SPOT}|{_NEXT_TO})", re.IGNORECASE)
_REPLACE = re.compile(r"(?:replace|substitute|swap) (?P<every>all (?:the )?|every |each )?(?P<a>.+?) (?:with|by|for) (?P<b>.+?)(?P<every2> everywhere| all over(?: the (?:text|document))?| in (?:the )?(?:whole|entire) (?:text|document))?", re.IGNORECASE | re.DOTALL)
_CHANGE = re.compile(r"(?:change|correct|turn|edit|make) (?P<every>all (?:the )?|every |each )?(?P<a>.+?) (?:to|into) (?P<b>.+?)(?P<every2> everywhere)?", re.IGNORECASE | re.DOTALL)
_INSTEAD = re.compile(r"(?:write|say|use|put|type) (?P<b>.+?) (?:instead of|in place of|rather than) (?P<a>.+)", re.IGNORECASE | re.DOTALL)
_BOLD = r"(?P<how>bold|italics?|underlined?)"
_FORMAT = re.compile(rf"(?:make|set|put|turn) (?P<p>.+?) (?:in |to |into )?{_BOLD}|(?P<verb>bold|underline|italici[sz]e|embolden) (?P<p2>.+)", re.IGNORECASE)
_ADD_AT = re.compile(rf"(?P<verb>add|insert|put|append|write|type) (?P<t>.+?),? {_SPOT}", re.IGNORECASE | re.DOTALL)
_AT_ADD = re.compile(rf"{_SPOT},? (?:please |now |just )*(?:add|insert|put|append|write|type):? (?P<t>.+)", re.IGNORECASE | re.DOTALL)
_ADD_BY = re.compile(rf"(?:add|insert|put|write|type) (?P<t>.+?),? {_NEXT_TO}", re.IGNORECASE | re.DOTALL)
_BY_ADD = re.compile(r"(?:right |just )?(?P<side>after|before|below|above|under) (?P<by>.+?),? (?:please |now |just )*(?:add|insert|put|write|type):? (?P<t>.+)", re.IGNORECASE | re.DOTALL)
_NEW_LINE = re.compile(r"(?:add|insert|start|make|begin|give me|go to|put)(?: in)? (?:a |the |another )?(?:new|next|another) (?P<unit>line|paragraph)(?:,? (?:and|then|and then|saying|with|that says) (?:(?:write|type|add|put|say)(?: down)? )?(?P<t>.+))?|(?:in|on) (?:a |the )?(?:new|next) (?P<unit2>line|paragraph),? (?:write|type|add|put) (?P<t2>.+)", re.IGNORECASE | re.DOTALL)
_ADD_MORE = re.compile(r"(?:add|insert|append) (?:the )?(?:(?:words?|text|sentence|line|phrase) )?(?P<t>[\"“].+[\"”])(?: (?:to|in|into) (?:it|the text|" + HOLDER + r"))?|(?:add|append) (?P<t2>.+?) to (?:it|that|the (?:text|document|note|letter|page))", re.IGNORECASE | re.DOTALL)
_SAYING = re.compile(r"(?:a|an|another|one more|the) (?:sentence|line|paragraph|note|text|title|heading) (?:that says|which says|saying|reading|with|called)(?: the words?| the text)?:? (?P<t>.+)", re.IGNORECASE | re.DOTALL)
_PASTE = re.compile(rf"(?:paste|insert|drop)(?: (?:it|that|this|them|everything|all of it|the (?:copied )?(?:text|part|sentences?|lines?|paragraphs?|words?|answer|code|stuff|thing)|what (?:i|you)(?: have|'ve)?(?: just)? copied|the clip ?board))?(?: (?:again|back|down|here|there|now))*(?:,? (?:{_SPOT}|{_NEXT_TO}|(?P<place>(?:in|into|on|onto|to|inside|at|under) .+?)))?(?: (?:{_SPOT.replace('?P<spot>', '?P<spot2>')}))?", re.IGNORECASE)
_PUT_COPIED = re.compile(r"(?:put|write|type|add) (?:what (?:i|you)(?: have|'ve)?(?: just)? copied|the copied (?:text|part|words?)|the clip ?board)(?: (?P<place>(?:in|into|on|onto|to|inside) .+))?", re.IGNORECASE)
_PUT_IT = re.compile(r"(?:put|write|type|add|drop|insert|enter|save|place|send) (?:it|that|this|them|everything)(?: down)? (?P<place>(?:in|into|on|onto|to|inside) .+)", re.IGNORECASE)
_BETTER = r"(?:more |less |much |a bit |a little |even |sound |in |into |as )*(?:polite(?:ly)?|formal(?:ly)?|informal(?:ly)?|friendly|friendlier|casual(?:ly)?|professional(?:ly)?|short(?:er|ly)?|long(?:er)?|brief(?:er|ly)?|simple|simpler|simply|clear(?:er|ly)?|easier|detailed|better|nicer|stronger|softer|funn(?:y|ier)|serious|correct(?:ly)?|simple (?:english|words)|plain (?:english|words)|proper english|good english|bullet points|other words|one sentence|two sentences)"
_REWORD = re.compile(
    rf"(?P<verb>rewrite|rephrase|reword|paraphrase|polish|improve|shorten|simplify|expand|lengthen|make|write|say) (?P<p>.+?)(?:,? (?:again |once more )?(?P<how>(?:in |so that it is |to be |to sound |and make it )?{_BETTER}))?"
    r"|(?:fix|correct|check)(?: (?:the|all|any))?(?: (?:spelling|grammar|grammatical|typing|typos?|mistakes?|errors?|punctuation)){1,2}(?: (?:and|&) (?:the )?(?:spelling|grammar|typos?|mistakes?|errors?|punctuation)(?: (?:mistakes?|errors?))?)?(?: (?:in|of|from) (?P<p2>.+))?"
    r"|(?:fix|correct|proofread) (?P<p3>.+)|translate (?P<p4>.+?) (?:in)?to (?P<lang>[a-z]{4,20})", re.IGNORECASE)  # fmt: skip
_CASE = re.compile(r"(?:make|put|turn|set|change|write) (?P<p>.+?) (?:in |to |into |with )?(?:all )?(?:caps|(?:upper|lower)[ -]?case|(?:capital|small|big)(?: letters?)?|capitals)(?: letters)?|capitali[sz]e (?:each|every) word (?:of|in) (?P<p2>.+)", re.IGNORECASE)
_OF_TEXT = re.compile(r"short|long|brief|polite|formal|friendl|casual|professional|simple|simpler|simply|english|bullet|other words|sentence", re.IGNORECASE)
_OPEN_WRITE = re.compile(rf"(?:open|start|launch)(?: up)? {_PLACE}(?:,? (?:and|then|and then|after that)|,),? (?:please |just )*(?:write|put(?: in(?= \w))?|note|jot)(?: down)?:? (?P<t>.+)$", re.IGNORECASE | re.DOTALL)
_THANKS = re.compile(r"\b(?<=write |.type |..say |..add |..put |.with )(?:many )?(?:thanks|thank you)(?: so much| very much)?", re.IGNORECASE)
_JOIN = re.compile(r"[.;,]\s+(?:and\s+)?(?:then\s+|after that\s+)?|\s+and\s+(?:then\s+|after that\s+)?|\s+then\s+", re.IGNORECASE)
_NO_TEXT = re.compile(r"\b(?:files?|folders?|tabs?|windows?|apps?|pictures?|photos?|images?|rows?|columns?|slides?|cells?|messages?|chats?|accounts?|e-?mails?|mails?|links?|reminders?|alarms?|timers?|events?|history|cookies)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Edit:
    """What: remove, copy, cut, select, move, replace, format, case, reword, add, newline, write, paste, back, clip, or do (another command)."""

    do: str
    part: Part | None = None
    text: str = ""
    spot: str = ""  # top, end, before, after
    by: Part | None = None  # before or after what
    place: str = ""  # the program, document or box where it goes
    new: bool = False
    every: bool = False


@dataclass(frozen=True)
class Now:
    """What was just before: the words that Sky wrote here, whether that was the last thing done, and whether something was removed."""

    words: str = ""
    just: bool = False
    taken: bool = False
    copied: bool = False
    changed: bool = False  # something was taken out of the text: what is written then goes there


def understood(task: str, now: Now) -> list[Edit] | None:
    """The steps that a sentence about text asks for; None if it is about something else."""
    task = sayings.SELECTED.sub("the selected text", task)
    if (m := _NOT_THIS.fullmatch(task.strip(" .!?"))) and f" {names.plain(m['a'])} " in f" {names.plain(now.words)} ":  # "no, I said seven, not eleven"
        return [Edit("replace", Part("words", words=m["a"].strip()), text=m["b"].strip())]
    return _understood(task, now) or (_understood(plainer, now) if names.plain(plainer := sayings.straight(task)) != names.plain(task) else None)


_NOT_THIS = re.compile(r"(?:(?:no|sorry|oh|wait)[, ]+)*(?:i (?:said|meant|mean)|it(?:'s| is| was| should be| has to be| must be)|that(?:'s| is| should be)) (?P<b>[\w' -]{1,40}?),? (?:and )?not (?P<a>[\w' -]{1,40})", re.IGNORECASE)


def _understood(task: str, now: Now) -> list[Edit] | None:
    said = " ".join(task.replace("’", "'").split())
    said = instant._clean(_THANKS.sub(lambda m: m[0].replace(" ", "\xa0"), said))  # "write thank you": here it is no politeness
    said = re.sub(r"^(?:no|oops|sorry|wait|actually|hmm|and|then|also|now)[,.]? (?=\w)", "", said, flags=re.IGNORECASE)
    steps = [replace(s, text=s.text.replace("\xa0", " ")) for s in _steps(said, now, 0) or ()]
    return steps if steps and any(s.do != "do" for s in steps) else None


def _steps(said: str, now: Now, depth: int) -> list[Edit] | None:
    """One step, or several with "and" and "then" between them. Words of the text can have an "and" too: a cut counts only if both sides are steps."""
    said = said.strip(" ,.;!?")
    if not said or depth > 5:
        return None
    if depth < 5 and not _GO_BACK.fullmatch(said):
        for m in _JOIN.finditer(said):
            left = _one(said[: m.start()], now) or _another(said[: m.start()])
            if left is None:
                continue
            then = replace(now, copied=now.copied or any(s.do in ("copy", "cut") for s in left), just=now.just or left[-1].do in ("write", "add", "paste"), changed=now.changed or left[-1].do in ("remove", "cut"))
            right = _steps(said[m.end() :], then, depth + 1)
            if right is not None and any(s.do != "do" for s in (*left, *right)):
                return [*left, *right]
    return _one(said, now) or (_another(said, now.just or now.changed) if depth else None)


_WRITES = re.compile(r"(?:please )?(?:write|type|put)(?: down)?(?: just)? (?P<t>(?!(?:a|an|the|me|it|that|this|about|down|in|to)\b).{1,200}?)(?P<instead> instead)?", re.IGNORECASE)


def _another(said: str, after: bool = False) -> list[Edit] | None:
    if (after or " instead" in said) and (m := _WRITES.fullmatch(said)):  # "delete the last line and write thank you instead"
        return [Edit("do", text=f"type {m['t']}")]
    return [Edit("do", text=said)] if instant.parse(said) is not None else None


def _named(said: str, now: Now, loose: bool = False) -> Part | None:
    """The part these words name. Bare words count only if they stand in what Sky wrote here, or if ``loose``."""
    said = re.sub(r"^(?:out |only |just )+", "", said.strip(), flags=re.IGNORECASE)
    if found := part(said):
        return found
    bare = names.plain(said)
    if bare and len(bare.split()) <= 12 and (loose or f" {bare} " in f" {names.plain(now.words)} "):
        return Part("words", words=re.sub(rf" (?:in|from|of) {HOLDER}$", "", said, flags=re.IGNORECASE).strip(" \"“”"))
    return None


def _where(m: re.Match[str]) -> dict[str, Any] | None:
    """The spot in the text: at the top, or after something. None if it names nothing."""
    d = m.groupdict()
    if spot := d.get("spot") or d.get("spot2"):
        return {"spot": "top" if spot.lower() in ("top", "beginning", "start") else "end"}
    if d.get("side"):
        by = part(d["by"]) or Part("words", words=d["by"].strip(" \"“”"))
        return {"spot": "before" if d["side"].lower() in ("before", "above", "in front of") else "after", "by": by, "new": d["side"].lower() in ("below", "under", "above")}
    return {}


def _place(said: str | None) -> tuple[str, bool]:
    """(the program or box, whether a new document is meant)."""
    bare = re.sub(r"^(?:in|into|on|onto|to|inside|at|under) ", "", (said or "").strip(), flags=re.IGNORECASE)
    if m := re.fullmatch(_PLACE, bare, re.IGNORECASE):
        return _program(m["app"] or "notepad"), bool(m["new"]) or bool(m["doc"])
    return re.sub(r"^(?:the|my|a|an) ", "", bare, flags=re.IGNORECASE), False


def _program(name: str) -> str:
    low = name.lower().replace(" ", "")
    return "word" if low in ("word", "msword", "microsoftword") else "notepad" if low in ("notepad", "notebook") else "google docs" if low.startswith("googledoc") else name.lower()


def _written(text: str) -> str:
    text = text.strip()
    if m := _SAYING.fullmatch(text):
        text = m["t"]
    return text.strip(" \"“”") if text[:1] in "\"“" else text


def _one(said: str, now: Now) -> list[Edit] | None:
    said = said.strip(" ,.;!?")
    if now.taken and _BACK.fullmatch(said):
        return [Edit("back")]
    if _CLIP.fullmatch(said):
        return [Edit("clip")]
    if now.just and _GO_BACK.fullmatch(said):
        return [Edit("remove", Part("mine", how="" if re.search(r"remov|delet|eras|undo|clear|take", said, re.IGNORECASE) else "ask"))]
    if _SCRATCH.fullmatch(said) and (now.just or re.search(r"\b(?:scratch|strike)\b", said, re.IGNORECASE) or now.words and "back" in said.lower()):
        return [Edit("remove", Part("mine"))]
    if made := _adding(said, now):
        return made
    if m := _PASTE.fullmatch(said):
        where, (place, new) = _where(m), _place(m["place"])
        if place.lower() in ("here", "there", "it", "this"):
            place = ""
        return [Edit("paste", place=place, new=new, spot=str((where or {}).get("spot", "")), by=(where or {}).get("by"))] if place or where or now.copied else None  # only "paste it": the keys do that
    if m := _PUT_COPIED.fullmatch(said):
        place, new = _place(m["place"])
        return [Edit("paste", place=place, new=new)]
    if now.copied and (m := _PUT_IT.fullmatch(said)):
        place, new = _place(m["place"])
        return [Edit("paste", place=place, new=new)]
    if (m := _MOVE.fullmatch(said)) and (p := _named(m["p"], now)) and p.what not in ("all", "answer", "code") and (p.what != "that" or now.just):
        return [Edit("move", p, **{k: v for k, v in (_where(m) or {}).items() if k != "new"})]
    if (m := _REPLACE.fullmatch(said)) and not _THAT.match(m["a"]) and not _NO_TEXT.search(m["a"]) and (p := _named(m["a"], now, loose=len(m["a"].split()) <= 8)) and p.what not in ("that", "all", "answer", "code"):
        return [Edit("replace", p, text=_written(m["b"]), every=bool(m["every"] or m["every2"]))]
    if (m := _INSTEAD.fullmatch(said)) and (p := _named(m["a"], now)) and p.what not in ("that", "all", "answer", "code"):
        return [Edit("replace", p, text=_written(m["b"]))]
    if (m := _FORMAT.fullmatch(said)) and (p := _named(m["p"] or m["p2"], now)) and p.what in ("unit", "says", "words", "from", "this", "mine"):
        how = (m["how"] or m["verb"]).lower()
        return [Edit("format", p, text="ctrl+b" if "bold" in how else "ctrl+i" if how.startswith("ital") else "ctrl+u")]
    if (m := _CASE.fullmatch(said)) and (p := _named(m["p"] or m["p2"] or "it", now)) and p.what not in ("answer", "code"):
        low = said.lower()
        return [Edit("case", Part("all", how="here") if p.what in ("that", "mine") and not now.just else Part("mine") if p.what == "that" else p, text="lower" if re.search("lower|small|no cap", low) else "title" if "each" in low or "every" in low else "upper")]
    if better := _rewording(said, now):
        return better
    if (m := _CHANGE.fullmatch(said)) and not _THAT.match(m["a"]) and (p := _named(m["a"], now)) and p.what not in ("that", "all", "answer", "code", "mine"):
        return [Edit("replace", p, text=_written(m["b"]), every=bool(m["every"] or m["every2"]))]
    if m := _REMOVE.fullmatch(said) or _REMOVE_OUT.fullmatch(said):
        p = _named(m["p"], now)
        if p is None or p.what in ("all", "answer", "code") or p.what == "that" and not now.just or p.what == "mine" and not now.words:
            return None  # what else can be deleted is asked elsewhere
        return [Edit("remove", Part("mine") if p.what == "that" else p)]
    if (m := _COPY_TO.fullmatch(said)) and (p := _named(m["p"], now)) and not _NO_TEXT.search(m["place"]) and part(f"everything from here {m['place']}") != part("everything from here to the end") and (p.what != "from" or p.end != Part("end") or not re.search(r"\bstart|\bbegin|\bfrom\b", m["p"], re.IGNORECASE)):
        place, new = _place(m["place"])
        return [Edit("copy", p), Edit("paste", place=place, new=new)]
    if (m := _COPY.fullmatch(said)) and (p := _named(m["p"], now)):
        return [Edit("copy", p)]
    if (m := _CUT.fullmatch(said)) and (p := _named(m["p"], now)) and p.what not in ("that", "answer", "code"):
        return [Edit("cut", p)]
    if (m := _SELECT.fullmatch(said)) and (p := _named(m["p"], now)) and p.what in ("unit", "says", "words", "from", "this", "mine") and (said.lower().startswith("select") or p.what != "words"):
        return [Edit("select", p)]
    return None


def _adding(said: str, now: Now) -> list[Edit] | None:
    for pattern in (_NEW_LINE, _AT_ADD, _ADD_AT, _BY_ADD, _ADD_BY, _WRITE_IN, _IN_WRITE, _OPEN_WRITE, _ADD_MORE):
        m = pattern.fullmatch(said)
        if m is None:
            continue
        d = m.groupdict()
        text = d.get("t") or d.get("t2") or ""
        if pattern is _NEW_LINE:
            return [Edit("newline", text=_written(text), new=(d["unit"] or d["unit2"]).lower() == "paragraph")]
        if _THAT.match(text) or part(text) and part(text).what not in ("words",):  # type: ignore[union-attr]
            continue
        if pattern is _ADD_AT and d["verb"].lower() == "type" and not re.search(rf"\b(?:of|in|on) {HOLDER}$", said, re.IGNORECASE):
            continue  # typed words are kept exactly: "type see you at the end"
        if _NO_TEXT.search(text) and pattern in (_ADD_AT, _ADD_BY, _ADD_MORE) and not re.search(r"[\"“]", text):
            continue
        made_up = bool(_MADE_UP.match(text)) and not _SAYING.fullmatch(text)
        if pattern in (_WRITE_IN, _IN_WRITE, _OPEN_WRITE):
            if made_up:
                return None  # a text that has to be thought of first: there is a way for that
            if d["doc"] and not d["new"]:
                return None if pattern is _WRITE_IN else [Edit("write", text=_written(text), spot="end")]
            return [Edit("write", text=_written(text), place=_program(d["app"] or "notepad"), new=bool(d["new"]))]
        if pattern is _ADD_MORE:
            return [Edit("add", text=_written(text), spot="end", every=made_up)]
        where = _where(m)
        assert where is not None
        if pattern in (_ADD_BY, _BY_ADD) and where["by"].what == "words" and not re.search(r"[\"“]", d["by"]) and f" {names.plain(d['by'])} " not in f" {names.plain(now.words)} ":
            return None  # "put the milk after the eggs"
        return [Edit("add", text=_written(text), every=made_up, **where)]
    return None


def _rewording(said: str, now: Now) -> list[Edit] | None:
    m = _REWORD.fullmatch(said)
    if m is None:
        return None
    verb, how = (m["verb"] or "").lower(), (m["how"] or "").strip()
    if verb in ("make", "write", "say") and not how:
        return None
    p = _named(m["p"] or m["p2"] or m["p3"] or m["p4"] or "it", now)
    if p and p.what in ("that", "all") and not now.just and (not verb and not m["p3"] and not m["p4"] or _OF_TEXT.search(how)):
        p = Part("all", how="here")  # nothing was written just now: what is selected, else what stands in the box
        now = replace(now, just=True)
    if p is None or p.what in ("answer", "code") or p.what in ("that", "mine", "all") and not now.just:
        return None
    job = f"translate it into {m['lang'].title()}" if m["lang"] else "correct the spelling, the grammar and the punctuation, and change nothing else" if not verb else f"{verb} it {how}".strip()
    return [Edit("reword", Part("mine") if p.what == "that" else p, text=job)]


# ------------------------------------------------------------------- doing it


@dataclass
class _Text:
    """The text that is worked on: a box that can be written in, or a page that can only be read."""

    window: int
    text: str
    box: screen.Element | None = None
    passage: Any = None
    observation: Any = None
    page: bool = False


@dataclass
class _Taken:
    window: int
    box: screen.Element | None
    before: str
    after: str
    mine: list[Typed]


class Editing(_Base):
    """Mixed into the agent."""

    _expected: int
    _mine: list[Typed]
    _typed: Typed
    _seen: Any

    def _start_editing(self) -> None:
        self._taken: _Taken | None = None  # the last change, to put it back
        self._edited = 0.0  # when a text was changed last
        self._copied_at = 0.0  # when something was copied for the user
        self._run_began = self._run_before = 0.0  # when this instruction and the one before it began
        self._in_run = False
        self._result_time = 0.0
        self._result_at = -1  # the count of the clipboard when I made my last text: a larger one means that something was copied since

    # ------------------------------------------------------------ understanding

    def _text_now(self) -> Now:
        window = self.host.target_window() or winapi.root_window(winapi.foreground_window())
        here = [t for t in self._mine if t.window == window and t.text.strip()]
        last = max([self._typed.at if self._typed.window == window else 0.0, self._edited, *(t.at for t in here)])
        before = self._run_before if self._in_run else self._run_began  # the instruction before the one that is asked about
        taken = self._taken is not None and self._taken.window == window and self._edited >= before
        return Now("\n".join(t.text for t in here[-6:]), bool(here) and last >= before > 0, taken, self._copied_at >= before > 0)

    def about_text(self, words: str) -> bool:
        """Is this about words that were written, although it could be a command by itself? "Go back" after "type …"."""
        return self.mode == modes.DRIVE and not product.ONLINE_AI and bool(self._text_work(words))

    def _text_work(self, task: str) -> list[Edit] | None:
        return understood(task, self._text_now())

    # ---------------------------------------------------------------- doing it

    def _edit_text(self, edits: list[Edit], control: Control, steps: list[str]) -> Any:
        from .agent import RunResult

        said: list[str] = []
        self._expected = self._expected or self.host.target_window() or winapi.root_window(winapi.foreground_window())
        for edit in edits:
            control.checkpoint()
            if edit.do == "do":
                result = self._run_instant(instant.parse(edit.text) or [], control, steps)
                said.append(result.summary)
                if not result.success:
                    return RunResult(" ".join(said), False, steps)
                self._expected = self._opened or winapi.root_window(winapi.foreground_window()) or self._expected
                continue
            if self.settings.ask_before_every_action and edit.do != "clip":
                self._confirm(Risk(Level.ALLOW, f"{edit.do} text"))
            if edit.do in ("copy", "cut"):
                self._copied_at = time.monotonic()
            self.host.status({"copy": "Copying…", "paste": "Pasting…", "reword": "Writing…", "write": "Writing…"}.get(edit.do, "Editing…"))
            try:
                done = str(getattr(self, f"_text_{edit.do}")(edit, control))
            finally:
                self._seen = None  # the screen is another one now
            said.append(done[:1].upper() + done[1:].rstrip(".") + ".")
            steps.append(done)
        return RunResult(" ".join(said), True, steps)

    def _own_box(self, control: Control) -> _Text:
        """The box whose words can be changed: the one with the cursor, or the one I wrote into last."""
        for tries in range(4):
            now = self._observe()
            box, words = self._unsent(now)
            if box is None and now.focused is not None and not is_address(now.focused, now) and words_in(now.focused, now):
                box, words = now.focused, words_in(now.focused, now)
            if (box is None or not (words or "").strip()) and (other := self._written_elsewhere(now, box)):
                box, words = other[0], words_in(other[0], now)
            if box is not None and (words or "").strip() or tries == 3:
                break
            control.sleep(0.2)
        if box is not None and _only_read(box, now):
            box = None
        if safety.runs_commands(now):
            raise LookupError("this window takes commands. I do not change its text")
        if box is None or box.password or safety.is_secret(box, now):
            raise LookupError("I see no text here that I can change. Click into it first")
        if box.kind != "document":
            box = self._into(box, control)
        elif not box.focused and now.focused_text is None:
            box = self._into(box, control)
        there = screen.passage(now.window.hwnd, box)
        text = there.text if there and (there.text.strip() or not (words or "").strip()) else screen.whole_text(now.window.hwnd, box) or words or ""
        return _Text(now.window.hwnd, text.replace("\r\n", "\n").replace("\r", "\n"), box, there, now)

    def _page_text(self) -> _Text:
        """What can be read here and not changed: a web page, a document, an answer."""
        now = self._observe()
        there = screen.passage(now.window.hwnd, None)
        if there and there.text.strip():
            return _Text(now.window.hwnd, there.text, None, there, now, True)
        text = now.focused_text or "\n".join(t for _, t in now.texts) or now.page_text
        if not text.strip():
            raise LookupError("I cannot read any text in this window")
        return _Text(now.window.hwnd, text.replace("\r\n", "\n").replace("\r", "\n"), None, None, now, True)

    def _mine_in(self, there: _Text, everything: bool = False) -> Span | None:
        """What I wrote into this box last, if it still stands there."""
        if there.box is None:
            return None
        found: Span | None = None
        for typed in reversed(self._mine):
            if typed.window != there.window or typed.box is None or not same_box(typed.box, there.box) or not typed.text.strip():
                continue
            wanted = typed.text.replace("\r\n", "\n").strip()
            limit = found[0] if found else len(there.text)
            at = there.text.rfind(wanted, 0, limit)
            span = (at, at + len(wanted)) if at >= 0 else next((s for s in reversed(spans.places(wanted, there.text)) if s[1] <= limit), None)
            if span is None:
                break
            if found and there.text[span[1] : found[0]].strip():
                break
            found = (span[0], found[1] if found else span[1])
            if not everything:
                break
        return found

    def _find_part(self, p: Part, there: _Text) -> Span:
        """The place of the part. If it is there several times, the user says which one."""
        def here() -> int | None:
            if there.passage is None:
                return len(there.text) if there.box is not None else None
            chosen = there.passage.selection()
            if chosen and (there.box is not None or chosen[0] != chosen[1]):
                return int(chosen[0])
            at = there.passage.at(*winapi.cursor_pos()) if there.page else None
            return at

        mine = self._mine_in(there, bool(re.search(r"\b(?:everything|all)\b", self._request, re.IGNORECASE))) if there.box is not None else None
        for _ in range(3):
            try:
                a, b = spans.find(p, there.text, here, mine, prose=there.page)
                if a == b:
                    raise LookupError("there is nothing at that place")
                return a, b
            except Several as several:
                p = _pinned(p, several, self._which_place(several, there.text))
        raise LookupError("I am not sure which part you mean. Say the words it starts with")

    def _which_place(self, several: Several, text: str) -> Span:
        shown = []
        for a, b in several.spans[:8]:
            before, after = text[max(0, a - 25) : a].split("\n")[-1], text[b : b + 25].split("\n")[0]
            shown.append(" ".join(f"{before}{text[a:b][:50]}{after}".split()))
        answer = self.host.ask(f"{several}. Which one?\n" + "\n".join(f"{i}. … {s} …" for i, s in enumerate(shown, 1)) + "\nSay the number, or “the last”.") or ""
        n = _choice(answer, len(shown), shown)
        if not n:
            raise Declined("I changed nothing.", final=True)
        self._ensure_target()
        return several.spans[n - 1]

    def _choose(self, there: _Text, span: Span, control: Control) -> None:
        """Select exactly this part, and make sure that it is what is selected."""
        a, b = span
        if there.passage is not None and there.passage.select(a, b):
            return
        if there.box is None:
            raise LookupError("this program does not let me select its text")
        if min(b, len(there.text) - a) > KEYS:
            raise LookupError("this text is too long to select it here")
        want, before = there.text[a:b], inputs.clipboard_text()
        if b > len(there.text) - a:  # the shorter way, from the end
            inputs.press("ctrl+end", control)
            inputs.press("left", control, len(there.text) - b) if b < len(there.text) else None
            inputs.press("shift+left", control, b - a)
        else:
            inputs.press("ctrl+home", control)
            inputs.press("right", control, a) if a else None
            inputs.press("shift+right", control, b - a)
        count = inputs.clipboard_count()
        inputs.press("ctrl+c", control)
        self._wait_for_copy(count, control)
        got = inputs.clipboard_text()
        if before is not None:
            inputs.to_clipboard(before)
        if not same_words(got or "", want):
            inputs.press("right", control)
            raise LookupError("I could not select exactly this part, so I changed nothing")

    @staticmethod
    def _wait_for_copy(count: int, control: Control) -> bool:
        for _ in range(12):
            if inputs.clipboard_count() != count:
                return True
            control.sleep(0.05)
        return False

    def _reads(self, there: _Text, want: str, control: Control) -> str | None:
        """None if the box says now what it should; else what it says."""
        text = ""
        for _ in range(10):
            control.sleep(0.1)
            now = self._observe()
            if now.window.hwnd != there.window:
                break
            box = next((e for e in now.elements if there.box is not None and same_box(e, there.box)), None)
            box = box or now.focused
            fresh = screen.passage(there.window, box) if box is not None else None
            text = ("" if box is not None and words_in(box, now) == "" else fresh.text if fresh else box is not None and screen.whole_text(there.window, box) or words_in(box, now) or "").replace("\r\n", "\n").replace("\r", "\n")
            if _same_lines(text, want):
                return None
        return text

    def _changed(self, there: _Text, after: str, control: Control, what: str) -> None:
        """See that the change arrived, and keep the way back."""
        mine, self._edited = list(self._mine), time.monotonic()
        wrong = self._reads(there, after, control)
        if wrong is not None:
            raise Unverified(f"I tried to {what}, but the text does not look as it should. Please check it, or say “undo”")
        self._taken = _Taken(there.window, there.box, there.text, after, mine)
        self._typed = Typed("", 0.0, there.window, there.box)

    # -------------------------------------------------------------- the actions

    def _text_remove(self, edit: Edit, control: Control) -> str:
        assert edit.part is not None
        if edit.part.how == "ask" and in_browser(self._observe()):  # "go back", after writing on a page
            answer = self.host.ask("Shall I remove what I wrote, or go back a page?\n1. Remove what I wrote\n2. Go back a page") or ""
            n = _choice(answer, 2, ["remove what I wrote", "go back a page"]) or (1 if re.search(r"\b(?:remove|delete|wrote|text|yes)\b", answer, re.IGNORECASE) else 2 if re.search(r"\bpage\b", answer, re.IGNORECASE) else 0)
            if not n:
                raise Declined("I left everything as it is.", final=True)
            self._ensure_target()
            if n == 2:
                inputs.press("alt+left", control)
                return "went back a page"
        there = self._own_box(control)
        span = self._find_part(edit.part, there)
        gone = self._cut_away(there, span, edit.part, control)
        return f"removed “{spans.shown(gone)}”. Say “put it back” if you want it again"

    def _cut_away(self, there: _Text, span: Span, p: Part, control: Control) -> str:
        gone = there.text[slice(*span)]
        mine = self._mine_in(there, True)
        if len(gone) > SHORT and not (mine and mine[0] <= span[0] and span[1] <= mine[1]):
            self._confirm(Risk(Level.ALLOW, f"removes {len(gone)} characters: “{spans.shown(gone, 120)}”"))
            self._ensure_target()
        wide = spans.tidy(there.text, span, p.unit)
        try:
            self._choose(there, wide, control)
        except LookupError:
            if wide == span:
                raise
            wide = span  # some programs do not select the empty line behind it
            self._choose(there, wide, control)
        self._ensure_target()
        inputs.press("backspace", control)
        after = spans.without(there.text, wide)
        self._changed(there, after, control, "remove it")
        kept = []
        for typed in self._mine:  # what I wrote and what is gone now is not mine any more
            if typed.window == there.window and typed.box is not None and there.box is not None and same_box(typed.box, there.box) and typed.text.strip() and typed.text.replace("\r\n", "\n").strip() not in after:
                left = typed.text.replace(gone, "").strip()
                if left and left != typed.text.strip() and left in after:
                    kept.append(replace(typed, text=left))
                continue
            kept.append(typed)
        self._mine = kept
        return gone

    def _text_back(self, edit: Edit, control: Control) -> str:
        """Undo the last change to a text, with the program's own undo, until the text is as it was."""
        taken = self._taken
        if taken is None:
            raise LookupError("I have not removed anything here")
        there = self._own_box_again(taken, control)
        if not same_words(there.text, taken.after):
            raise LookupError("the text has been changed since, so I put nothing back. Press Ctrl+Z to undo step by step")
        seen = there.text
        for _ in range(12):
            inputs.press("ctrl+z", control)
            wrong = self._reads(replace(there), taken.before, control) if seen else None
            if wrong is None:
                self._mine, self._taken, self._edited = taken.mine, None, time.monotonic()
                return "it is as it was before"
            if wrong == seen and not same_words(wrong, taken.after):
                break
            seen = wrong
        raise Unverified("I pressed undo, but the text is not quite as it was. Please check it")

    def _own_box_again(self, taken: _Taken, control: Control) -> _Text:
        now = self._observe()
        found = [e for e in (*boxes(now), *([now.focused] if now.focused else [])) if taken.box is not None and same_box(e, taken.box)]
        box = found[0] if found else now.focused
        if box is None:
            raise LookupError("I do not find that text any more")
        if not box.focused:
            box = self._into(box, control)
        there = screen.passage(now.window.hwnd, box)
        text = there.text if there else screen.whole_text(now.window.hwnd, box) or words_in(box, now) or ""
        return _Text(now.window.hwnd, text.replace("\r\n", "\n").replace("\r", "\n"), box, there, now)

    def _text_copy(self, edit: Edit, control: Control) -> str:
        assert edit.part is not None
        p = edit.part
        if p.where and not re.fullmatch(HOLDER, p.where, re.IGNORECASE) or re.search(r"notepad", p.where):
            self._go_to_source(p.where, control)
        if p.what == "that":
            return self._copy_that(control)
        if p.what == "answer":
            return self._copied(self._last_answer(control), control)
        if p.what == "code":
            return self._copied(self._code_here(p), control)
        there, span = self._where_is(p, control)
        text = there.text[slice(*span)]
        if p.what == "all" and there.page and in_browser(there.observation):
            return self._copied(browse.main_text(there.text, "", 200_000).strip() or text, control)
        with_look = there.passage is not None and there.passage.select(*span)
        if with_look and not safety.runs_commands(there.observation):  # its own copy keeps bold words and tables
            count = inputs.clipboard_count()
            inputs.press("ctrl+c", control)
            if self._wait_for_copy(count, control) and same_words(inputs.clipboard_text() or "", text):
                return self._copied(text, control, there=True)
        return self._copied(text, control)

    def _copied(self, text: str, control: Control, there: bool = False) -> str:
        text = re.sub("[\u200b-\u200f\ufeff]", "", text).strip("\n")
        if not text.strip():
            raise LookupError("there is no text to copy")
        if not there and not inputs.to_clipboard(text):
            raise RuntimeError("another program is using the clipboard. Please say it once more")
        words = len(text.split())
        return f"copied {words} word{'s' if words != 1 else ''}: “{spans.shown(text)}”"

    def _copy_that(self, control: Control) -> str:
        """What is selected; else what I wrote or said last, or the answer on the page."""
        now = self._observe()
        if not safety.runs_commands(now) or screen.selected_text_length() > 0:
            count = inputs.clipboard_count()
            inputs.press("ctrl+c", control)
            if self._wait_for_copy(count, control):
                got = inputs.clipboard_text()
                return f"copied “{spans.shown(got)}”" if got and got.strip() else "copied it"
        with_words = self._text_now()
        if with_words.just:
            there = self._own_box(control)
            if span := self._mine_in(there):
                return self._copied(there.text[slice(*span)], control)
        if self.results and time.monotonic() - self._result_time < 600:
            return self._copied(self.results[f"R{len(self.results)}"], control)
        try:
            return self._copied(self._last_answer(control), control)
        except LookupError:
            raise LookupError("nothing is selected, so I copied nothing. Say what: “copy the last answer”, “copy the second paragraph”, or “copy from … to …” with the first and last words") from None

    def _where_is(self, p: Part, control: Control) -> tuple[_Text, Span]:
        """The part in the box with the cursor, else on the page."""
        now = self._observe()
        problem: LookupError | None = None
        focused = now.focused
        if focused is not None and not is_address(focused, now) and not _only_read(focused, now) and (words_in(focused, now) or "").strip() and not safety.is_search_field(focused) or focused is None and now.focused_text and not in_browser(now):
            there = self._own_box(control)
            try:
                return there, self._find_part(p, there)
            except LookupError as no:
                problem = no
        page = self._page_text()
        try:
            a, b = self._find_part(p, page)
            if p.what == "from" and p.end == Part("end"):  # the end of what is written there, not of the buttons below it
                b = _end_of_words(page.text, a, {e.name for e in now.elements if e.kind != "document"})
            return page, (a, b)
        except LookupError as no:
            raise (problem if problem is not None and p.what not in ("words", "says", "from") else no) from None

    def _go_to_source(self, name: str, control: Control) -> None:
        """"Copy the answer from ChatGPT": to that tab or window, if it is not in front."""
        front = self._observe().window.title
        if names.plain(name).replace(" ", "") in names.plain(front).replace(" ", ""):
            return
        self._do_switch_window({"title": name}, None, control)
        control.sleep(0.4)
        self._expected = self._opened or winapi.root_window(winapi.foreground_window())

    def _last_answer(self, control: Control, kept: bool = True) -> str:
        """The last answer in a chat with an AI or a person: by the site's own copy button, else by the lines that say who speaks."""
        now = self._observe()
        whole = [e for e in now.elements if e.kind == "button" and re.fullmatch(r"copy (?:response|answer|message|reply|text|output)", e.name.strip(), re.IGNORECASE)]
        mine = [e for e in now.elements if re.fullmatch(r"(?:edit|copy) (?:message|prompt)|you said:?", e.name.strip(), re.IGNORECASE)]
        if whole and not any(m is not whole[-1] and m.rect.top > max(e.rect.top for e in whole) for m in mine if m not in whole):
            button = max(whole, key=lambda e: e.rect.top)
            count = inputs.clipboard_count()
            self.host.point(*button.center)
            inputs.click(button.center[0], button.center[1], control)
            if self._wait_for_copy(count, control) and (got := inputs.clipboard_text()) and got.strip():
                return got
        try:
            page, controls = self._page_text(), {e.name for e in now.elements if e.kind != "document"}
            if answer := last_answer(page.text, controls) or answer_below(page.text, str(getattr(self, "_asked", "")), controls):
                return answer
        except LookupError:
            pass
        if kept and self.results and not (in_browser(now) and _CHATS.search(now.window.title)):
            return self.results[f"R{len(self.results)}"]
        raise LookupError("I cannot tell where the last answer begins here. Say “copy from … to the end” with its first words")

    def _code_here(self, p: Part) -> str:
        blocks = [b for b in self._observe().blocks.values() if b.strip()]
        if not blocks:
            raise LookupError("I see no block of code here")
        if len(blocks) == 1 or p.n:
            return blocks[0] if len(blocks) == 1 else blocks[p.n if p.n < 0 else min(p.n, len(blocks)) - 1]
        shown = [" ".join(b.split())[:60] for b in blocks[:8]]
        answer = self.host.ask(f"There are {len(blocks)} pieces of code. Which one?\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(shown, 1))) or ""
        n = _choice(answer, len(shown), shown)
        if not n:
            raise Declined("I copied nothing.", final=True)
        self._ensure_target()
        return blocks[n - 1]

    def _text_cut(self, edit: Edit, control: Control) -> str:
        assert edit.part is not None
        there = self._own_box(control)
        span = self._find_part(edit.part, there)
        text = there.text[slice(*span)]
        told = self._copied(text, control)
        self._cut_away(there, span, edit.part, control)
        return told.replace("copied", "cut", 1)

    def _text_select(self, edit: Edit, control: Control) -> str:
        assert edit.part is not None
        there, span = self._where_is(edit.part, control)
        self._choose(there, span, control)
        return f"selected “{spans.shown(there.text[slice(*span)])}”"

    def _text_format(self, edit: Edit, control: Control) -> str:
        assert edit.part is not None
        there = self._own_box(control)
        span = self._find_part(edit.part, there)
        self._choose(there, span, control)
        inputs.press(edit.text, control)
        return f"made “{spans.shown(there.text[slice(*span)])}” {({'ctrl+b': 'bold', 'ctrl+i': 'italic'}).get(edit.text, 'underlined')}"

    def _text_replace(self, edit: Edit, control: Control) -> str:
        assert edit.part is not None
        there = self._own_box(control)
        if edit.every and edit.part.what == "words":
            found = spans.places(edit.part.words, there.text)
            if not found:
                raise LookupError(f"I do not find “{edit.part.words[:60]}” in this text")
        else:
            found = [self._find_part(edit.part, there)]
        old, original = there.text[slice(*found[0])], there
        for a, b in reversed(found[:60]):  # from the end, so that the places before stay where they are
            new = edit.text
            if there.text[b - 1 : b] in ".!?" and new[-1:] not in ".!?" and edit.part.what in ("unit", "says", "this"):
                new += there.text[b - 1 : b]
            self._put_in_place(there, (a, b), new, control)
            after = there.text[:a] + new + there.text[b:]
            if len(found) > 1:
                there = self._own_box(control)
        wrong = self._reads(original, after, control)
        if wrong is not None:
            raise Unverified("I tried to change it, but the text does not look as it should. Please check it, or say “undo”")
        self._taken, self._edited = _Taken(original.window, original.box, original.text, after, list(self._mine)), time.monotonic()
        self._mine = [replace(t, text=re.sub(re.escape(old), lambda _: edit.text, t.text)) if old in t.text else t for t in self._mine]
        return f"changed “{spans.shown(old)}” to “{spans.shown(edit.text)}”" + (f" in {len(found)} places" if len(found) > 1 else "")

    def _put_in_place(self, there: _Text, span: Span, new: str, control: Control) -> None:
        self._confirm(safety.for_typing(there.box, new, there.observation))
        self._choose(there, span, control)
        self._ensure_target()
        inputs.type_text(new, control, soft_breaks=safety.breaks_would_send(there.box, there.observation))

    def _text_reword(self, edit: Edit, control: Control) -> str:
        """"Rewrite the last sentence more politely": the AI writes, and the words go where the old ones were."""
        assert edit.part is not None
        there = self._own_box(control)
        chosen = there.passage.selection() if edit.part == Part("all", how="here") and there.passage is not None else None
        span = (int(chosen[0]), int(chosen[1])) if chosen and chosen[0] != chosen[1] else self._find_part(edit.part, there)
        old = there.text[slice(*span)]
        new = offline.reworded(self._writes(control), old, edit.text)
        if not new or same_words(new, old):
            return f"“{spans.shown(old)}” is fine as it is"
        self._ensure_target()
        self._put_in_place(there, span, new, control)
        after = there.text[: span[0]] + new + there.text[span[1] :]
        self._changed(there, after, control, "change it")
        self._mine = [replace(t, text=t.text.replace(old, new)) if old in t.text else t for t in self._mine]
        return f"it says now: “{spans.shown(new, 90)}”. Say “put it back” for the old words"

    def _text_case(self, edit: Edit, control: Control) -> str:
        """Capital or small letters: nothing to think about, so no AI is asked."""
        assert edit.part is not None
        there = self._own_box(control)
        chosen = there.passage.selection() if edit.part == Part("all", how="here") and there.passage is not None else None
        span = (int(chosen[0]), int(chosen[1])) if chosen and chosen[0] != chosen[1] else self._find_part(edit.part, there)
        old = there.text[slice(*span)]
        new = old.lower() if edit.text == "lower" else re.sub(r"\b[a-z]", lambda m: m[0].upper(), old) if edit.text == "title" else old.upper()
        if new == old:
            return f"“{spans.shown(old)}” is written like that already"
        self._put_in_place(there, span, new, control)
        self._changed(there, there.text[: span[0]] + new + there.text[span[1] :], control, "change it")
        self._mine = [replace(t, text=t.text.replace(old, new)) if old in t.text else t for t in self._mine]
        return f"it says now: “{spans.shown(new, 90)}”"

    def _writes(self, control: Control) -> Callable[[str, str, int], str]:
        """Who finds new words: the task AI, which writes better, else the small one."""
        mind = self._reader(1, "text") if self._task_brain() else None
        self._ensure_target()
        if mind is None and not self._thinks():
            raise LookupError("for new words I need the AI. See Settings")

        def ask(system: str, job: str, most: int) -> str:
            if mind is None:
                return offline._ask(self.brain, system, job, most, lambda: control.stopped)
            form = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
            return str(mind.decide([{"role": "system", "content": system}, {"role": "user", "content": job}], form, lambda: control.stopped, most + 60)["text"])

        return ask

    def _text_move(self, edit: Edit, control: Control) -> str:
        assert edit.part is not None
        there = self._own_box(control)
        original, mine = there, list(self._mine)
        text = self._cut_away(there, self._find_part(edit.part, there), edit.part, control)
        there = self._own_box(control)
        after = self._insert(there, text, edit, control, line=edit.part.unit in ("line", "paragraph"))
        self._taken = _Taken(original.window, original.box, original.text, after, mine)
        self._mine = mine
        return f"moved “{spans.shown(text)}” " + ({"top": "to the top", "end": "to the end"}.get(edit.spot) or f"{edit.spot} the place you named")

    def _text_add(self, edit: Edit, control: Control) -> str:
        there = self._own_box(control)
        text = edit.text
        if edit.every:  # "add a sentence about rain": it has to be thought of first
            text = self._writes(control)("You write a short text into the user's document. Reply with only that text, as long as they ask for: no remarks, no title, no Markdown.", f"THE DOCUMENT SO FAR:\n{there.text[-1500:]}\n\nWRITE: {text}", 400).strip()
            if not text:
                raise LookupError("the AI wrote nothing")
            self._ensure_target()
        after = self._insert(there, text, edit, control, line=edit.new)
        self._taken = _Taken(there.window, there.box, there.text, after, list(self._mine[:-1]))
        return f"wrote “{spans.shown(text)}” " + ({"top": "at the top", "end": "at the end"}.get(edit.spot) or f"{edit.spot} the place you named")

    def _text_newline(self, edit: Edit, control: Control) -> str:
        now = self._observe()
        keys = "shift+enter" if safety.breaks_would_send(now.focused, now) else "enter"
        self._ensure_target()
        inputs.press(keys, control, 2 if edit.new else 1)
        if not edit.text:
            return f"started a new {'paragraph' if edit.new else 'line'}"
        return self._type_here(edit.text, control)

    def _insert(self, there: _Text, text: str, edit: Edit, control: Control, line: bool = False) -> str:
        """Type a text at a place, with the space or the line that belongs between; what the whole text says then."""
        old = there.text
        box = there.box
        roomy = "\n" in old.strip() or box is not None and (box.kind == "document" or box.rect.height > 70) and not safety.is_composer(box)
        gap = "\n" if roomy and (line or edit.spot in ("top", "end")) else " "
        self._confirm(safety.for_typing(box, text, there.observation))
        if edit.spot in ("before", "after"):
            assert edit.by is not None
            a, b = self._find_part(edit.by, there)
            at = a if edit.spot == "before" else b
            self._choose(there, (a, b), control)
            inputs.press("left" if edit.spot == "before" else "right", control)
        else:
            at = 0 if edit.spot == "top" else len(old)
            inputs.press("ctrl+home" if edit.spot == "top" else "ctrl+end", control)
        left, right = old[:at], old[at:]
        put = ("" if not left.strip() or left[-1:] in "\n " and gap == "\n" and left[-1:] == "\n" or left[-1:] == " " and gap == " " else gap) + text + ("" if not right.strip() or right[0] in ".,;:!?" or right[0] == gap else gap)
        self._ensure_target()
        inputs.type_text(put, control, soft_breaks=safety.breaks_would_send(box, there.observation))
        after = left + put + right
        wrong = self._reads(there, after, control)
        if wrong is not None:
            raise Unverified("I typed it, but the text does not look as it should. Please check it, or say “undo”")
        self._typed = Typed(text, time.monotonic(), there.window, box)
        self._mine = [*self._mine[-19:], self._typed]
        self._edited = time.monotonic()
        return after

    def _type_here(self, text: str, control: Control) -> str:
        from .agent import TurnContext

        context = TurnContext(self._observe())
        self._place_to_type(context, control, text)
        done = str(self._execute("type", {"text": text}, context, control))
        return done + str(self._after_typing(text, context, control))

    def _text_write(self, edit: Edit, control: Control) -> str:
        """"Write see you soon in Notepad": there, and not where the cursor happens to be."""
        if edit.place == "google":
            result = self._run_instant([instant.Command("open_app", {"name": "Google"}), instant.Command("type", {"text": edit.text})], control, [])
            return str(result.summary)
        where = self._go_to_place(edit.place, edit.new, control) if edit.place else ""
        now = self._observe()
        there = (words_in(now.focused, now) or now.focused_text or "") if now.focused is not None or now.focused_text else ""
        if there.strip() and where:
            inputs.press("ctrl+end", control)
            if there[-1:] not in "\n\r":
                inputs.press("enter", control)
        return self._type_here(edit.text, control) + (f", in {where}" if where else "")

    def _go_to_place(self, place: str, new: bool, control: Control) -> str:
        """A program to write in. The document I wrote in goes on; one of the user's own is left alone, and a new one is opened."""
        shown = {"word": "Word", "notepad": "Notepad", "google docs": "Google Docs", "wordpad": "WordPad"}.get(place, place)
        process = {"word": "winword.exe", "notepad": "notepad.exe", "wordpad": "wordpad.exe"}.get(place, "")
        front = self._observe().window
        if place == "google docs":
            if new or "google docs" not in front.title.lower():
                self._do_open_url({"url": "https://docs.new"}, None, control)
                self._expected = self._opened or winapi.root_window(winapi.foreground_window())
                self._until(lambda o: "google docs" in o.window.title.lower(), control, 15)
                control.sleep(1.5)
            return shown
        if process:
            written = {t.window for t in self._mine}
            if not new:
                known = [front] if front.process == process and front.hwnd in written else []
                known += [w for w in self._windows() if w.process == process and w.hwnd in written]
                if front.process == process and not known:
                    known = [front]  # it is in front of the user: this one is meant
                if known:
                    if known[0].hwnd != front.hwnd:
                        winapi.focus_window(known[0].hwnd)
                    self._expected = known[0].hwnd
                    return shown
            self._do_open_app({"name": shown, "new_window": True}, None, control)
            self._expected = self._opened or winapi.root_window(winapi.foreground_window())
            self._until(lambda o: o.window.process == process and (o.focused is not None or o.focused_text is not None), control, 5 if place == "notepad" else 15)
            return shown
        now = self._observe()
        try:
            field = self._find_or_scroll({"name": re.sub(r" (?:box|field|bar)$", "", place, flags=re.IGNORECASE)}, _Seen(now), control, fields=True)
            self._into(field, control)
            return f"“{field.name[:40]}”"
        except LookupError:
            pass
        window = apps.find_window(place, [w for w in self._windows() if w.hwnd != now.window.hwnd], 0.8)
        if window is not None:
            winapi.focus_window(window.hwnd)
            self._expected = window.hwnd
        else:
            self._do_switch_window({"title": place}, None, control)
            self._expected = self._opened or winapi.root_window(winapi.foreground_window())
        control.sleep(0.5)
        return shown

    def _text_paste(self, edit: Edit, control: Control) -> str:
        from .agent import TurnContext

        text = inputs.clipboard_text() or ""
        if self.results and inputs.clipboard_count() == self._result_at:  # nothing was copied since I wrote that
            text = self.results[f"R{len(self.results)}"]
        mine = text != (inputs.clipboard_text() or "")
        if not text.strip():
            if edit.place or not inputs.clipboard_count():
                raise LookupError("nothing is copied yet. Say what to copy first")
        where = self._go_to_place(edit.place, edit.new, control) if edit.place else ""
        now = self._observe()
        there = (words_in(now.focused, now) or now.focused_text or "") if now.focused is not None or now.focused_text else ""
        if edit.spot and there.strip():
            box = self._own_box(control)
            after = self._insert(box, text.strip("\n"), edit, control, line=True)
            self._taken = _Taken(box.window, box.box, box.text, after, list(self._mine[:-1]))
            return f"pasted “{spans.shown(text)}” " + ({"top": "at the top", "end": "at the end"}.get(edit.spot) or f"{edit.spot} the place you named")
        context = TurnContext(now)
        self._place_to_type(context, control, " ".join(text.split())[:60])
        now = self._observe()
        self._confirm(safety.for_typing(now.focused, text, now))
        self._ensure_target()
        if where and there.strip() and now.window.process in ("notepad.exe", "winword.exe", "wordpad.exe"):
            inputs.press("ctrl+end", control)
            inputs.press("enter", control)
        if mine:
            inputs.enter_long_text(text, control, soft_breaks=safety.breaks_would_send(now.focused, now))
        else:
            inputs.press("ctrl+v", control)
        told = self._after_typing(text, context, control)
        self._edited = time.monotonic()
        if "do not see it there" in told:
            raise Unverified(f"I pasted it{f' into {where}' if where else ''}, but I do not see it there. Please check")
        return f"pasted “{spans.shown(text)}”{f' into {where}' if where else ''}" + (told if "not sent" in told else "")

    def _text_clip(self, _: Edit, control: Control) -> str:
        text = inputs.clipboard_text()
        return f"on the clipboard is: “{spans.shown(text, 300)}”" if text and text.strip() else "there is no text on the clipboard"


def _only_read(box: screen.Element, now: Any) -> bool:
    """A web page that has the focus is no box to write in."""
    return box.kind == "document" and not box.editable and in_browser(now)


def _same_lines(a: str, b: str) -> bool:
    """The same words in the same lines; empty lines and spaces do not matter, programs show them in their own way."""
    one, two = ([" ".join(line.split()) for line in t.split("\n") if line.strip()] for t in (a, b))
    return one == two


@dataclass
class _Seen:
    observation: Any
    stale: bool = False


_CHATS = re.compile(r"chat ?gpt|claude|gemini|copilot|perplexity|grok|deepseek|mistral|poe\b", re.IGNORECASE)
_SPEAKS = re.compile(r"^[ \t]*(?P<who>[A-Z][\w .'-]{0,30}?|You) (?:said|says|responded|replied|wrote|answered)[ \t]*:?[ \t]*$", re.MULTILINE)
_FOOT = re.compile(r"can make mistakes|double-check|check important info|ask anything|ask follow-up|message (?:chatgpt|claude|gemini|copilot)|reply to|sources?$|share$|regenerate|good response|bad response|read aloud|cookie", re.IGNORECASE)


def last_answer(text: str, controls: set[str]) -> str:
    """The last thing in a chat that was not said by the user; "" if the page does not say who speaks.
    ``controls``: the names of buttons and boxes, which stand behind the answer and do not belong to it."""
    turns = list(_SPEAKS.finditer(text))
    answers = [(m, turns[i + 1].start() if i + 1 < len(turns) else len(text)) for i, m in enumerate(turns) if m["who"].lower() != "you"]
    if not answers:
        return ""
    begin = answers[-1][0].end()
    return text[begin : _end_of_words(text, begin, controls)].strip()


def answer_below(text: str, asked: str, controls: set[str]) -> str:
    """The answer on a page that does not say who speaks: what stands below the question, if the question is known. An answer may
    repeat the question in the middle of a sentence; the question itself has its own line."""
    asked = asked.strip()
    if not asked:
        return ""
    found = list(re.finditer(rf"^[ \t]*{r'\s+'.join(map(re.escape, asked.split()))}[ \t]*$", text, re.MULTILINE))
    return text[found[-1].end() : _end_of_words(text, found[-1].end(), controls)].strip() if found else ""


def _end_of_words(text: str, start: int, controls: set[str]) -> int:
    """Where the text that begins here ends: before the next one who speaks, and before the buttons and notes at the bottom."""
    after = _SPEAKS.search(text, start)
    lines = text[start : after.start() if after else len(text)].split("\n")
    known = {names.plain(c) for c in controls if c}
    glued = re.compile("|".join(sorted((re.escape(c.strip()) for c in controls if c.strip()), key=len, reverse=True)) or r"(?!)", re.IGNORECASE)  # "CopyRetry": some pages put no space between their buttons
    while len(lines) > 1 and (not lines[-1].strip() or names.plain(lines[-1]) in known or not re.search(r"\w", glued.sub(" ", lines[-1])) or len(lines[-1]) < 120 and _FOOT.search(lines[-1])):
        lines.pop()
    return start + len("\n".join(lines).rstrip())


def _pinned(p: Part, several: Several, chosen: Span) -> Part:
    """The same part, with the place that the user chose in it."""
    if p.words and str(several).startswith(f"“{p.words[:50]}”"):
        return Part("at", n=chosen[0], count=chosen[1])
    if p.what == "from" and p.start and p.end:
        start = _pinned(p.start, several, chosen)
        return replace(p, start=start, end=p.end if start != p.start else _pinned(p.end, several, chosen))
    return p
