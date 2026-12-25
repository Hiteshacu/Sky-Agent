"""What the program can tell by itself about a finished task, without asking the AI: was anything pressed at all that saves, sends or deletes?

Small AIs fill in a form, leave the page, and say that it is saved. A part of the task that begins with such a word needs a step or
words on the screen that go with it. That is not yet a proof, but without it there is none.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

_BEGIN = r"^\W*(?:(?:new|and|then|also|please|now|finally|after that)\W+)*"
_FAMILIES = tuple((re.compile(rf"{_BEGIN}(?:{verb})\b", re.IGNORECASE), re.compile(rf"\b(?:{shown})\b", re.IGNORECASE)) for verb, shown in (
    ("save|store", r"sav(?:e|es|ed|ing)|stor(?:e|ed)|keep|kept|appl(?:y|ied)|ok|done|updated?|confirm(?:ed)?|create|add(?:ed)?|download(?:ed)?|export(?:ed)?|bookmark|later|favou?rites?|like|star|pin|list|ctrl\+s"),
    ("send|mail|post|share", r"sen[dt]|post(?:ed)?|publish(?:ed)?|repl(?:y|ied)|submit(?:ted)?|shared?|forward(?:ed)?|deliver(?:ed)?|enter|ctrl\+enter"),
    ("submit|hand in|turn in", r"submit(?:ted)?|hand(?:ed)? in|turn(?:ed)? in|send|sent|finish(?:ed)?|done|check|complete[d]?|enter"),
    ("delete|remove|erase", r"delet(?:e|ed|es)|remov(?:e|ed|es)|eras(?:e|ed)|trash|bin|clear(?:ed)?|discard(?:ed)?|unpin|empty|emptied|minus|decrease|backspace|x|0"),
))  # fmt: skip
_CLICKED = re.compile(r"\bclicked(?: on)? [“\"](.*?)[”\"]", re.IGNORECASE)
_PRESSED = re.compile(r"\bpressed ([\w+ ]{1,30})", re.IGNORECASE)
_SAID = ("saved", "sent", "submitted", "handed in", "deleted", "removed", "published", "posted", "shared")
_TYPED = re.compile(r"\b(?:typed|types|wrote) (?:“[^”]*”|\"[^\"]*\")", re.IGNORECASE)
_NOT_SO = re.compile(r"\b(?:not|never|no|un)[ -]?(?:yet )?(?:sav|sen|submit|delet|remov)\w*", re.IGNORECASE)
_NOT_A_STEP = ("NOT ", "looked at the picture", "waited", "scrolled", "I thought", "I came back", "the user said")
_PER = re.compile(r"(?P<money>(?:₹|\$|€|£|rs\.? ?|inr |usd |eur )?)(?P<number>\d[\d,]*(?:\.\d+)?)(?P<after> ?(?:₹|€|rupees|dollars|euros?|rs))? ?(?:per|/|for|a) ?(?P<much>\d+(?:\.\d+)?) ?(?P<unit>kg|g|grams?|ml|cl|l|lit(?:er|re)s?)\b(?! ?\(=)", re.IGNORECASE)
_WHOLE = {"g": ("kg", 1000.0), "gram": ("kg", 1000.0), "grams": ("kg", 1000.0), "kg": ("kg", 1.0), "ml": ("l", 1000.0), "cl": ("l", 100.0), "l": ("l", 1.0)}

_SEARCH = re.compile(rf"{_BEGIN}(?:search|look up)\b", re.IGNORECASE)
_RULE = re.compile(r"^\W*(?:please )?(?:do not|don['’]?t|dont|never|without|not)(?: ever| yet)? (?P<verb>\w+)", re.IGNORECASE)
_COMMITS = re.compile(r"\b(?:add|buy|order|pay|book|purchase|checkout|check out|proceed|submit|hand|finish|send|post|publish|share|reply|forward|delete|remove|erase|empty|save|sign|subscribe|confirm|apply|ok|yes|allow|continue|next|done|accept)", re.IGNORECASE)
_COUNTED = re.compile(r"\b(?:question|q|page|step|part|slide|item|task|exercise|problem|lesson|section|record|image|photo)\W{0,2}(\d{1,4}) ?(?:of|/) ?(\d{1,4})\b", re.IGNORECASE)
_ONWARD = re.compile(r"^\W*(?:(?:and|then|also|please|now)\W+)*(?:(?:go|move|continue|proceed|get|advance|click|press)(?: on)?(?: to)?(?: the)? next|next)\b", re.IGNORECASE)


def the_last(shown: str) -> str:
    """"Question 3 of 3" if the screen says so and names no other place: there is no next one."""
    found = {m[0].strip(): (int(m[1]), int(m[2])) for m in _COUNTED.finditer(shown)}
    return next(iter(found)) if found and len(set(found.values())) == 1 and next(iter(found.values()))[0] == next(iter(found.values()))[1] else ""


def nothing_next(part: str, shown: str) -> bool:
    """Is this part only "go on to the next one", at the last one?"""
    return bool(_ONWARD.match(part) and the_last(shown))


def surely_kept(rule: str, steps: Sequence[str]) -> bool:
    """"Do not add anything to the basket", and no button was pressed that adds, buys, sends or confirms anything: then nobody has to judge it."""
    m = _RULE.match(rule)
    if m is None or not _COMMITS.match(m["verb"]):
        return False
    done = [s for s in steps if not s.startswith(_NOT_A_STEP)]
    pressed = [label for s in done for label in (*_CLICKED.findall(s), *_PRESSED.findall(s))]
    enter_does_it = re.match(r"send|post|publish|share|reply|submit|hand", m["verb"], re.IGNORECASE)  # it puts nothing into a basket
    return not any(_COMMITS.search(label) or any(ord(c) > 0x24F and c.isalpha() for c in label) or enter_does_it and "enter" in label.lower().split() for label in pressed)


def never_done(part: str, steps: Sequence[str], shown: str) -> str:
    """What is missing for "save it as a draft" if nothing was pressed that could save it and nothing says that it is saved; else ""."""
    if _SEARCH.match(part) and not any(not s.startswith(_NOT_A_STEP) for s in steps):
        return "nothing was searched for yet"
    family = next((f for f in _FAMILIES if f[0].match(part)), None)
    if family is None:
        return ""
    done = [s for s in steps if not s.startswith(_NOT_A_STEP)]
    if any(ord(c) > 0x24F and c.isalpha() for s in done for label in _CLICKED.findall(s) for c in label):
        return ""  # a page in letters that these words do not cover
    if any(family[1].search(label) for s in done for label in (*_CLICKED.findall(s), *_PRESSED.findall(s))) or any("and pressed enter" in s.lower() for s in done) and family[1].search("enter"):
        return ""
    told = " ".join(_NOT_SO.sub(" ", _TYPED.sub(" ", s)) for s in (*done, shown))
    if any(re.search(rf"\b{w}\b", told, re.IGNORECASE) for w in _SAID if family[1].fullmatch(w)):
        return ""
    return "no step did that, and nothing on the screen says so"


_SAVES = re.compile(r"\W*(?:save|apply|update)\b|.*\bctrl\+s\b", re.IGNORECASE)
_NOW_SET = re.compile(r"(?:^| -> |; )“(?P<what>[^”]+)” is (?:“[^”]*”|on|off) now")
_TYPED_INTO = re.compile(r"typed \"[^\n]*\" into \w+ '(?P<what>[^']+)'")
_SAVE_BUTTON = re.compile(r'button "(?P<label>\W*(?:save|apply|update)\b[^"\n]*)"', re.IGNORECASE)


def changed_after_saving(steps: Sequence[str], shown: str) -> str:
    """Saved, then something was switched or typed, and not saved again. The page often still says "Your changes are saved" of the time before."""
    done = [s for s in steps if not s.startswith(_NOT_A_STEP)]
    last = max((i for i, s in enumerate(done) if any(_SAVES.match(label) for label in (*_CLICKED.findall(s.split(" -> ")[0]), *_PRESSED.findall(s)))), default=None)
    button = _SAVE_BUTTON.search(shown)
    if last is None or button is None:
        return ""
    later = [m["what"] for s in done[last + 1:] for m in (*_NOW_SET.finditer(s), *_TYPED_INTO.finditer(s)) if not re.search(r"search|find|filter|sort", m["what"], re.IGNORECASE)]
    return f"“{later[-1][:60]}” was changed after the last saving; press “{button['label'][:40]}” once more" if later else ""


_HANDS = re.compile(rf"{_BEGIN}(?:choose|select|pick|click|tick|press|mark|type|fill|put|drag)\b", re.IGNORECASE)


def only_said(part: str, steps: Sequence[str]) -> bool:
    """"Choose the free one", and it was only named: nothing was clicked or typed at all."""
    return bool(_HANDS.match(part)) and not any(not s.startswith(_NOT_A_STEP) for s in steps)


_SWITCH = re.compile(rf"{_BEGIN}(?:(?P<verb>switch|turn)(?: (?P<first>on|off))? (?P<what>.+?)(?: (?P<last>on|off))?|(?P<other>enable|activate|tick|disable|deactivate|untick|uncheck) (?P<thing>.+?))(?: (?:and|then|in|on|for|at)\b.*)?\W*$", re.IGNORECASE)
_STANDS = re.compile(r'\] (?:checkbox|switch|togglebutton|toggle|radio|menuitem) "(?P<name>[^"\n]+)"[^\n\[]*?\((?P<state>on|off)\)')
_SMALL = {"the", "a", "an", "my", "all", "this", "that", "please", "of", "for", "to", "box", "option", "switch", "setting"}


def still_so(part: str, shown: str) -> str:
    """"Switch off the newsletter", and the screen still shows it as on: an AI that reads that something else was switched off takes it for done."""
    m = _SWITCH.match(part)
    if m is None or m["verb"] and bool(m["first"]) == bool(m["last"]):
        return ""
    want = (m["first"] or m["last"]).lower() if m["verb"] else "on" if m["other"].lower() in ("enable", "activate", "tick") else "off"
    words = set(re.findall(r"\w+", (m["what"] or m["thing"]).lower())) - _SMALL
    meant = {(s["name"], s["state"]) for s in _STANDS.finditer(shown) if words and words <= set(re.findall(r"\w+", s["name"].lower()))}
    if len(meant) != 1:
        return ""  # nothing of that name, or several: then it is for the AI to tell
    name, state = next(iter(meant))
    return f"“{name[:60]}” is still {state} on the screen" if state != want else ""


_HANDED = re.compile(r"^Answers handed in: question (?P<these>[\d, ]+) of (?P<all>\d+)")
_ALL_OF_THEM = re.compile(r"\b(?:all|every|each|until|whole|complete)\b", re.IGNORECASE)


def not_handed_in(goal: str, steps: Sequence[str], notes: Sequence[str]) -> str:
    """"Answer all 5 questions": the ones whose answer was chosen but, unlike those of the others, never handed in."""
    m = next((m for n in reversed(notes) if (m := _HANDED.match(n))), None)
    if m is None or not _ALL_OF_THEM.search(goal):
        return ""
    solved = {int(n) for n in m["these"].split(",")} | {int(n) for s in steps for n in re.findall(r"\banswered question (\d+)", s)}
    left = [str(n) for n in range(min(solved), int(m["all"]) + 1) if n not in solved]  # the user may have done the first ones
    return f"the answer to question {', '.join(left[:6])} was not handed in" if left else ""


PAGE = re.compile(r"\bpage (\d{1,3}) ?(?:of|/) ?(\d{1,3})\b", re.IGNORECASE)
_SORTED = re.compile(r"\bsort|\border by|\b(?:price|rating|duration|time|departure|date|newest|cheapest|lowest|highest|fastest)\b", re.IGNORECASE)


def pages_left(seen: Sequence[str], steps: Sequence[str], most: int) -> str:
    """The cheapest of a list with two pages, and the second was never opened. ``seen``: what the screens showed. Not if the list was sorted."""
    if any(_SORTED.search(label) for s in steps for label in _CLICKED.findall(s.split(" -> ")[0])):
        return ""
    read: dict[int, set[int]] = {}
    for text in seen:
        for n, of in PAGE.findall(text):
            read.setdefault(int(of), set()).add(int(n))
    for of, there in read.items():
        if left := [str(n) for n in range(max(there) + 1, min(of, most) + 1)]:  # who is on page 2 came past page 1
            return f"page {', '.join(left)} of {of} of the list was not looked at"
    return ""


NEAR = re.compile(r"\b(?:near(?:est|by)?|closest|close to (?:me|here|my)|(?:my|the|from(?: the)?) current location|where i am|around me|around here)\b", re.IGNORECASE)
_AWAY = re.compile(r"(?<![\w.,])(?P<n>\d+(?:[.,]\d+)?) ?(?P<unit>kms?|kilomet(?:er|re)s?|m|met(?:er|re)s?|mi|miles?)\b(?!\s*(?:/|per\b|²|an hour))", re.IGNORECASE)
_NOT_FREE = re.compile(r"\b(?:sold out|housefull|house full|fully booked|closed|no (?:seats|shows|rooms|tickets)|not available|unavailable)\b", re.IGNORECASE)
_ANY_WORD = re.compile(r"[^\W\d_]{3,}")


def by_distance(lines: list[str]) -> list[tuple[float, str]]:
    """The things on a screen that say how far away they are, nearest first: (kilometres, its line)."""
    found: list[tuple[float, str]] = []
    for i, line in enumerate(lines):
        # "2h 41m" and "8m ago" are times
        if len(away := [m for m in _AWAY.finditer(line) if m["unit"] != "m" or float(m["n"].replace(",", ".")) >= 60 or re.match(r"\s*(?:away|from)\b", line[m.end():], re.IGNORECASE)]) != 1:
            continue
        m = away[0]
        unit, far = m["unit"].lower(), float(m["n"].replace(",", "."))
        far *= 1.609 if unit.startswith("mi") else 0.001 if unit == "m" or unit.startswith("met") else 1.0
        words = re.sub(r"\[\d+\] ?\w*:? ?", "", line)
        if not _ANY_WORD.search(re.sub(r"\b(?:away|distance|from|you|here)\b", "", _AWAY.sub("", words), flags=re.IGNORECASE)) and i:  # the name stands above its distance
            words = f"{re.sub(r'\[\d+\] ?\w*:? ?', '', lines[i - 1])} {words}"
        found.append((round(far, 3), " ".join(words.replace('"', " ").split())[:110]))
    return sorted(found) if len(found) > 1 else []


def nearest(lines: list[str]) -> str:
    """A note with the order, calculated here: small AIs compare 12 km and 2.3 km wrongly."""
    told = "; ".join(f"{far:g} km: {line}" for far, line in by_distance(lines)[:6])
    return f"Calculated by the program, nearest first: {told}" if told else ""


def nearer_left(part: str, note: str, done: str) -> str:
    """"The nearest one", and the nearest that still has something free comes up in no step."""
    if not note or not re.search(r"\b(?:nearest|closest)\b", part, re.IGNORECASE):
        return ""
    for one in note.partition(": ")[2].split("; "):
        line = one.partition(": ")[2]
        if _NOT_FREE.search(line):
            continue
        name = [w.lower() for w in _ANY_WORD.findall(_AWAY.sub("", line))][:2]
        return "" if not name or all(w in done.lower() for w in name) else f"nearer is {line[:60]}, and no step says why another one was taken"
    return ""


_LOWEST_PRICE = re.compile(r"\bcheapest\b|\blowest (?:price|fare|cost)\b|\bleast expensive\b", re.IGNORECASE)
_CONDITION = re.compile(r"\b(?:that|which|who|with|without|within|under|over|above|below|before|after|except|but|not|only|least|most|if|second|third)\b", re.IGNORECASE)
_WITH_SIGN = re.compile(r"(?P<sign>₹|\$|€|£) ?(?P<number>\d[\d,]*(?:\.\d+)?)")


def cheaper_there(part: str, said: str, shown: str) -> str:
    """"The cheapest is ₹465", and ₹310 stands on the same screen. Not if the task names a condition: then the lower one may not fit."""
    if not _LOWEST_PRICE.search(part) or _CONDITION.search(part):
        return ""
    told, there = ({(m["sign"], float(m["number"].replace(",", ""))): m[0] for m in _WITH_SIGN.finditer(text)} for text in (said, shown))
    if not told or len({sign for sign, _ in (*told, *there)}) != 1:
        return ""  # nothing to compare, or two currencies
    lower = min((k for k in there if k[1] > 0), default=None)
    return f"{there[lower]} is on the screen too, and lower than {told[min(told)]}: look at what it belongs to" if lower and lower < min(told) else ""


_FIGURE = re.compile(r"\d+(?:[.,:]\d+)*")
_NO_FACT = ("Free to choose on", "The list on an earlier page", "Answers handed in", "Calculated by")


def with_facts(result: str, said: str, notes: Sequence[str]) -> str:
    """"Prices identified (notes)" is no answer to "tell me the prices": then the AI's own words before the check, or what was noted, is told."""
    read = [n for n in notes if not n.startswith(_NO_FACT) and _FIGURE.search(n)]
    known = {f for n in read for f in _FIGURE.findall(n)}
    if not result or not known or known & set(_FIGURE.findall(result)):
        return result
    if known & set(_FIGURE.findall(said)):
        return said.strip()
    return "\n".join([result, *(n[:200] for n in read[-6:])])


_SUGGESTS = re.compile(r"\b(?:suggest|recommend|advise)\b", re.IGNORECASE)
_TAKES = re.compile(rf"{_BEGIN}(?:book|reserve|buy|order|get|take)\b", re.IGNORECASE)


def theirs_to_choose(parts: Sequence[str], goal: str) -> list[str]:
    """"Book a bus … and suggest me the best seats": who asks for a suggestion wants to choose. So nothing is taken before they did."""
    return [p for p in parts if _TAKES.match(p)] if _SUGGESTS.search(goal) else []


def left_unsaved(typed: Sequence[str], label: str, before: str, now: str) -> bool:
    """Were these words typed into a form, and has the form gone with them, by a button that saves or sends nothing?"""
    if not typed or any(shown.search(label) for _, shown in _FAMILIES) or re.search(r"\b(?:next|continue|search|find|go|log ?in|sign ?in)\b", label, re.IGNORECASE):
        return False
    was, there = before.lower(), now.lower()
    return any(t.lower() in was for t in typed) and not any(t.lower() in there for t in typed if len(t) > 1) and not re.search(r"\b(?:saved|sent|submitted)\b", _NOT_SO.sub(" ", there))


_CHEAPEST = re.compile(r"\b(?:cheap\w*|(?:lowest|least|smallest|best) (?:price|cost|fare|rate)|least expensive|lowest)\b", re.IGNORECASE)
_DEAREST = re.compile(r"\b(?:most expensive|dearest|highest (?:price|cost|fare|rate))\b", re.IGNORECASE)
_MONEY = re.compile(r"(?P<of>= )?(?P<said>(?:₹|\$|€|£|\brs\.?|\binr|\busd|\beur) ?(?P<a>\d[\d,]*(?:\.\d+)?)|(?P<b>\d[\d,]*(?:\.\d+)?) ?(?:₹|€|rupees|dollars|euros?|rs|inr|usd|eur)\b)(?P<unit> per (?:kg|l)\b)?", re.IGNORECASE)
_LIMIT = re.compile(r"\b(?:within|in|at most|no more than|not more than|up to|maximum|max|less than|under) (?P<n>\d+) (?P<unit>minute|hour|day|week|month|km|mile|star)s?\b", re.IGNORECASE)


def ranked(rows: Mapping[str, str], goal: str) -> str:
    """"the cheapest farm that delivers within 5 days": the rows in the order of their one price, and which are beyond the limit. "" if that is not clear."""
    if len(rows) < 2 or not (_CHEAPEST.search(goal) or _DEAREST.search(goal)):
        return ""
    prices: dict[str, tuple[float, str, str]] = {}
    for name, text in rows.items():
        found = list(_MONEY.finditer(per_unit(text)))
        found = [m for m in found if m["of"]] or found  # the one that was calculated for a whole kg or litre
        if len({m["said"] for m in found}) != 1:
            return ""
        m = found[0]
        prices[name] = (float((m["a"] or m["b"]).replace(",", "")), m["said"], m["unit"] or "")
    if len({unit.lower() for _, _, unit in prices.values()}) != 1:
        return ""  # one per kg and one for a box cannot be compared
    beyond: dict[str, str] = {}
    for limit in _LIMIT.finditer(goal):
        for name, text in rows.items():
            has = re.findall(rf"\b(\d+) {limit['unit']}s?\b", text, re.IGNORECASE)
            if len(has) == 1 and int(has[0]) > int(limit["n"]):
                beyond[name] = f"{has[0]} {limit['unit'].lower()}s is more than {limit['n']}"
    order = sorted(prices, key=lambda n: prices[n][0], reverse=not _CHEAPEST.search(goal))
    told = "; ".join(f"{n} {prices[n][1]}{prices[n][2]}" + (f" (does not fit: {beyond[n]})" if n in beyond else "") for n in order)
    first = next((n for n in order if n not in beyond), "")
    return f"Calculated by the program, {'cheapest' if _CHEAPEST.search(goal) else 'most expensive'} first: {told}." + (f" So the first one that fits: {first}" if first else "")


_FOR_A_NUMBER = re.compile(r"\b(?:price|amount|quantity|qty|number of|how many|how much|total|cost|weight|age)\b", re.IGNORECASE)
_NUMBERS = re.compile(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|hundred|none|zero|half)\b", re.IGNORECASE)


def wrong_box(label: str, text: str) -> bool:
    """A name in the box "Price per kg": the box beside it was meant."""
    return bool(_FOR_A_NUMBER.search(label)) and not _NUMBERS.search(text)


def per_unit(text: str) -> str:
    """"₹55 per 500 g" with "(= ₹110 per kg)" behind it: prices for different amounts are compared by calculating, not by an AI."""

    def whole(m: re.Match[str]) -> str:
        unit = m["unit"].lower()
        name, of = _WHOLE.get(unit, ("l", 1.0))
        much = float(m["much"]) / of
        if not much or much == 1:
            return m[0]
        return f"{m[0]} (= {m['money']}{round(float(m['number'].replace(',', '')) / much, 2):g}{m['after'] or ''} per {name})"

    return _PER.sub(whole, text)
