"""What Sky remembers: facts the user told it, words it learned, and the conversation.

Everything is kept in one small file on this laptop that the user can read, correct by voice and empty.
Facts are found again by fixed rules and said in the user's own words. The small AI only gets them to read:
asked for a name it had been told a minute before, it said it did not know it.

The order (commands, then memory, then the AI with facts and the last sentences) and the rule that passing
moods and secrets are not kept follow what open Jarvis projects do; no code is taken from them.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from . import talk

MOST_FACTS = 200
MOST_TURNS = 60
KEEP_TURNS = 30 * 86400  # seconds
TALKING = 180  # seconds after an answer in which "that" and "yes" can mean it


@dataclass(slots=True)
class Fact:
    text: str  # "my exam is on Friday", as the user said it
    about: str  # "exam"; "" if it is about nothing in particular
    value: str  # "on Friday"
    at: float


@dataclass(slots=True)
class Turn:
    said: str
    answer: str
    kind: str  # talk | do
    at: float


_SECRET = re.compile(
    r"\b(?:pass ?words?|pass ?codes?|pass ?phrases?|pins?|pin (?:code|number)|otp|cvv|upi pin|credit card|debit card|card number|account number|bank account|aadhaar|aadhar|pan (?:card|number)|ssn|"
    r"(?:api|secret|private|activation) keys?|recovery (?:code|phrase))\b|\b(?:\d[ -]?){9,}\b(?!.*@)|\b(?:sk|gsk|nvapi|ghp)[-_]\w{8,}", re.IGNORECASE)  # fmt: skip
_PHONE = re.compile(r"\b(?:phone|mobile|contact|whatsapp|telephone)\b", re.IGNORECASE)
_MOODS = frozenset(
    "hot cold warm slow laggy lagging broken crashing crashed frozen stuck dead overheating working low full empty tired busy fine good bad great okay ok terrible annoying weird sleeping sleepy noisy "
    "loud dirty charging updating loading failing dark bright small big happy sad angry nervous bored hungry sick ill ready done late early sure sorry back here there right wrong not very so too a an "
    "bit little really quite pretty of is are be being just still always never now also lost open closed off on running gone missing it this that the and".split())  # fmt: skip
_NO_NAME = frozenset("later back tomorrow tonight anything whatever sir sky buddy man dude when if not sure fine good going tired here the a an maybe".split())
_TIME = re.compile(
    r"\b(?:today|tonight|tomorrow|yesterday|(?:next|this|last|coming) (?:week|month|year|weekend|\w+day)|(?:mon|tues|wednes|thurs|fri|satur|sun)day|january|february|march|april|may|june|july|august|"
    r"september|october|november|december|\d{1,2}(?::\d\d)? ?(?:am|pm|o'?clock)|\d{1,2}(?:st|nd|rd|th))\b", re.IGNORECASE)  # fmt: skip

_REMEMBER = re.compile(r"(?:please |can you |could you |sky,? |also |and )*(?:remember|(?:keep|bear) in mind|don'?t forget|(?:make a )?note)(?: that| this)?[:,]? (?P<what>.{4,300})", re.IGNORECASE | re.DOTALL)
_NAME = re.compile(r"(?:(?:hi|hello|hey|so|well|actually|no)[, ]+)*(?:my (?:full )?name is|my name's|i am called|people call me|(?:you can |please )*call me) (?P<v>[^\W\d_][\w'.-]*(?: [^\W\d_][\w'.-]*){0,2})", re.IGNORECASE)
_MY_IS = re.compile(r"(?:(?:so|well|actually|no|and|also)[, ]+)*my (?P<about>[^\W\d_][\w'’-]*(?: [\w'’-]+){0,4}?) (?:is|are|will be|was) (?P<value>.{1,160})", re.IGNORECASE | re.DOTALL)
_IS_MY = re.compile(r"(?P<value>[^\W\d_][\w'’.@-]*(?: [\w'’.@-]+){0,4}) is my (?P<about>[^\W\d_][\w'’-]*(?: [\w'’-]+){0,3})", re.IGNORECASE)
_ABOUT_ME = (
    (re.compile(r"i (?:live|stay) (?:in|at|near|with) (?P<value>.{2,80})", re.IGNORECASE), "live"),
    (re.compile(r"i work (?:in|at|for|as|with) (?P<value>.{2,80})", re.IGNORECASE), "work"),
    (re.compile(r"i(?:'m| am) from (?P<value>.{2,60})", re.IGNORECASE), "from"),
    (re.compile(r"i(?:'m| am) (?P<value>\d{1,3} years old)", re.IGNORECASE), "age old"),
    (re.compile(r"i(?:'m| am) (?P<value>(?:a|an) [\w -]{3,50})", re.IGNORECASE), "job am"),
    (re.compile(r"i (?:am studying|study|am learning) (?P<value>.{2,80})", re.IGNORECASE), "study"),
    (re.compile(r"i (?:really )?(?:like|love|prefer|enjoy) (?P<value>.{2,80})", re.IGNORECASE), ""),
    (re.compile(r"i (?:really )?(?:hate|dislike|don'?t like|do not like|am allergic to) (?P<value>.{2,80})", re.IGNORECASE), ""),
    (re.compile(r"i(?: have|'ve got| have got) (?:a|an|my|the|another|two|three)\b (?P<value>.{3,120})", re.IGNORECASE | re.DOTALL), "="),
)  # fmt: skip
_VAGUE = re.compile(r"(?:it|this|that|these|those|you|him|her|them|to|how|when|what|the (?:way|idea|answer|joke))\b", re.IGNORECASE)

_LIST = re.compile(
    r"(?:(?:what|which things) (?:all )?(?:do|can|did) you (?:remember|know|have)(?: about me| of me|(?: things)? (?:that )?i told you)?|what have i told you|(?:show|tell|list|open)(?: me)? (?:your memory|what you (?:remember|know)(?: about me)?|(?:all )?(?:the |your )?(?:facts|memories))|"
    r"what is in your memory|do you know (?:anything|something) about me|who am i(?: to you)?)", re.IGNORECASE)  # fmt: skip
_FORGET_ALL = re.compile(r"(?:please )?(?:forget (?:everything|all|all of it|all that)(?: (?:about me|you know|you remember|i told you).*)?|(?:clear|delete|erase|empty|reset|wipe) (?:your|the|my|all) (?:memory|memories))", re.IGNORECASE)
_FORGET = re.compile(r"(?:please |can you |now )*(?:forget|don'?t remember|do not remember|stop remembering|remove from (?:your )?memory)(?: that| about)? (?P<what>.{2,160})", re.IGNORECASE)
_TEACH = re.compile(r"(?:please |from now on,? |remember(?: that)?,? )*(?:when|if|whenever) i (?:say|type|tell you) [\"“']?(?P<words>.{2,80}?)[\"”']?,? (?:then )?(?:you (?:should |must |have to )?|please |it means |i mean |that means )*(?P<do>(?:" + talk._ACTS + r")\b.{2,200})", re.IGNORECASE)

_ASKS = re.compile(r"(?:(?:so|and|but|okay|ok|hey|sky|then|well|now)[, ]+)*(?:(?:do|can|could|did) you (?:still )?(?:remember|know|recall|tell me)|tell me|say|what|when|where|who|which|how (?:old|much|many)|is|are|was|am i|do i|did i)\b", re.IGNORECASE)
_MINE = re.compile(r"\b(?:my|mine|me|i|i'm|i've)\b", re.IGNORECASE)
_LAST_WORDS = re.compile(r"(?:do you (?:remember|know) )?what (?:did|have) i (?:just |last )?(?:say|said|ask|asked|tell|told|type|typed|write)(?: (?:to )?you)?(?: (?:just now|before|last|now|earlier))?|what was my last (?:question|message|instruction|command|sentence)|repeat what i (?:just )?said", re.IGNORECASE)
_LAST_ANSWER = re.compile(r"(?:please )?(?:(?:say|repeat|tell me) (?:it|that|your (?:last )?answer)(?: once more| (?:one more time|once again|again))?|what did you (?:just )?say(?: again| just now)?|come again|pardon(?: me)?|say again)", re.IGNORECASE)
_LAST_DONE = re.compile(r"what (?:did|have) you (?:just |last )?(?:do|done|did)(?: (?:just now|now|before|today|so far|for me|last))*|what was the last thing (?:that )?you did", re.IGNORECASE)
_TALKED = re.compile(r"what (?:did|have|were) (?:we|you and i) (?:just )?(?:talk(?:ed|ing)?|discuss(?:ed|ing)?|speak(?:ing)?|spoken)(?: (?:about|of))?(?: .{0,20})?", re.IGNORECASE)

_SMALL = frozenset(
    "the a an my mine me i is are was were am be been do does did you your u can could will would what when where who whom which how why tell know remember recall about that this it to of in on at for from and or "
    "still just please have has had told said say called name's got there again exactly much many so but then sky now".split())  # fmt: skip


def _words(text: str) -> set[str]:
    """The words that carry the meaning, without endings."""
    return {re.sub(r"(?<=\w{3})(?:'s|ies|es|s|ing|ed|e|y)$", "", w) for w in re.findall(r"[^\W_]+(?:['’][^\W_]+)?", text.lower().replace("’", "'")) if w not in _SMALL}


_FLIP = {
    "i": "you", "me": "you", "my": "your", "mine": "yours", "myself": "yourself", "i'm": "you're", "i've": "you've", "i'll": "you'll", "i'd": "you'd", "am": "are",
}  # fmt: skip


def to_user(text: str) -> str:
    """"My exam is on Friday" as Sky says it: "your exam is on Friday"."""
    text = re.sub(r"\b(i) was\b", "you were", text.replace("’", "'"), flags=re.IGNORECASE)
    return re.sub(r"[\w']+", lambda m: _FLIP.get(m[0].lower(), m[0]), text)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def secret(text: str) -> bool:
    """Passwords, codes and card numbers are never kept, not even when asked for."""
    return bool(_SECRET.search(text)) and not (_PHONE.search(text) and not re.search(r"\b(?:card|account|pin|otp|key|password)\b", text, re.IGNORECASE))


def _day(at: float) -> str:
    days = (datetime.now().date() - datetime.fromtimestamp(at).date()).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"on {datetime.fromtimestamp(at):%d %B}".replace(" 0", " ")


class Memory:
    def __init__(self, path: Path, keep_talk: Callable[[], bool] = lambda: True) -> None:
        self.path, self.keep_talk = path, keep_talk
        self.facts: list[Fact] = []
        self.turns: list[Turn] = []
        self.phrases: dict[str, str] = {}  # "i need my mail": "open Gmail"
        self._lock = threading.RLock()
        self._load()

    # ----------------------------------------------------------------- the file

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.facts = [Fact(**f) for f in data.get("facts", [])]
            self.turns = [t for t in (Turn(**t) for t in data.get("talk", [])) if time.time() - t.at < KEEP_TURNS]
            self.phrases = {str(k): str(v) for k, v in data.get("phrases", {}).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            pass  # none yet, or damaged by hand: begin again

    def save(self) -> None:
        with self._lock:
            talk = [asdict(t) for t in self.turns if t.kind == "talk"] if self.keep_talk() else []
            data: dict[str, Any] = {"facts": [asdict(f) for f in self.facts], "phrases": self.phrases, "talk": talk}
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_suffix(".new")
                new.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
                new.replace(self.path)
            except OSError:
                pass  # it is still known until the program ends

    def clear(self) -> None:
        with self._lock:
            self.facts, self.turns, self.phrases = [], [], {}
            self.save()

    def clear_talk(self) -> None:
        with self._lock:
            self.turns = []
            self.save()

    # ------------------------------------------------------------- the conversation

    def said(self, words: str, answer: str, kind: str) -> None:
        if secret(words) or secret(answer):
            return
        with self._lock:
            self.turns.append(Turn(words[:400], answer[:700], kind, time.time()))
            del self.turns[:-MOST_TURNS]
            if kind == "talk":
                self.save()

    def talking(self) -> bool:
        """Is this in the middle of a conversation?"""
        return bool(self.turns) and self.turns[-1].kind == "talk" and time.time() - self.turns[-1].at < TALKING

    def was_asked(self) -> bool:
        """Did Sky end with a question a moment ago, so that a bare "yes" is an answer?"""
        return self.talking() and self.turns[-1].answer.rstrip().endswith("?")

    def last_answer(self) -> str:
        return self.turns[-1].answer if self.talking() else ""

    def last_question(self) -> str:
        """What was asked last, for "look it up"."""
        return next((t.said for t in reversed(self.turns[-4:]) if t.kind == "talk" and time.time() - t.at < 600), "")

    def for_ai(self, now: str, turns: int = 5) -> tuple[str, list[dict[str, str]]]:
        """The facts that matter for these words, and the last sentences of both sides."""
        wanted = _words(now)
        with self._lock:
            about_them = bool(_MINE.search(now))
            useful = [f for f in self.facts if f.about == "name" or about_them or wanted & _words(f.text)]
            ranked = sorted(useful, key=lambda f: (f.about == "name", len(wanted & _words(f.text)), f.at), reverse=True)[:8]
            recent = [t for t in self.turns[-turns:] if time.time() - t.at < 3600]
        messages = []
        for t in recent:
            messages += [{"role": "user", "content": t.said[:300]}, {"role": "assistant", "content": t.answer[:300] or "Done."}]
        return "\n".join(f"- The user's name is {f.value}." if f.about == "name" else f"- The user said {_day(f.at)}: “{f.text}”" for f in ranked), messages

    # ------------------------------------------------------------------ learning

    def _keep(self, text: str, about: str, value: str) -> None:
        with self._lock:
            about = about.lower().strip()
            old = [f for f in self.facts if about and f.about == about or f.text.lower() == text.lower()]
            for f in old:
                self.facts.remove(f)
            self.facts.append(Fact(text.strip(), about, value.strip(), time.time()))
            del self.facts[:-MOST_FACTS]
            self.save()

    def _find_fact(self, text: str, asked: bool) -> Fact | None:
        """What there is to remember in a sentence. ``asked``: the user said "remember"."""
        text = " ".join(text.split()).strip(" .!")
        if m := _NAME.fullmatch(text):
            words = m["v"].lower().split()
            if not set(words) & _NO_NAME:
                name = m["v"] if m["v"] != m["v"].lower() else m["v"].title()
                return Fact(f"my name is {name}", "name", name, 0.0)
            return None
        if text.endswith("?"):
            return None
        if (m := _MY_IS.fullmatch(text)) and not re.match(r"(?:that|to|not)\b", m["about"], re.IGNORECASE):
            if asked or not set(re.findall(r"[\w']+", m["value"].lower())) <= _MOODS and not re.match(r"(?:not|very|too|so|\w+ing)\b", m["value"], re.IGNORECASE):
                return Fact(text, m["about"], m["value"], 0.0)
        elif (m := _IS_MY.fullmatch(text)) and not re.match(r"(?:what|who|when|where|which|how|this|that|it|here|there|he|she)\b", text, re.IGNORECASE):
            return Fact(f"my {m['about']} is {m['value']}", m["about"], m["value"], 0.0)
        for pattern, about in _ABOUT_ME:
            if (m := pattern.fullmatch(text)) and not _VAGUE.match(m["value"]) and not set(re.findall(r"[\w']+", m["value"].lower())) <= _MOODS:
                if about == "=":
                    if not _TIME.search(m["value"]):
                        continue  # "I have a question" is nothing to keep; "I have a meeting on Monday" is
                    about = " ".join(re.split(r"\b(?:on|at|in|with|for|today|tomorrow|tonight|next|this|and|about)\b", m["value"].lower())[0].split()[:3])
                return Fact(text, about, m["value"], 0.0)
        return Fact(text, "", "", 0.0) if asked else None

    def learn(self, text: str) -> str | None:
        """Keep what the user tells about themself. Returns what to answer, "" if the AI should answer, None if there is nothing."""
        asked = _REMEMBER.fullmatch(text.strip())
        if asked and re.match(r"(?:me|to|when|if|for|in|it as|this as|that as)\b", asked["what"], re.IGNORECASE):
            asked = None  # "remember me", "note for Gmail: ..."
            return None
        what = asked["what"] if asked else text
        fact = self._find_fact(what, bool(asked))
        if fact is None:
            return None
        if secret(what):
            return "I do not keep passwords, codes or card numbers. Please use a password manager for them."
        self._keep(fact.text, fact.about, fact.value)
        if fact.about == "name":
            return f"Nice to meet you, {fact.value}. I will remember your name."
        plain = asked or _MY_IS.fullmatch(fact.text)
        return f"I will remember: {to_user(fact.text)}." if plain else ""

    def teach(self, words: str, instruction: str) -> None:
        with self._lock:
            self.phrases[plain(words)] = instruction.strip(" .")
            self.save()

    def learned(self, words: str) -> str:
        """The instruction these words stand for, as the user taught or confirmed it."""
        return self.phrases.get(plain(words), "")

    # --------------------------------------------------------------- remembering

    def command(self, text: str) -> str | None:
        """Everything that is only about the memory; None if it is something else."""
        bare = " ".join(text.replace("’", "'").split()).strip(" .!?")
        if m := _TEACH.fullmatch(bare):
            self.teach(m["words"], m["do"])
            return f"All right. When you say “{m['words']}”, I do this: {m['do']}."
        if _LIST.fullmatch(bare):
            return self.everything()
        if _FORGET_ALL.fullmatch(bare):
            count = len(self.facts) + len(self.phrases)
            self.clear()
            return f"I have forgotten everything: {count} things and our conversation." if count else "I have forgotten our conversation. There was nothing else."
        if m := _FORGET.fullmatch(bare):
            return self._forget(m["what"])
        return self.recall(bare)

    def everything(self) -> str:
        if not self.facts and not self.phrases:
            return "You have not told me anything to remember yet. Say, for example, “remember that my exam is on Friday”."
        lines = [f"• {_capital(to_user(f.text))}" for f in self.facts[-12:]]
        lines += [f"• “{words}” means: {do}" for words, do in list(self.phrases.items())[-6:]]
        more = len(self.facts) + len(self.phrases) - len(lines)
        return "This is what I remember:\n" + "\n".join(lines) + (f"\n… and {more} more." if more > 0 else "")

    def lines(self) -> str:
        return "\n".join(f.text for f in self.facts)

    def correct(self, lines: str) -> None:
        """The list as the user changed it by hand in the settings."""
        wanted = [line.strip() for line in lines.splitlines() if line.strip()]
        if wanted == [f.text for f in self.facts]:
            return
        with self._lock:
            self.facts = [f for f in self.facts if f.text in wanted]
            for line in wanted:
                if not any(f.text == line for f in self.facts):
                    self.learn(f"remember that {line}")
            self.save()

    def _forget(self, what: str) -> str:
        with self._lock:
            if re.fullmatch(r"(?:it|this|that|the last (?:one|thing)|what i (?:just )?(?:said|told you))", what, re.IGNORECASE):
                if not self.facts:
                    return "There is nothing I remember about you."
                gone = [max(self.facts, key=lambda f: f.at)]
            else:
                wanted = _words(what)
                best = max((len(wanted & _words(f"{f.about} {f.text}")) for f in self.facts), default=0)
                gone = [f for f in self.facts if best and len(wanted & _words(f"{f.about} {f.text}")) == best and best * 2 >= len(wanted)]
                if plain(what) in self.phrases:
                    del self.phrases[plain(what)]
                    self.save()
                    return f"I have forgotten what “{what}” means."
            if not gone:
                return f"I remember nothing about “{to_user(what)}”."
            for fact in gone:
                self.facts.remove(fact)
                self.turns = [t for t in self.turns if len(_words(fact.text) & _words(t.said)) * 2 <= len(_words(fact.text))]
            self.save()
            return "I have forgotten: " + "; ".join(to_user(f.text) for f in gone) + "."

    def recall(self, question: str) -> str | None:
        """The answer to a question about the user or the conversation, from what was really said."""
        bare = question.strip(" .!?")
        if _LAST_WORDS.fullmatch(bare):
            return f"You said: “{self.turns[-1].said}”" if self.turns else "You have not said anything before that."
        if _LAST_ANSWER.fullmatch(bare) and (self.talking() or re.match(r"what|say again|come|pardon", bare, re.IGNORECASE)):
            return self.turns[-1].answer if self.turns and self.turns[-1].answer else None
        if _LAST_DONE.fullmatch(bare):
            done = [t.answer.split("\n")[0].rstrip(".") for t in self.turns if t.kind == "do" and t.answer][-4:]
            return "The last things I did: " + "; ".join(done) + "." if done else "I have not done anything yet since I was started."
        if _TALKED.fullmatch(bare):
            topics = [t.said.strip(" .?!") for t in self.turns if t.kind == "talk"][-5:]
            return "We talked about this: " + "; ".join(f"“{t[:80]}”" for t in topics) + "." if topics else "We have not talked about anything yet."
        if not _ASKS.match(bare) or not _MINE.search(bare):
            return None
        wanted = _words(bare)
        if re.search(r"\b(?:my name|who (?:am i|i am))\b|\bi(?:'m| am) called\b", bare, re.IGNORECASE):
            name = next((f.value for f in reversed(self.facts) if f.about == "name"), "")
            return f"Your name is {name}." if name else "You have not told me your name yet. Say “my name is …” and I will remember it."
        if not wanted:
            return None
        if re.search(r"\bi do\b.*\b(?:work|living|job)|\bwhat (?:am|do) i(?: do)?$", bare, re.IGNORECASE):
            wanted = {"job"}
        scored: list[tuple[float, float, str, float]] = [(len(wanted & _words(f"{f.about} {f.text}")) + 0.4 * bool(wanted & _words(f.about)), f.at, to_user(f.text), f.at) for f in self.facts]
        scored += [(len(wanted & _words(t.said)) - 0.5, t.at, to_user(t.said), t.at) for t in self.turns if t.kind == "talk" and not _question(t.said) and _MINE.search(t.said)]
        best = max(scored, default=None)
        if best and best[0] >= 0.5 * len(wanted) and best[0] > 0:
            when = f" You told me that {_day(best[3])}." if _TIME.search(best[2]) or _day(best[3]) != "today" else ""
            return _capital(best[2].rstrip(" .!")) + "." + when
        if m := re.fullmatch(r"(?:.*\b)?(?:what|when|who|what's)(?: is| are| was)? my (?P<x>[\w' -]{2,40}?)(?: is| are)?", bare, re.IGNORECASE):
            return f"You have not told me that yet. Say “remember that my {m['x']} is …” and I will keep it."
        return None

    # ------------------------------------------------------------ acting on it

    def fill(self, instruction: str) -> str:
        """"Message my manager" with the name the user gave for "my manager". Only in what is to be done, never in a text for somebody."""
        named = sorted((f for f in self.facts if f.about and f.value and len(f.value.split()) <= 6 and not _TIME.search(f.value)), key=lambda f: -len(f.about))
        if not named or not re.search(r"\bmy\b", instruction, re.IGNORECASE):
            return instruction
        if m := re.fullmatch(r"(?P<verb>(?:please |can you |just )*(?:type|write|enter|put|insert|paste)(?: in| down)?) my (?P<what>[\w' -]{2,40}?)(?P<end>(?: (?:here|there|in (?:the|this) [\w ]{3,20}))?[.!?]?)", instruction, re.IGNORECASE):
            fact = next((f for f in named if f.about == m["what"].lower()), None)
            return f"{m['verb']} {fact.value}{m['end']}" if fact else instruction
        if _question(instruction) or re.match(r"\W*(?:my|remember|forget|type|write|say|when|if|i)\b", instruction, re.IGNORECASE):
            return instruction
        body = re.search(r"\b(?:saying|say|that|with the (?:message|text|subject)|about|telling)\b|[:“\"]|(?:\b(?:and|then)|[,.;!?])\s+(?=(?:what|who|when|where|why|how|which|do|does|are|is|am|tell me|my|remember|forget|type|write)\b)", instruction, re.IGNORECASE)
        head, rest = (instruction[: body.start()], instruction[body.start() :]) if body else (instruction, "")
        for fact in named:
            head = re.sub(rf"\bmy {re.escape(fact.about)}\b(?!['’])", lambda _, v=fact.value: v, head, flags=re.IGNORECASE)  # type: ignore[misc]
        return head + rest


def plain(words: str) -> str:
    text = " ".join(re.findall(r"[\w']+", words.lower().replace("’", "'")))
    return re.sub(r"^(?:please|sky|hey sky|okay|ok) | (?:please|sky|for me)$", "", text)


def _question(text: str) -> bool:
    return text.rstrip().endswith("?") or bool(re.match(r"\W*(?:what|who|when|where|why|how|which|do|did|does|are|is|am|can|could|tell me)\b", text, re.IGNORECASE))
