"""What the program can tell by itself about a finished task, without asking the AI: was anything pressed at all that saves, sends or deletes?

Small AIs fill in a form, leave the page, and say that it is saved. A part of the task that begins with such a word needs a step or
words on the screen that go with it. That is not yet a proof, but without it there is none.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date

from . import dates

_BEGIN = r"^\W*(?:(?:new|and|then|also|please|now|finally|after that)\W+)*"
_FAMILIES = tuple((re.compile(rf"{_BEGIN}(?:{verb})\b", re.IGNORECASE), re.compile(rf"\b(?:{shown})\b", re.IGNORECASE)) for verb, shown in (
    ("save|store", r"sav(?:e|es|ed|ing)|stor(?:e|ed)|keep|kept|appl(?:y|ied)|ok|done|updated?|confirm(?:ed)?|create|add(?:ed)?|download(?:ed)?|export(?:ed)?|bookmark|later|favou?rites?|like|star|pin|list|ctrl\+s"),
    (r"send (?:[^,;]{0,60}? )?back", r"return(?:ed|s)?|exchange[ds]?|refund(?:ed)?|sen[dt]|repl(?:y|ied)|answer(?:ed)?|submit(?:ted)?|enter"),  # goods go back too, not only letters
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
_NO_OBJECT = frozenset("the any anything something yet now for them this that these those and you all until before after unless from with".split())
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


_BOOKS = re.compile(rf"{_BEGIN}(?:book|reserve)\b(?! ?mark)", re.IGNORECASE)
_BOOKED = re.compile(r"\b(?:pay(?:ment)?|check ?out|confirm(?:ed|ation)?|booked|reserved|reservation (?:is|number|id)|booking (?:id|number|ref\w*|summary|details)|passengers?(?: details)?|thank you|request (?:sent|received)|place (?:the |your )?order|total|see you)\b", re.IGNORECASE)


_CLAIMS = re.compile(r"\b(?P<been>(?:(?:is|are|was|were|has been|have been) (?:now |successfully )*)?)(?:successfully )?(?P<did>booked|reserved|bought|purchased|ordered|paid)\b(?! by\b)", re.IGNORECASE)
_PAY_BUTTON = re.compile(r'button "(?P<label>[^"]*\b(?:pay|check ?out|place (?:the |your |my )?order|buy now)\b[^"]*)"', re.IGNORECASE)


def not_paid_yet(result: str, shown: str) -> str:
    """"1 ticket booked", and the page still waits at "Pay ₹150": then it is not booked, whatever the AI says."""
    waits = _PAY_BUTTON.search(shown)
    if waits is None or not _CLAIMS.search(_NOT_SO.sub(" ", result)) or re.search(r"\bnot (?:yet )?(?:booked|paid|ordered|reserved)\b", result, re.IGNORECASE):
        return result
    told = _CLAIMS.sub(lambda m: f"{'are' if re.match('are|were|have', m['been'], re.IGNORECASE) else 'is'} not {m['did']} yet" if m["been"] else "chosen", result)
    return f"{told.rstrip(' .')}. Nothing is booked or paid yet: the page waits at “{waits['label'][:40]}”, and that step is yours."


def forbidden(rules: Sequence[str], label: str) -> str:
    """The rule that a click on this button would break: "do not apply" and "Apply at Birch Data". "" if none."""
    words = re.findall(r"[^\W\d_]+", label.lower())
    for rule in rules:
        m = _RULE.match(rule)
        if m is None:
            continue
        verb = m["verb"].lower()
        about = [w for w in re.findall(r"[^\W\d_]{3,}", rule[m.end():].lower()) if w not in _NO_OBJECT]
        same = any(w == verb or len(verb) > 3 and w in (verb + "s", verb + "ing", verb + "ed", verb.rstrip("e") + "ing") for w in words[:3])
        if same and (_COMMITS.match(verb) or not about or any(w in words or w.rstrip("s") in words for w in about)):
            return rule
    return ""


def found_there(searched: str, shown: Sequence[str]) -> bool:
    """Does something on the screen carry the words that were searched for? The word in the search box itself is not in ``shown``."""
    words = [w.rstrip("s") for w in re.findall(r"[^\W\d_]{3,}", searched.lower())]
    return bool(words) and any(all(w in name.lower() for w in words) for name in shown)


def shorter_search(searched: str, asked: str) -> str:
    """"eggs dozen 12 pieces" found nothing: "eggs", the first word of it that the user said and that is no amount. "" if it was that short already."""
    said = set(re.findall(r"[^\W\d_]{3,}", asked.lower()))
    words = [w for w in re.findall(r"[^\W\d_]{3,}", searched.lower()) if w in said and w not in _COUNTS and w not in _NO_THING]
    return words[0] if words and len(searched.split()) > 1 else ""


_NO_THING = frozenset("dozen pieces piece pack packs litre litres liter liters kilo kilos gram grams the and for with some cheap cheapest best new".split())
_UNITS = {"litre": ("l", 1.0), "liter": ("l", 1.0), "l": ("l", 1.0), "ml": ("l", 0.001), "kg": ("kg", 1.0), "kilo": ("kg", 1.0), "kilogram": ("kg", 1.0), "g": ("kg", 0.001), "gram": ("kg", 0.001),
          "piece": ("pieces", 1.0), "pc": ("pieces", 1.0), "dozen": ("pieces", 12.0)}  # fmt: skip
_WANTED_AMOUNT = re.compile(r"\b(?P<n>\d+(?:\.\d+)?|half a|an?|one|two|three|four|five|six) ?(?P<unit>litre|liter|l|ml|kg|kilo|kilogram|g|gram|dozen|piece)s? (?:of )?(?P<thing>[^\W\d_]{3,})", re.IGNORECASE)
_SIZE = r"(\d+(?:\.\d+)?) ?(litre|liter|l|ml|kg|kilo|g|gram|piece|pc)s?\b"


def _amounts(asked: str) -> list[tuple[str, str, float, str]]:
    """(the words, "l", 2.0, "milk") for each "2 litres of milk"."""
    found = []
    for m in _WANTED_AMOUNT.finditer(asked):
        kind, size = _UNITS[m["unit"].lower()]
        n = m["n"].lower()
        found.append((m[0], kind, (0.5 if n == "half a" else float(n) if n[0].isdigit() else float(_COUNTS[n])) * size, m["thing"].lower().rstrip("s")))
    return found


_COUNTER = re.compile(r'text "([^"\n]+)"[^\n]*?button "(?:less|fewer|decrease|minus|remove one|[−–-])[^"\n]*"\s+(\d{1,3})\s+\[', re.IGNORECASE)


def amount_off(part: str, shown: str) -> str:
    """"2 litres of milk", and in the basket stand "1 × Milk 1 l" and "1 × Milk 500 ml": that is 1.5 l. Only where "×" says how many there are."""
    if "×" not in shown:  # no basket is open: the numbers between minus and plus tell it as well
        shown = "\n".join(f"{m[2]} × {m[1]}" for m in _COUNTER.finditer(shown))
    for words, kind, much, thing in _amounts(part):
        have = 0.0
        for line in re.finditer(rf"\b(\d+) ?[×x] ?([^\n\"“”×|]*)", shown, re.IGNORECASE):
            if thing in line[2].lower() and (size := re.search(_SIZE, line[2], re.IGNORECASE)) and _UNITS[size[2].lower()][0] == kind:
                have += int(line[1]) * float(size[1]) * _UNITS[size[2].lower()][1]
        if have and abs(have - much) > 0.001:
            return f"in the basket is {have:g} {kind} of {thing}, and the TASK says {words} = {much:g} {kind}: change the number there"
    return ""


def same_thing(asked: str, line: str) -> bool:
    """Is this line another pack of what is asked for? "2 litres of milk" and "Milk 500 ml"."""
    return any(kind == _UNITS[size[2].lower()][0] and thing in line.lower() for _, kind, _, thing in _amounts(asked) for size in re.finditer(_SIZE, line, re.IGNORECASE))


def packs(asked: str, labels: Sequence[str]) -> dict[str, tuple[int, str]]:
    """How many of which pack make "a dozen eggs" and "2 litres of milk": {"Eggs, 12 pieces": (1, "a dozen eggs"), "Milk 1 l": (2, …)}. The fewest packs."""
    found: dict[str, tuple[int, str]] = {}
    for words, kind, much, thing in _amounts(asked):
        fits = []
        for label in dict.fromkeys(labels):
            size = re.search(_SIZE, label, re.IGNORECASE)
            if size is None or thing not in label.lower() or _UNITS[size[2].lower()][0] != kind or len(label) > 60:
                continue
            times = much / (float(size[1]) * _UNITS[size[2].lower()][1])
            if times >= 1 and abs(times - round(times)) < 0.001:
                fits.append((round(times), label))
        if fits:
            found[min(fits)[1]] = (min(fits)[0], words)
    return found


def never_done(part: str, steps: Sequence[str], shown: str) -> str:
    """What is missing for "save it as a draft" if nothing was pressed that could save it and nothing says that it is saved; else ""."""
    if _SEARCH.match(part) and not any(not s.startswith(_NOT_A_STEP) for s in steps):
        return "nothing was searched for yet"
    if _BOOKS.match(part) and not _BOOKED.search(" ".join(_NOT_SO.sub(" ", _TYPED.sub(" ", s)) for s in (*(s for s in steps if not s.startswith(_NOT_A_STEP)), shown.partition("address bar:")[2].partition("\n")[2] or shown))):
        return "nothing on the screen says that it is booked, and it is not at the payment yet. Go on with the next step there"
    if (m := _SWITCH.match(part)) and (m["first"] or m["last"] or (m["other"] or "").lower() in ("enable", "activate", "disable", "deactivate")):  # "switch off the newsletter"
        want = (m["first"] or m["last"]).lower() if m["verb"] else "on" if m["other"].lower() in ("enable", "activate") else "off"
        by_name = r"\b(?:turn|switch|disable|deactivate|unsubscribe|stop|mute|enable|activate|allow|on|off)\b"
        if not any(f" is {want} now" in s or any(re.search(by_name, label, re.IGNORECASE) for label in _CLICKED.findall(s)) for s in steps if not s.startswith(_NOT_A_STEP)) and f"({want})" not in shown:
            return f"no step switched anything {want}: open the part of the settings where it stands"
    if off := amount_off(part, shown):
        return off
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


_STILL_ASKS = re.compile(r"^.{0,60}?(?:\bplease (?:choose|select|enter|fill|pick|provide|tick|check|accept|add|complete|answer|correct)\b|\bfield (?:is|are) required\b|\brequired field"
                         r"|\bcan(?:'t|’t|not) be (?:empty|blank)\b|\bmust (?:select|choose|enter|accept|fill)\b).{0,70}$", re.IGNORECASE | re.MULTILINE)  # fmt: skip
_HANDS_IN = re.compile(r"\b(?:confirm|submit|save|send|continue|next|book|reserve|apply|register|request|finish|complete|create|sign up|check\s?out|place|update)\b", re.IGNORECASE)


def still_asks(history: Sequence[str], shown: str) -> str:
    """"Confirm" was clicked, and the page answers "Please choose a reason": the button is still there, and nothing went through.
    The words of the page are never passed on: they may come from a stranger, and this answer counts as said by the program."""
    clicks = [m[1] for h in history[-3:] for m in _CLICKED.finditer(h)]
    if not clicks or not _HANDS_IN.search(clicks[-1]) or clicks[-1] not in shown or not _STILL_ASKS.search(shown):
        return ""
    return f"“{clicks[-1][:40]}” is still there, and the form seems to miss something. Look which box is empty or which choice is not made, set it as the TASK says, then click it again"


def hands_in(label: str) -> bool:
    return len(label.split()) <= 5 and bool(_HANDS_IN.search(label))


_NOTHING_YET = re.compile(r"\W*(?:(?:please )?(?:choose|select|pick)\b.{0,30}|none selected|not selected|bitte (?:aus)?wählen)\W*", re.IGNORECASE)


def not_chosen(lists: Sequence[tuple[str, str]]) -> list[str]:
    """The lists of a form, (name, value), that still stand on "Choose…"."""
    return [name[:40] for name, value in lists if name and _NOTHING_YET.fullmatch(value or "")]


_DID = (("saved", r"save|bookmark"), ("added", r"add"), ("sent", r"send"), ("deleted|removed", r"delete|remove"), ("liked", r"like"), ("followed", r"follow"), ("downloaded", r"download"), ("booked", r"book|reserve"))
_SOME = r"\d{1,2}|two|three|four|five|six|seven|eight|nine|ten"
_IN_NUMBERS = {w: n for n, w in enumerate("two three four five six seven eight nine ten".split(), 2)}


def truly_counted(result: str, steps: Sequence[str]) -> str:
    """"Four were saved", and two were: the sentence with the wrong number gives way to what was pressed. Only where each press was
    for one thing by its name or its row; one button for all that is ticked may well do ten at once."""
    for said, verb in _DID:
        claim = re.compile(rf"(?<!than )(?<!under )(?<!over )(?<!least )(?<!below )(?<!above )(?<!to )(?<![\d.,:–₹$€£-])\b(?P<a>{_SOME})\b(?! ?(?:%|[$€£₹.,:–-]?\d|percent|stars?|years?|months?|weeks?|days?|hours?|minutes?|seconds?))(?: (?!of\b)[\w-]+){{0,5}}? (?:(?:were|was|are|have|has|been|successfully|now) ){{1,3}}(?:{said})\b|\b(?:{said}) (?:all |the |these )?(?P<b>{_SOME})\b", re.IGNORECASE)
        parts = re.split(r"(?<=[.!?])(\s+)", result)
        wrong = [i for i, p in enumerate(parts) if (m := claim.search(p)) and (word := (m["a"] or m["b"]).lower())]
        if not wrong:
            continue
        done: dict[str, None] = {}
        for step in steps:
            for m in re.finditer(r"\bclicked “(?P<label>[^”]*)”(?: \(beside (?P<row>[^)]*)\))?", step):
                if re.match(rf"(?:{verb})\b", m["label"], re.IGNORECASE):
                    done[(m["row"] or re.sub(rf"^(?:{verb})\b(?: to \w+)?\s*", "", m["label"], flags=re.IGNORECASE)).strip()[:70]] = None
        if not done or any(len(x) < 3 for x in done):
            continue
        for i in wrong:
            m = claim.search(parts[i])
            word = (m["a"] or m["b"]).lower() if m else "0"
            if (int(word) if word.isdigit() else _IN_NUMBERS[word]) > len(done):
                name = said.partition("|")[0]
                parts[i] = f"{name.capitalize()}: {len(done)} ({'; '.join(done)})."
        result = "".join(parts)
    return result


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


def farther(asked: str, lines: list[str], number: int) -> str:
    """The control with this number belongs to a farther place, while a nearer one has something free. For "the nearest", before it is clicked."""
    if not re.search(r"\b(?:nearest|closest)\b", asked, re.IGNORECASE):
        return ""
    at = next((i for i, line in enumerate(lines) if f"[{number}]" in line), -1)
    own = [m for line in lines[max(0, at - 2) : at + 1][::-1] if at >= 0 for m in _AWAY.finditer(line) if m["unit"] != "m" or re.match(r"\s*(?:away|from)\b", line[m.end():], re.IGNORECASE)]
    free = next((x for x in by_distance(lines) if not _NOT_FREE.search(x[1])), None)
    if not own or free is None:
        return ""
    unit, far = own[0]["unit"].lower(), float(own[0]["n"].replace(",", "."))
    far *= 1.609 if unit.startswith("mi") else 0.001 if unit == "m" or unit.startswith("met") else 1.0
    return f"this is {own[0][0]} away. Nearer, and with something free: {free[1]}" if far > free[0] + 0.001 else ""


_COUNTS = {"a": 1, "an": 1, "one": 1, "single": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_HOW_MANY = re.compile(rf"\b(?P<n>\d{{1,2}}|{'|'.join(_COUNTS)}) (?:(?!and\b|the\b)[\w-]+ ){{0,2}}?(?:tickets?|seats?)\b", re.IGNORECASE)


_BOUND = re.compile(r"\b(?P<how>less than|fewer than|under|below|at most|no more than|not more than|up to|maximum(?: of)?|max|more than|over|above|at least|minimum(?: of)?) (?P<sign>₹|\$|€|£)? ?(?P<n>\d[\d,]*(?:\.\d+)?)(?: (?P<unit>[a-z]+))?", re.IGNORECASE)
_UPWARD = re.compile(r"more than|over|above|at least|min", re.IGNORECASE)
_OPEN_BOUND = re.compile(r"less than|fewer than|under|below|more than|over|above", re.IGNORECASE)


def beyond_limit(asked: str, at: tuple[int, int], texts: Sequence[tuple[tuple[int, int], str]]) -> str:
    """"The ones for less than 3 years of experience", and beside this button stands "5 to 8 years". ``at``: the middle of the
    button, ``texts``: what is written, and the middle of it. Only if one text of that kind is clearly the nearest, and surely does not fit."""
    for limit in _BOUND.finditer(asked):
        if re.search(r"\b(?:no|not) $", asked[:limit.start()], re.IGNORECASE):
            continue
        most, unit, sign = float(limit["n"].replace(",", "")), (limit["unit"] or "").lower().rstrip("s"), limit["sign"]
        if not sign and len(unit) < 2:
            continue
        number = r"(\d[\d,]*(?:\.\d+)?)"
        has = re.compile(rf"{re.escape(sign)} ?{number}(?: ?(?:to|-|–) ?{re.escape(sign)}? ?{number})?" if sign else rf"\b{number}(?: ?(?:to|-|–) ?{number})? {re.escape(unit)}s?\b", re.IGNORECASE)
        near = sorted(((abs(x - at[0]) * 0.1 + abs(y - at[1]), m) for (x, y), text in texts if len(found := list(has.finditer(text))) == 1 for m in found), key=lambda f: f[0])
        if not near or near[0][0] > 150 or len(near) > 1 and near[1][0] < near[0][0] * 1.5 + 4:
            continue
        low, high = (float(v.replace(",", "")) for v in (near[0][1][1], near[0][1][2] or near[0][1][1]))
        shut = _OPEN_BOUND.match(limit["how"]) and not re.search(r"\b(?:no|not) more than", limit["how"], re.IGNORECASE)
        wrong = (high <= most if shut else high < most) if _UPWARD.match(limit["how"]) else (low >= most if shut else low > most)
        if wrong:
            return f"“{near[0][1][0]}” stands beside it, and the TASK says “{limit[0]}”"
    return ""


def how_many(asked: str) -> int:
    """"Book a ticket": one. 0 if the number is not said ("book tickets")."""
    m = _HOW_MANY.search(asked)
    return (int(m["n"]) if m["n"].isdigit() else _COUNTS[m["n"].lower()]) if m else 0


SEAT = re.compile(r"\W*(?P<row>[A-Z]{1,2})[ -]?(?P<nr>\d{1,2})\W*")
_SCREEN = re.compile(r"\b(?:screen|stage)\b", re.IGNORECASE)
_OWN_SEAT = re.compile(r"\b(?:cheap\w*|lowest|seats? (?:number )?[A-Z]{0,2} ?\d|front row|first row|last row|back row|corner|aisle|recliners?)\b|\b(?!(?:a|an|one)\b)[A-Z]\d{1,2}\b", re.IGNORECASE)


def best_seats(asked: str, places: Sequence[tuple[str, int, int]], texts: Sequence[tuple[str, int]], count: int) -> list[str]:
    """In a cinema or hall: the free seats that see best, next to each other, in the middle of a row and a little behind the centre.
    ``places``: (name, x, y) of what can be clicked, ``texts``: (words, y). [] if this is no such plan, or the user said which seat."""
    seats = [(name, m["row"], x, y) for name, x, y in places if (m := SEAT.fullmatch(name))]
    rows: dict[str, list[tuple[int, int, str]]] = {}
    for name, row, x, y in seats:
        rows.setdefault(row, []).append((x, y, name))
    screen = [y for words, y in texts if _SCREEN.search(words) and len(words) < 40]
    if len(seats) < 12 or len(rows) < 3 or count < 1 or not screen or _OWN_SEAT.search(asked):
        return []
    high = {row: sum(y for _, y, _ in there) / len(there) for row, there in rows.items()}
    front, back = (max(high.values()), min(high.values())) if screen[-1] > max(high.values()) else (min(high.values()), max(high.values()))
    if screen[-1] == front or front == back or min(high.values()) <= screen[-1] <= max(high.values()):
        return []  # the screen is not at one end: no plan that I understand
    left, right = min(x for _, _, x, _ in seats), max(x for _, _, x, _ in seats)
    step = min((b[0] - a[0] for there in rows.values() for a, b in zip(sorted(there), sorted(there)[1:]) if b[0] > a[0]), default=0)
    best: list[tuple[float, list[str]]] = []
    for row, there in rows.items():
        there.sort()
        for i in range(len(there) - count + 1):
            block = there[i : i + count]
            if any(b[0] - a[0] > step * 1.5 for a, b in zip(block, block[1:])):
                continue  # a taken one or an aisle is between them
            aside = abs((block[0][0] + block[-1][0]) / 2 - (left + right) / 2) / max(1, right - left)
            best.append((aside + 0.5 * abs((high[row] - front) / (back - front) - 0.6), [name for *_, name in block]))
    return min(best)[1] if best else []


def other_count(asked: str, label: str) -> str:
    """The button "2 seats" for "book a ticket"."""
    wanted, m = how_many(asked), re.fullmatch(r"\W*(\d{1,2}) (?:tickets?|seats?|persons?|people|adults?)\W*", label, re.IGNORECASE)
    return f"the user asked for {wanted}, and this is {m[1]}" if wanted and m and int(m[1]) != wanted else ""


_SORTS = {  # words for the same thing that is counted
    "people": r"people|persons?|guests?|diners?|passengers?|travell?ers?|pax|party(?: size)?|covers", "adults": r"adults?", "children": r"child(?:ren)?|kids?",
    "nights": r"nights?", "rooms": r"rooms?", "tickets": r"tickets?|seats?", "copies": r"cop(?:y|ies)", "bags": r"(?:bags?|suitcases?)",
}  # fmt: skip


def wrong_number(asked: str, said: Sequence[str]) -> str:
    """The page is about to book for "2 people", and the user said "4 people". ``said``: the lines of the page and its boxes ("People 2"),
    without what was typed: "4 people" in a box for wishes changes nothing. Only a part of a line that says nothing else counts, so not "seen by 12 people"."""
    parts = [p.strip() for line in said for p in re.split(r"[,;·•|\n]| – | - ", line)]
    for words in _SORTS.values():
        wanted = {_number(m[1]) for m in re.finditer(rf"\b(\d{{1,2}}|{'|'.join(_COUNTS)}) (?:{words})\b", asked, re.IGNORECASE)}
        if len(wanted) != 1:
            continue
        there = [(p, _number(m[1] or m[2])) for p in parts if (m := re.fullmatch(rf"(?:for )?(\d{{1,2}}) (?:{words})|(?:number of )?(?:{words})(?: of)?:? (\d{{1,2}})", p, re.IGNORECASE))]
        if there and not any(n in wanted for _, n in there):
            return f"the page has “{there[0][0]}”, and the user asked for {min(wanted)}"
    return ""


_DATE_BOX = re.compile(r"(?:date|day|(?:travel|journey|departure|visit|event|booking|reservation) date|date of (?:the )?(?:journey|travel|visit|event|booking)|(?:pick|choose|select) a (?:date|day))\W*", re.IGNORECASE)
_ONLY_TIME = re.compile(r"\d{1,2}(?:[:.]\d\d)?\s*(?:[ap]\.?m\.?)|\d{1,2}:\d\d", re.IGNORECASE)
_OTHER_DAYS = re.compile(r"\b(?:if|unless|after|before|until|till|between|earliest|soonest|next free|or)\b", re.IGNORECASE)


def wrong_day(asked: str, boxes: Sequence[tuple[str, str]], today: date) -> str:
    """The box "Date" says "25 December" or "7:30 pm", and the user said 26 December. ``boxes``: what they are called and what is in them.
    Only with one day in the task and one such box: a way back or a birthday is something else."""
    said = {m[0].lower(): m[0] for m in dates.DAY.finditer(asked)}
    mine = [(label, value.strip()) for label, value in boxes if _DATE_BOX.fullmatch(label.strip()) and value.strip()]
    if len(said) != 1 or len(mine) != 1 or _OTHER_DAYS.search(asked):
        return ""
    (day,), (label, value) = said.values(), mine[0]
    if _ONLY_TIME.fullmatch(value):
        return f"the box “{label.strip()}” holds “{value}”, which is no day, and the user said {day}"
    try:
        there = dates.DAY.search(value)
        return f"the box “{label.strip()}” says “{value}”, and the user said {day}" if there and dates.parse_day(there[0], today) != dates.parse_day(day, today) else ""
    except ValueError:
        return ""


def _number(word: str) -> int:
    return int(word) if word.isdigit() else _COUNTS[word.lower()]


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
_CLOCK = re.compile(r"(?:at )?\d{1,2}(?:[:.]\d{2})? ?(?:[ap]\.?m\.?|o'clock|uhr)?", re.IGNORECASE)
_NUMBERS = re.compile(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|hundred|none|zero|half)\b", re.IGNORECASE)


def wrong_box(label: str, text: str) -> bool:
    """A name in the box "Price per kg": the box beside it was meant."""
    if re.search(r"\b(?:date|day|when|check.?(?:in|out))\b", label, re.IGNORECASE) and not re.search(r"\b(?:time|hour)", label, re.IGNORECASE) and _CLOCK.fullmatch(text.strip()) and not text.strip().isdigit():
        return True  # "7:30 pm" in the box "Date"
    return bool(_FOR_A_NUMBER.search(label)) and not _NUMBERS.search(text)


def in_range(text: str, options: Sequence[str]) -> str:
    """"25" in the list "Under 18 | 18 to 60 | Over 60": the one option it belongs to, or ""."""
    if not re.fullmatch(r"\d{1,6}", text.strip()):
        return ""
    n, fits = int(text), []
    for o in options:
        if m := re.fullmatch(r"\D{0,3}(\d+) ?(?:-|–|to|until|bis) ?(\d+)\D*", o.strip(), re.IGNORECASE):
            fits += [o] if int(m[1]) <= n <= int(m[2]) else []
        elif m := re.fullmatch(r"(?:under|below|less than|up to) (\d+)\D*", o.strip(), re.IGNORECASE):
            fits += [o] if n < int(m[1]) or n == int(m[1]) and o.strip().lower().startswith("up to") else []
        elif m := re.fullmatch(r"(?:over|above|more than|older than) (\d+)\D*|(\d+) ?(?:\+|and (?:over|above|older|more)|or (?:over|above|older|more))\D*", o.strip(), re.IGNORECASE):
            fits += [o] if m[1] and n > int(m[1]) or m[2] and n >= int(m[2]) else []
    return fits[0] if len(fits) == 1 else ""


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


_TITLE = re.compile(r"(?:event |entry |meeting |appointment |add )?(?:title|subject|summary|what|name of the (?:event|entry|meeting))\b", re.IGNORECASE)


def whole_title(task: str, box: str, text: str) -> str:
    """"put lunch with Maple Leaf into my calendar", and the AI types only "Maple Leaf" as the title: what is it about, then? The words of the task."""
    if not text.strip() or not _TITLE.match(box.strip()):
        return ""
    m = re.search(rf"\b((?!(?:a|an|the|my|me|it|that|this|one|and|go|meet|along|together|filled?)\b)[\w-]+ with {re.escape(' '.join(text.split()))})\b", task, re.IGNORECASE)
    return m[1][:1].upper() + m[1][1:] if m else ""
