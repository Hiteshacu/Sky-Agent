"""Sentences about the boxes, lists and ticks of any form that is on the screen: "set the plan to monthly", "untick it", "phone number is 555 0100".

Everything here needs something with that name on the screen. A sentence that names nothing there is left to the others.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from . import instant, names
from .sense import Reading, Thing, World, _for_field, best_words, rank

_START = r"(?:(?:and|now|then|okay|ok|so|no|please|just|also)[, ]+)*"
_THE = r"(?:the |my |a |an |your )?"
_SORT = r"(?: (?:field|box|line|section|list|menu|drop ?down|drop-down|option))*"
_IT = r"(?:it|that|this|this one|that one)"
_PICK = (
    re.compile(rf"{_START}(?:choose|select|pick|set|take|put) {_THE}(?P<text>[^\"]{{1,60}}?) (?:in|for|as|from|under|on) {_THE}(?P<field>[^\"]{{2,40}}?){_SORT}", re.IGNORECASE),
    re.compile(rf"{_START}(?:set|change|make|switch|turn|update) {_THE}(?P<field>[^\"]{{2,40}}?){_SORT}(?: to| as| into)? (?P<text>[^\"]{{1,60}})", re.IGNORECASE),
    re.compile(rf"{_START}(?:in|for|from|under|as) {_THE}(?P<field>[^\"]{{2,40}}?){_SORT}[, ]+(?:please |just )*(?:choose|select|pick|take|set|put|click|type|write|enter) {_THE}(?P<text>[^\"]{{1,60}})", re.IGNORECASE),
    re.compile(rf"{_START}{_THE}(?P<field>[^\"]{{2,40}}?){_SORT} (?:is|should be|must be) (?P<text>[^\"]{{1,60}})", re.IGNORECASE),
)  # fmt: skip
_PICK_AGAIN = re.compile(rf"{_START}(?:(?:make|change|set|switch|turn) {_IT}(?: to| into)?|(?:choose|select|pick|take)|i (?:meant?|want|said)) {_THE}(?P<text>[^\"]{{1,60}}?)(?: instead)?", re.IGNORECASE)
_TICK = re.compile(rf"{_START}(?P<verb>tick|check|(?:until|un|on|auntie)[ -](?:tick|take|pick)|untick|un ?check|thick|take|pick|agree to|accept|clear the tick (?:from|of|in)|remove the tick (?:from|of|in)|(?:take|remove) the tick off)(?: on| off)? (?P<name>[^\"]{{2,60}}?)(?: (?:box|checkbox|check box|option))?", re.IGNORECASE)
_IS = re.compile(rf"{_START}{_THE}(?P<field>[\w'’-]+(?: [\w'’-]+){{0,2}}?)(?: (?:field|box))? is (?P<text>.+)", re.IGNORECASE)
_INSTEAD = re.compile(rf"{_START}(?:write|type|put|enter|use|say) (?P<text>.+?) (?:in|into|for|as) {_THE}(?P<field>[\w'’-]+(?: [\w'’-]+){{0,2}}?)(?: (?:field|box))? instead", re.IGNORECASE)
_CLEAR = re.compile(rf"{_START}(?:clear|clearly|clean|empty|erase|wipe|delete)(?: out)? {_THE}(?P<field>[\w'’-]+(?: [\w'’-]+){{0,2}}?)(?: (?:field|box|line))?", re.IGNORECASE)
_MORE = re.compile(r" (?:and|then) (?:also )?(?:\w+ in|click|press|type|write|choose|select|tell|go|open|send|set|tick|put|enter|find|search|read|check|submit)\b", re.IGNORECASE)  # more than one thing
_NO_VALUE = re.compile(r"(?:not|wrong|right|correct|empty|missing|required|needed|here|there|too|very|already|still|gone|what|where|why|how|loading|open|closed|broken|ok|okay|fine|good|bad|it|that|this)\b", re.IGNORECASE)


def _named(said: str, things: list[Thing]) -> Thing | None:
    """The one thing with this name; None if none or several fit."""
    said = names.plain(said)
    if len(said) < 3:
        return None
    if len(same := [t for t in things if names.plain(t.name) == said]) == 1:
        return same[0]
    found = rank(said, things)
    if found and found[0][0] >= 0.85:
        return None if len(found) > 1 and found[0][0] - found[1][0] < 0.03 else found[0][1]
    words = set(said.split()) - {"the", "a", "my", "to"}
    whole = [t for t in things if words and max(map(len, words)) > 3 and words <= set(names.plain(t.name).split())]  # "the newsletter" is "Send me the weekly newsletter"
    return whole[0] if len(whole) == 1 else None


def _stands_here(said: str, things: list[Thing]) -> bool:
    found = rank(said, things)
    return bool(found) and found[0][0] >= 0.85


def may_be(text: str, last: str = "") -> bool:
    """Could this sentence be about a form? Then the screen is worth a look."""
    t = instant._clean(" ".join(text.split()))
    if len(t.split()) > 16 or _MORE.search(t):
        return False
    return any(p.fullmatch(t) for p in (*_PICK, _TICK, _IS, _INSTEAD, _CLEAR)) or last == "list" and bool(_PICK_AGAIN.fullmatch(t))


def read(texts: Sequence[str], world: World, last: tuple[str, str] = ("", ""), common: frozenset[str] = frozenset()) -> Reading | None:
    """What it means on this form. ``last``: the kind ("list" or "tick") and name of what was set a moment ago."""
    return best_words([r for t in texts if (r := _read(t, world, last))], common)


def _read(heard: str, world: World, last: tuple[str, str]) -> Reading | None:
    whole = names.plain(re.sub(r"\b(?:the|my|please)\b", "", instant._clean(heard)))
    if len(whole.split()) > 1 and any(names.plain(x.name) == whole for x in world.of("control")):
        return None  # "clear the answer": there is a button "Clear answer"
    boxes = [t for t in world.of("field")]
    lists = [Thing(s.name or s.near, "control") for s in world.spots if s.kind == "combobox" and not s.editable and (s.name or s.near)]
    ticks = [Thing(s.name or s.near, s.kind) for s in world.spots if s.kind in ("checkbox", "radio") and (s.name or s.near)]
    t = instant._clean(" ".join(heard.split()))
    for pattern in _PICK if lists else ():
        if (m := pattern.fullmatch(t)) and (there := _named(m["field"], lists)) and not re.fullmatch(_IT, m["text"], re.IGNORECASE) and not _NO_VALUE.match(m["text"]):
            return Reading(f'choose "{m["text"].strip()}" in the "{there.name}" list', 0.97)
    if (m := _TICK.fullmatch(t)) and (ticks or last[0] == "tick"):
        off = bool(re.match(r"un|on |on-|auntie|clear|remove|take the", m["verb"], re.IGNORECASE))
        if re.fullmatch(_IT, m["name"], re.IGNORECASE):
            if last[0] == "tick":
                return Reading(f'turn {"off" if off else "on"} "{last[1]}"', 0.97)
        elif tick := _named(re.sub(r"^(?:the|my|this|that) ", "", m["name"], flags=re.IGNORECASE), ticks):
            return Reading(f'turn {"off" if off else "on"} "{tick.name}"' if tick.kind == "checkbox" else f'click "{tick.name}"', 0.97)
    if last[0] == "list" and (m := _PICK_AGAIN.fullmatch(t)) and len(m["text"].split()) <= 4 and any(x.name == last[1] for x in lists) and not _stands_here(m["text"], [*ticks, *world.of("control", "tab")]):
        return Reading(f'choose "{m["text"].strip()}" in the "{last[1]}" list', 0.95)
    if (m := _INSTEAD.fullmatch(t)) and (box := _named(m["field"], boxes)):
        return Reading(f'write "{m["text"].strip()}" over the "{box.name}" field', 0.97)
    if (m := _CLEAR.fullmatch(t)) and (box := _named(m["field"], boxes)) and box.name not in world.empty and not re.search(r"\b(?:to|cc|bcc|recipients?|message|search|address and)\b", box.name, re.IGNORECASE):
        return Reading(f'clear the "{box.name}" field', 0.97)
    if (m := _IS.fullmatch(t)) and not _NO_VALUE.match(m["text"]) and len(m["text"].split()) <= 9 and (box := _named(m["field"], boxes)):
        words = _for_field(m["text"].strip(), box.name, world)
        if box.name in world.empty:
            return Reading(f'type "{words}" in the "{box.name}" field', 0.95)
        if re.search(r"\bmy " + re.escape(m["field"]), t, re.IGNORECASE) and not re.search(r"\b(?:to|cc|bcc|recipients?|message|body|subject|search|find)\b", box.name, re.IGNORECASE):
            return Reading(f'write "{words}" over the "{box.name}" field', 0.95)  # "my email is …" above a box with another one: a correction
    return None


def option(said: str, entries: Sequence[str]) -> int:
    """Which entry of an open list is meant: its place, or -1 if none or several fit."""
    plain = [names.plain(e) for e in entries]
    want = names.plain(said)
    if plain.count(want) == 1:
        return plain.index(want)
    found = rank(said, [Thing(e, "control") for e in entries])
    if not found or found[0][0] < 0.8 or len(found) > 1 and found[0][0] - found[1][0] < 0.03:
        return -1
    return next(i for i, e in enumerate(entries) if e == found[0][1].name)
