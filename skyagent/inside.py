"""Working inside any program: "ask ChatGPT what rain is", "type hello in Slack", "in Claude start a new chat", "read the last answer".

What is said has up to three parts: the program, what to do there, and what to do with the answer. Nothing here is made for one program:
a chat is known by its box to write in, and the buttons by what programs usually call them."""

from __future__ import annotations

import contextlib
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import apps, inputs, instant, names, safety, screen, skills, winapi
from .editing import answer_below, last_answer
from .fields import same_words, words_in
from .inputs import Control
from .safety import Declined, Instead, Level, Risk, Unverified

if TYPE_CHECKING:
    from typing import Any as _Base  # the agent, whose methods are used here
else:
    _Base = object

ASSISTANTS = {"chatgpt": "ChatGPT", "chat gpt": "ChatGPT", "gpt": "ChatGPT", "claude": "Claude", "gemini": "Gemini", "copilot": "Copilot", "perplexity": "Perplexity",
              "grok": "Grok", "deepseek": "DeepSeek", "deep seek": "DeepSeek", "mistral": "Mistral", "le chat": "Mistral", "meta ai": "Meta AI", "poe": "Poe"}  # fmt: skip
_AI = "|".join(sorted(map(re.escape, ASSISTANTS), key=len, reverse=True))
_WHO = rf"(?:the )?(?P<app>{_AI})(?:'s)?(?: (?:app|website|site|window|tab|chat|ai))?"
_POLITE = re.compile(r"^(?:(?:please|now|ok|okay|hey|sky|can you|could you|will you|would you|i want you to|then|and)[, ]+)+|[, ]+please[.!?]*$", re.IGNORECASE)
_ASK = r"(?:ask|tell|prompt|query|request)"
_IT = r"(?: (?:it|him|her|them))?"
_GO = r"(?:open|launch|start|go (?:back )?to|switch to|use|bring up|in|on|with|into|inside|using)"
_OPEN_AND_ASK = re.compile(rf"{_GO} {_WHO},? (?:and |to |then |and then )*(?P<verb>{_ASK}|type|write|enter|say|search(?: for)?|look up|find(?: out)?){_IT},? (?P<text>.+)$", re.IGNORECASE)
_ASK_WHO = re.compile(rf"{_ASK} {_WHO}(?:,|:)? (?P<text>.+)$", re.IGNORECASE)
_ASK_IT = re.compile(r"(?:ask|tell) (?:it|the ai|the assistant|the chat ?bot) (?P<text>(?:to|that|for|about|if|whether|what|how|why|who|when|where|which) .+)$", re.IGNORECASE)
_SEARCH_IN = re.compile(rf"(?:search|look)(?: for| up)? (?P<text>.+?) (?:in|on|with|using) {_WHO}$", re.IGNORECASE)
_WRITE_IN = re.compile(r"(?P<verb>type|write|enter|put|say) (?P<text>.+) (?:in|into|on|inside) (?:the |my )?(?P<app>[\w .&+-]{2,30}?)(?:'s)?(?: (?:message |text |prompt |chat |input )?(?:box|field|app|window|chat|bar|input))*$", re.IGNORECASE)
_THEN = re.compile(r",? (?:and then|and|then) (?P<then>(?:copy|paste|put|write|save|read|tell me|show me|give me|say)\b(?=.*\b(?:it|that|this|answer|reply|response|result|what (?:it|he|she) (?:says?|answers?|said))\b).*)$", re.IGNORECASE)
_READ = re.compile(
    rf"(?:(?:read|say|speak|tell|give|show)(?: me)?(?: out(?: loud)?| aloud)? (?:the |its |his |that )?(?:(?:last|latest|newest|new|whole|full) )*(?:answer|reply|response|message)(?: (?:out(?: loud)?|aloud|to me))?(?: (?:of|from|by|in) {_WHO})?"
    rf"|what (?:did|does|has|is) {_WHO.replace('app>', 'who>')} (?:say|said|answer|answered|reply|replied|write|written|saying|think)(?: about (?:it|that|this))?"
    r"|what (?:did|does) it (?:say|answer|reply)|what (?:is|was) (?:the|its) (?:answer|reply|response))$", re.IGNORECASE)  # fmt: skip
_IN_FIRST = re.compile(r"(?:in|on|inside|using) (?:the |my )?(?P<app>[\w .&+-]{2,30}?)(?: app| window)?,? (?P<rest>(?:please )?{verb}\b.*)$".replace("{verb}", r"(?:open|click|start|create|make|go|search|show|hide|close|turn|change|new|scroll|select|press|play|stop|pause|copy|read|rename|share|switch|choose|find|attach|upload|add|mute|unmute|join|leave|run|save|zoom|type|write|expand|collapse)"), re.IGNORECASE)
_IN_LAST = re.compile(r"(?P<rest>(?:please )?(?:open|click(?: on)?|start|create|make|begin|new|go to|show|hide|close|turn (?:on|off)|change|scroll|select|press|stop|rename|share|choose|attach|upload|add|mute|unmute|join|leave|run|zoom|expand|collapse|toggle|regenerate)\b.*?) (?:in|on|inside) (?:the |my )?(?P<app>[\w .&+-]{2,30}?)(?: app| window)?$", re.IGNORECASE)

# What people say, and what programs call the button for it. The last one on the page counts where each answer has its own.
_THE = r"(?:the |my |this |that |a |an |another |some )?"
_SIDE = rf"{_THE}(?:left |right )?(?:side ?bar|side menu|side panel|chat history|navigation(?: (?:bar|menu|panel))?|menu on the (?:left|side))"
_BAR = r"(?: the)?(?: primary| main| left)? (?:side ?bar|side ?panel|navigation|nav|menu)\b.{0,24}"
_MIC = r"(?:my |the )(?:mic|mike|microphone|audio)"
_CAMERA = r"(?:my |the )(?:camera|video|webcam)"
BUTTONS: tuple[tuple[str, re.Pattern[str], re.Pattern[str], bool], ...] = tuple(
    (what, re.compile(rf"(?:{said})(?: (?:here|now|for me|please))*$", re.IGNORECASE), re.compile(called, re.IGNORECASE), last)
    for what, said, called, last in (
        ("a new chat", rf"(?:(?:start|open|begin|create|make|give me|go to|click(?: on)?) )?{_THE}(?:new|fresh) (?:chat|conversation|thread|session|discussion)|start (?:over|afresh|a new one)",
         r"(?:\+ ?)?(?:start (?:a )?|create (?:a )?|open (?:a )?)?new (?:chat|conversation|thread|session|topic|task|discussion|message)\b(?! in).{0,24}$", False),
        ("stop", rf"(?:stop|cancel|end|interrupt)(?: (?:it|{_THE}(?:ai|assistant|chat ?bot)))?(?: from)? (?:generating|answering|writing|typing|responding|streaming|talking|{_THE}(?:answer|response|reply|generation|output))",
         r"stop(?: (?:generating|streaming|response|responding|answering|generation|answer|output|reply))?(?: \(.*\))?$|cancel (?:response|generation)$", True),
        ("another answer", rf"regenerate(?: (?:it|{_THE}(?:last )?(?:answer|response|reply)))?|(?:retry|try again|redo)(?: {_THE}(?:last )?(?:answer|response|reply))?|(?:give me|get|show me|make|write) (?:me )?(?:another|a different|a new|a better) (?:answer|response|reply|version)|answer (?:it |that )?again",
         r"(?:regenerate|retry|try again|redo|rewrite)(?: (?:the )?(?:response|answer|reply|message))?(?:…|\.{3})?$", True),
        ("attaching a file", rf"(?:attach|upload|add|insert) {_THE}(?:file|files|photo|photos|image|images|picture|pictures|document|documents|pdf|attachment|attachments)",
         r"(?:attach|upload)\b.{0,30}$|add (?:photos?|files?|images?|content|attachments?|context)\b.{0,30}$|(?:open )?(?:upload|attachment|file) menu.{0,20}$", True),
        ("opening the sidebar", rf"(?:open|show|expand|toggle|bring back) {_SIDE}", rf"(?:(?:open|show|expand|toggle){_BAR}|(?:main|navigation|side) ?(?:menu|bar))$", False),
        ("closing the sidebar", rf"(?:close|hide|collapse|toggle) {_SIDE}", rf"(?:(?:close|hide|collapse|toggle){_BAR}|(?:main|navigation|side) ?(?:menu|bar))$", False),
        ("muting you", rf"mute (?:myself|me|{_MIC})|(?:turn|switch) off {_MIC}", r"(?:mute|turn off)(?: (?:my |your )?(?:audio|mic|microphone))?\b(?! (?:tab|all|chat|channel|server|notifications)).{0,40}$", False),
        ("unmuting you", rf"un ?mute (?:myself|me|{_MIC})|(?:turn|switch) on {_MIC}", r"(?:unmute|turn on (?:my |your )?(?:audio|mic|microphone))\b(?! (?:tab|all|chat|channel|server|notifications)).{0,40}$", False),
        ("turning the camera on", rf"(?:turn|switch) on {_CAMERA}|start {_CAMERA}", r"(?:turn on|start|enable)(?: my| your)? (?:camera|video)\b.{0,40}$", False),
        ("turning the camera off", rf"(?:turn|switch) off {_CAMERA}|stop {_CAMERA}", r"(?:turn off|stop|disable)(?: my| your)? (?:camera|video)\b.{0,40}$", False),
        ("joining", rf"join(?: {_THE}(?:meeting|call|class|session))?(?: now)?", r"(?:join|join now|join (?:the |this )?(?:meeting|call|session)(?: now)?|ask to join|join with .{3,30})$", False),
        ("raising your hand", r"raise (?:my|the) hand", r"raise (?:your |my )?hand\b.{0,30}$", False),
        ("the choice of models", rf"(?:change|switch|choose|select|pick|open|show(?: me)?) (?:to )?{_THE}(?:other |different )?(?:ai )?models?(?: (?:list|menu|picker|selector))?",
         r"(?:(?:open |select |choose |switch |change )?(?:a |the )?models?(?: (?:selector|picker|switcher|menu))\b.{0,40}|(?:select|choose|switch|change) (?:a |the )?model\b.{0,40}|model: .{1,40})$", False),
        ("the voice mode", rf"(?:start|open|use|turn on|switch to) {_THE}(?:voice(?: mode| chat)?|dictation|microphone)(?: button)?",
         r"(?:start |use |open )?(?:voice(?: mode| chat| input)?|dictate(?: button)?|dictation|microphone)(?: button)?$", True),
        ("sharing", rf"share {_THE}(?:chat|conversation|answer|link|page|document|file)", r"share(?: (?:chat|conversation|link|document|file))?(?:…|\.{3})?$", False),
    )
)  # fmt: skip
# What is the opposite here already: "close the sidebar" where only "Open sidebar" is offered.
_ALREADY = {"opening the sidebar": ("closing the sidebar", "The sidebar is already open"), "closing the sidebar": ("opening the sidebar", "The sidebar is already closed"), "muting you": ("unmuting you", "You are already muted"),
            "unmuting you": ("muting you", "You are not muted"), "turning the camera on": ("turning the camera off", "The camera is already on"), "turning the camera off": ("turning the camera on", "The camera is already off")}
_NTH = {"last": 0, "latest": 0, "newest": 0, "most recent": 0, "recent": 0, "first": 0, "top": 0, "previous": 1, "second": 1, "third": 2, "fourth": 3, "fifth": 4}
_CHAT = r"(?:chat|conversation|thread|discussion)"
_CHAT_NTH = re.compile(rf"(?:open|go (?:back )?to|show|click(?: on)?|continue) (?:the |my )?(?P<n>{'|'.join(_NTH)}) {_CHAT}$", re.IGNORECASE)
_CHAT_ABOUT = re.compile(rf"(?:open|go (?:back )?to|show|find|continue|switch to) (?:the |my |that )?(?:old |earlier )?{_CHAT} (?:about|on|called|named|titled|with the (?:title|name)|where (?:i|we) (?:asked|talked) about) (?P<q>.+)$", re.IGNORECASE)
_CHAT_SEARCH = re.compile(rf"(?:search|look)(?: in| through| for)? (?:(?:all )?(?:my |the )?(?:old )?{_CHAT}s?(?: history)? for (?P<q>.+)|(?P<q2>.+?) in (?:my |the )(?:old )?{_CHAT}s?(?: history)?)$", re.IGNORECASE)
_HISTORY = re.compile(r"(?:recents?|chats|conversations|history|chat history|your chats|today|yesterday|previous \d+ days|starred|pinned|last \d+ days)$", re.IGNORECASE)
_NOT_A_CHAT = re.compile(r"(?:all chats|view all|show (?:more|all)|see (?:more|all)|search\b.*|new chat.*|more|recents?|chats|projects|options.*|more options.*)$", re.IGNORECASE)
_NEW_THING = re.compile(r"(?:(?:create|open|make|start|add) )?(?:a |another )?new (?:file|document|note|page|window)$", re.IGNORECASE)
_OPEN_HERE = re.compile(r"(?:open|show|go to|click(?: on)?|select|choose|press) (?:me )?(?:the |my )?(?P<x>[^,]{2,60}?)(?: (?:page|menu|tab|button|panel|section))?$", re.IGNORECASE)
_REPLY = re.compile(r"(?:reply|answer|respond)(?: (?P<to>to (?:(?:the|this|that)(?: last| latest)? (?:message|chat|one)|this|it|that|him|her|them)))?(?: (?P<how>with|saying|that|by saying))?:? (?P<text>.+?)(?P<end> (?:to|on|in) (?:this|that|the)(?: last| latest)? (?:message|chat|one))?$", re.IGNORECASE)
_NO_REPLY = re.compile(r"(?:to|for|a|an|the|some|something|politely|nicely|professionally|properly|kindly|formally|accordingly|quickly|this|that|it|him|her|them|all|everyone)\b|.*\b(?:email|mail)\b", re.IGNORECASE)
_HERE_LAST = re.compile(r"(?P<rest>(?:open|click(?: on)?|show|turn (?:on|off)|go to|select|choose|hide|expand|collapse)\b.+?) (?:in|on|of) (?:this|the|that)(?: \w+)? (?:app|application|program|window)$", re.IGNORECASE)
_BUSY = re.compile(r"stop(?: (?:generating|streaming|response|responding|answering|generation|answer|output|reply))?(?: \(.*\))?$|cancel (?:response|generation)$", re.IGNORECASE)
_LOG_IN = re.compile(r"\b(?:log ?in|sign ?in|sign ?up|continue with (?:google|email|microsoft|apple))\b", re.IGNORECASE)
_OPENS = 40.0  # seconds a program or page may take until its box is there
_STILL = 1.6  # so long nothing changes on the page when an answer is finished
_ANSWERS = 180.0  # seconds an answer may take


@dataclass(frozen=True, slots=True)
class Wish:
    do: str  # ask: write and send; type: only write; read: the last answer; press: one of BUTTONS; go: the rest of the sentence, in that program; chat, nth, search: an old chat
    app: str = ""  # "" for the program in front
    text: str = ""
    then: str = ""


def _bare(task: str) -> str:
    text = " ".join(task.replace("’", "'").split()).strip(" .!")
    while (shorter := _POLITE.sub("", text)) != text:
        text = shorter
    return text


def question(text: str) -> str:
    """The words for the other one: "to write a poem" is "write a poem", "for a list" is "give me a list"."""
    text = text.strip(" ,:")
    quoted = re.fullmatch(r"[\"“'‘](.+)[\"”'’]", text)
    if quoted:
        return quoted[1]
    for begin, put in ((r"to(?= )", ""), (r"that(?= )", ""), (r"for(?= )", "give me"), (r"about(?= )", "tell me about"), (r"(?:if|whether) i(?= )", "do i")):
        if m := re.match(begin, text, re.IGNORECASE):
            return f"{put}{text[m.end():]}".strip()
    return text


def wish(task: str) -> Wish | None:
    """What a sentence wants from another program, from its words alone. ``app`` may be a name that is no program: see Inside.inside_wish."""
    text = _bare(task)
    if m := _READ.match(text):
        return Wish("read", ASSISTANTS.get((m["app"] or m["who"] or "").lower(), ""))
    if m := _HERE_LAST.match(text):
        return Wish("go", "", m["rest"])
    if (m := _REPLY.match(text)) and (m["how"] or m["end"] or m["to"]) and not _NO_REPLY.match(m["text"]):
        return Wish("reply", "", m["text"].strip("\"“”"))
    if m := _CHAT_NTH.match(text):
        return Wish("nth", "", m["n"].lower())
    if m := _CHAT_ABOUT.match(text):
        return Wish("chat", "", m["q"])
    if m := _CHAT_SEARCH.match(text):
        return Wish("search", "", m["q"] or m["q2"])
    then = ""
    if (m := _THEN.search(text)) and _ASK_LIKE.match(text[: m.start()]):
        text, then = text[: m.start()], m["then"]
    if (m := _OPEN_AND_ASK.match(text)) and m["text"].strip():
        kind = "type" if m["verb"].lower() in ("type", "write", "enter", "say") else "ask"
        if _MAKE.match(f"{m['verb']} {m['text']}"):
            return Wish("ask", ASSISTANTS[m["app"].lower()], f"write {m['text']}", then)  # "open Claude and write a poem": it is Claude who shall write
        said = m["text"] if kind == "type" or m["verb"].lower().startswith(("search", "look", "find")) else question(m["text"])
        if kind == "type" and (sends := _AND_SEND.search(said)):
            kind, said = "ask", said[: sends.start()]
        return Wish(kind, ASSISTANTS[m["app"].lower()], said, then)
    if m := _ASK_WHO.match(text) or _SEARCH_IN.match(text):
        return Wish("ask", ASSISTANTS[m["app"].lower()], question(m["text"]), then)
    if m := _ASK_IT.match(text):
        return Wish("ask", "", question(m["text"]), then)
    for what, said, _, _ in BUTTONS:
        if said.match(text):
            return Wish("press", "", what)
    if m := _WRITE_IN.match(text):
        said, sends = m["text"], _AND_SEND.search(m["text"])
        return Wish("ask" if sends else "type", m["app"].strip(), said[: sends.start()] if sends else said)
    if m := _IN_FIRST.match(text) or _IN_LAST.match(text):
        return Wish("go", m["app"].strip(), m["rest"].strip())
    return None


_MAKE = re.compile(r"write (?:me |a |an |the |some |code\b|about )", re.IGNORECASE)
_AND_SEND = re.compile(r",? (?:and|then|and then) (?:send|submit|press enter|hit enter|enter|send (?:it|that)|submit it)$", re.IGNORECASE)
_ASK_LIKE = re.compile(rf"{_ASK}\b|{_GO} {_WHO.replace('app>', 'x>')}\b", re.IGNORECASE)


def box_of(observation: screen.Observation) -> screen.Element | None:
    """The box a chat is written in. A new chat has it in the middle of the page, an old one at the bottom."""
    if found := skills.composer(observation):
        return found
    page = skills._page(observation)
    boxes = [e for e in observation.elements if e.editable and not e.password and e.kind in ("edit", "combobox", "custom", "group") and skills._in(e.rect, page) and not safety.is_search_field(e)]
    return boxes[0] if len(boxes) == 1 else None


def _titled(name: str, title: str) -> bool:
    """Does the title name this program or site as such: "Claude", "Rain - Claude", "Google Gemini"? "Claude Monet - Wikipedia" does not."""
    wanted = names.plain(name)
    parts = [names.plain(p) for p in re.split(r"\s+[-–—|·/]\s+|: ", re.sub(r"^\(\d+\)\s*", "", title))]
    return any(p == wanted or p.endswith(f" {wanted}") and len(p.split()) == 2 for p in parts)


def is_program(name: str, observation: screen.Observation) -> bool:
    """Is this program or site shown now? Some chats name only themselves in the title: then the box or the note below it tells."""
    window, wanted = observation.window, names.plain(apps.ALIASES.get(name.lower(), name))
    if _titled(wanted, window.title) or names.plain(window.process.removesuffix(".exe")) in (wanted, names.plain(name)):
        return True
    if name not in ASSISTANTS.values():
        return False
    box = box_of(observation)
    return box is not None and (f" {wanted} " in f" {names.plain(box.name)} " or bool(re.search(rf"\b{re.escape(name)} (?:is AI and )?can make mistakes", observation.page_text or "", re.IGNORECASE)))


def history(observation: screen.Observation) -> list[screen.Element]:
    """The old chats in the list at the side, as shown: the names below "Recents", "Today" and the like, in the same column."""
    heads = [r for r, t in observation.texts if _HISTORY.match(t.strip())] + [e.rect for e in observation.elements if e.name and _HISTORY.match(e.name.strip()) and not e.editable]
    page = skills._page(observation)
    heads = [r for r in heads if r.left < page.left + (page.right - page.left) * 0.45]
    if not heads:  # some programs do not tell their headings: then the longest of several groups of links that stand close together
        links = sorted({e.rect.top: e for e in at_the_side(observation, True) if e.kind != "button"}.values(), key=lambda e: e.rect.top)
        steps = [b.rect.top - a.rect.top for a, b in zip(links, links[1:], strict=False)]
        groups: list[list[screen.Element]] = [links[:1]]
        for step, e in zip(steps, links[1:], strict=True):
            groups.append([e]) if step > 1.6 * sorted(steps)[len(steps) // 2] else groups[-1].append(e)
        longest = max(groups, key=len)
        return longest if len(groups) > 1 and len(longest) > 1 and longest is not groups[0] else []
    top = min(r.top for r in heads)
    column = min((r for r in heads if r.top == top), key=lambda r: r.left)
    found = [e for e in observation.elements if e.kind in ("link", "listitem", "treeitem", "button", "dataitem") and e.name and e.rect.top > column.top
             and abs(e.rect.left - column.left) < 40 and not _NOT_A_CHAT.match(" ".join(e.name.split()))]  # fmt: skip
    links = [e for e in found if e.kind != "button"] or found
    return sorted({e.rect.top: e for e in reversed(links)}.values(), key=lambda e: e.rect.top)


def at_the_side(observation: screen.Observation, everything: bool = False) -> list[screen.Element]:
    """All that can be opened at the left side, for a list of chats that has no heading."""
    page = skills._page(observation)
    return [e for e in observation.elements if e.kind in ("link", "listitem", "treeitem", "dataitem", "button") and e.name and not e.editable
            and e.rect.right < page.left + (page.right - page.left) * 0.45 and (everything or not _NOT_A_CHAT.match(" ".join(e.name.split())))]  # fmt: skip


def about(words: str, chats: list[screen.Element]) -> list[screen.Element]:
    """The chats whose title has these words."""
    wanted = [w for w in names.plain(words).split() if w not in ("the", "a", "an", "my", "of", "and", "to", "in", "one")]
    if not wanted:
        return []
    exact = [e for e in chats if names.plain(e.name) == names.plain(words)]
    return exact or [e for e in chats if all(any(t.startswith(w) or len(t) > 3 and w.startswith(t) for t in names.plain(e.name).split()) for w in wanted)]


def pressable(what: str, observation: screen.Observation) -> screen.Element | None:
    """The button that programs have for this, if there is one here."""
    called, last = next((c, at_the_end) for w, _, c, at_the_end in BUTTONS if w == what)
    kinds = ("button", "splitbutton", "link", "menuitem", "listitem", "checkbox", "custom", "combobox")
    found = [e for e in observation.elements if e.kind in kinds and e.name and called.match(" ".join(e.name.split()))]
    if not found:
        return None
    return max(found, key=lambda e: e.rect.top) if last else min(found, key=lambda e: (len(e.name), e.rect.top))


class Inside(_Base):
    """Part of the agent."""

    def inside_wish(self, task: str) -> Wish | None:
        """The same as wish(), but only if the program is one, and nothing here knows the sentence better."""
        found = wish(task)
        if found is None:
            return None
        if found.do == "press":
            return found if self._chat_in_front(found) or found.text != "another answer" and self._chat_in_front() else None
        if found.do == "go" and not found.app:
            return found
        if found.do == "reply":
            return found if self._person_in_front() else None
        if not found.app:
            return found if self._chat_in_front() else None
        if found.app in ASSISTANTS.values() or found.app.lower() in ASSISTANTS:
            asks = found.do == "type" and _MAKE.match(_bare(task))  # "write a poem in Claude": Claude shall write it
            return Wish("ask" if asks else found.do, ASSISTANTS.get(found.app.lower(), found.app), f"write {found.text}" if asks else found.text, found.then)
        commands = instant.parse(task)
        if found.do in ("type", "ask"):
            weak = commands is None or len(commands) == 1 and commands[0].action == "type"  # it would have typed the name of the program too
            return found if weak and self._runs(found.app) else None
        if commands is not None and len(commands) == 1 and commands[0].action in ("turn", "click_name", "open_app") and names.plain(str(commands[0].args.get("name", ""))).endswith(f" {names.plain(found.app)}"):
            commands = None  # "turn on my camera in Zoom" is no switch called "camera in Zoom"
        if commands is not None or not self._runs(found.app):
            return None
        return found

    def _runs(self, name: str) -> bool:
        """Is this the name of a program that is open? Exactly: "in detail" is none."""
        wanted = names.plain(apps.ALIASES.get(name.lower(), name))
        if len(wanted) < 3 or wanted in ("notepad", "word", "excel", "powerpoint"):  # writing there has its own way
            return False
        for window in self._windows():
            if any(names.plain(n) == wanted for n in (*apps.window_names(window), window.process.removesuffix(".exe"))):
                return True
        return False

    def _chat_in_front(self, found: Wish | None = None) -> bool:
        """Is the window in front a chat with an AI, or does it have the button that is meant?"""
        try:
            now = screen.observe(self.host.target_window(), settle_browser=False)
        except (OSError, RuntimeError, LookupError):
            return False
        if found is not None and found.do == "press":
            return pressable(found.text, now) is not None
        title = names.plain(now.window.title)
        return any(f" {names.plain(a)} " in f" {title} " for a in ASSISTANTS) or bool(box_of(now) and re.search(r"can make mistakes|double-check", now.page_text or "", re.IGNORECASE))

    def _person_in_front(self) -> bool:
        """An open chat with somebody, not a mail: Enter sends there."""
        try:
            now = screen.observe(self.host.target_window(), settle_browser=False)
        except (OSError, RuntimeError, LookupError):
            return False
        return skills.composer(now) is not None and not skills.address_lines(now)

    # ------------------------------------------------------------------ doing it

    def work_inside(self, w: Wish, control: Control, steps: list[str]) -> Any:
        from .agent import RunResult

        if w.app:
            steps.append(self._to_program(w.app, control))
        if w.do == "reply":
            raise Instead(f"type {w.text} and send it")  # with all its checks and the question before it goes
        if w.do == "go":
            if _NEW_THING.match(w.text):
                inputs.press("ctrl+n", control)  # the same key in nearly every Windows program
                return RunResult(f"I pressed Ctrl+N for a new one{f' in {w.app}' if w.app else ''}.", True, [*steps, "pressed ctrl+n"])
            if wish(w.text) is None and (m := _OPEN_HERE.match(w.text)):
                raise Instead(f"click on {m['x']}")  # "open settings" alone would be those of Windows
            raise Instead(w.text)
        if w.do in ("chat", "nth", "search"):
            steps.append(self._old_chat(w, control))
            return RunResult(f"I {steps[-1]}.", True, steps)
        if w.do == "press":
            steps.append(self._press_button(w.text, control))
            return RunResult(f"I {steps[-1]}.", True, steps)
        if w.do == "read":
            self._wait_for_answer("", control, 0.4)  # it may still be coming
            text = self._answer_here(control)
            self._save_result(text)
            return RunResult(text, True, steps)
        place = w.app or "this chat"
        before = self._observe().page_text
        steps.append(self._write_there(w.text, place, control, send=w.do == "ask"))
        if not w.then:
            return RunResult(f"{steps[-1][0].upper()}{steps[-1][1:]}.", True, steps)
        self.host.status(f"Waiting for the answer of {place}…")
        self._wait_for_answer(before, control)
        text = self._answer_here(control)
        self._save_result(text)
        if re.match(r"(?:read|tell|show|give|say)", w.then, re.IGNORECASE):
            return RunResult(text, True, steps)
        words = w.then if re.match("copy", w.then, re.IGNORECASE) else f"copy the answer and {w.then}"
        words = re.sub(r"^copy (?:it|that|this|the \w+)\b", "copy the answer", words, flags=re.IGNORECASE)
        edits = self._text_work(words)
        if not edits:
            return RunResult(text, True, steps)
        done = self._edit_text(edits, control, steps)
        return RunResult(f"{steps[0][0].upper()}{steps[0][1:]}. {done.summary}" if done.success else done.summary, done.success, steps)

    def _to_program(self, name: str, control: Control) -> str:
        """Bring it to the front: the window, else the tab, else open it."""
        front = self._observe()
        if is_program(name, front):
            self._expected = front.window.hwnd
            return f"{name} was in front"
        told = self._window_of(name) or self._tab_of(name, control) or self._do_open_app({"name": name}, None, control)
        now, there = self._until(lambda o: is_program(name, o), control, _OPENS, f"Waiting for {name}…")
        if not there:
            raise LookupError(f"{name} did not come up")
        self._expected = now.window.hwnd
        return str(told).rstrip(".")

    def _window_of(self, name: str) -> str:
        """Its own window, if there is one: the program is better than the same thing in a browser."""
        wanted = names.plain(apps.ALIASES.get(name.lower(), name))
        for w in self._windows():
            if names.plain(w.process.removesuffix(".exe")) in (wanted, names.plain(name)) or _titled(wanted, w.title):
                winapi.focus_window(w.hwnd)
                self._opened = w.hwnd
                return f"switched to “{w.title[:50]}”"
        return ""

    def _tab_of(self, name: str, control: Control) -> str:
        """A page of this site that is open, whatever its own title is: "Rain - Claude"."""
        if name not in ASSISTANTS.values():
            return ""
        for window in self._browser_windows(True):
            if winapi.user32.IsIconic(window.hwnd):
                continue
            for e in screen.observe(window.hwnd).elements:
                if e.kind == "tab" and _titled(name, e.name):
                    try:
                        self._to_tab(window.hwnd, e, control)
                    except RuntimeError:
                        return ""
                    return f"switched to the tab “{e.name[:50]}”"
        return ""

    def _press_button(self, what: str, control: Control) -> str:
        now, button = self._until(lambda o: pressable(what, o), control, 3)
        if button is None:
            opposite, told = _ALREADY.get(what, ("", ""))
            if opposite and pressable(opposite, now):
                raise Declined(f"{told}.", final=True)
            raise LookupError(f"I see no button for {what} here")
        self._click_element(button, skills._context(now), control)
        return f"clicked “{' '.join(button.name.split())[:60]}”"

    def _old_chat(self, w: Wish, control: Control) -> str:
        now = self._observe()
        chats = history(now)
        if not chats and (button := pressable("opening the sidebar", now)):
            self._click_element(button, skills._context(now), control)
            now, chats = self._until(history, control, 3)
        if w.do == "nth" and chats:
            if len(chats) <= _NTH[w.text]:
                raise LookupError(f"I see only {len(chats)} chats here")
            chosen = chats[_NTH[w.text]]
        elif w.do == "chat" and (fitting := about(w.text, chats or at_the_side(now))):
            if len(fitting) > 1:
                shown = ", or ".join(f"“{e.name[:50]}”" for e in fitting[:3])
                answer = self.host.ask(f"Which chat: {shown}?") or ""
                fitting = about(answer, fitting) if answer else []
                if len(fitting) != 1:
                    raise Declined("All right, I did not open a chat.", final=True)
            chosen = fitting[0]
        elif w.do == "nth":
            raise LookupError("I see no list of chats here")
        else:
            return self._search_chats(w.text, control)
        self._click_element(chosen, skills._context(now), control)
        return f"opened the chat “{' '.join(chosen.name.split())[:60]}”"

    def _search_chats(self, words: str, control: Control) -> str:
        now = self._observe()

        def field(o: screen.Observation) -> screen.Element | None:
            return next((e for e in o.elements if e.editable and not e.password and safety.is_search_field(e) and skills._in(e.rect, skills._page(o))), None)

        if field(now) is None:
            button = next((e for e in now.elements if e.kind in ("button", "link", "listitem", "menuitem") and re.match(r"search(?: (?:chats?|conversations|history|your chats|messages))?\b.{0,16}$", e.name, re.IGNORECASE)), None)
            if button is None:
                raise LookupError("I see no search for chats here")
            self._click_element(button, skills._context(now), control)
            now, box = self._until(field, control, 5)
            if box is None:
                raise LookupError("The search for chats did not open")
        self._put(field, words, control, "the search box", True)
        return f"searched the chats for “{words}”"

    def _write_there(self, text: str, place: str, control: Control, send: bool) -> str:
        """Write into the box of a chat. It is sent only on the word of the user, and "sent" is said only if it stands in the chat."""
        now, box = self._until(lambda o: box_of(o) or (_LOG_IN.search(o.page_text or "") and "log in"), control, _OPENS, f"Waiting for {place}…")
        if box == "log in":
            now, box = self._until(box_of, control, 4)  # many pages show "Log in" beside a box that works
            if not box:
                self._question(f"{place} needs you to sign in first. Please do that yourself, then say “done”.")
                now, box = self._until(box_of, control, _OPENS)
        if not box:
            raise LookupError(f"{place} shows no box to write in")
        draft = words_in(box, now) or ""
        if draft.strip() and not same_words(draft, text) and not same_words(draft, self._typed.text or "\0"):
            if not send:
                raise Declined(f"There is already something written in {place}: “{draft.strip()[:60]}”. I did not write over it.", final=True)
            raise Declined(f"There is already an unsent text in {place}: “{draft.strip()[:60]}”. I did not write over it.", final=True)
        already = _count(text, now, box) - bool(draft.strip() and same_words(draft, text))  # what is in the box may be on the page as well
        if not same_words(draft, text):
            self.host.status(f"Writing in {place}…")
            now = self._put(box_of, text, control, f"the box of {place}", bool(draft.strip()))
        if not send:
            return f"wrote it in {place}. It is not sent"
        try:
            self._goes_to = place
            now = self._approved(Risk(Level.COUNTDOWN, f"sends this to {place}"), now.window.hwnd) or now
        except Declined as no:
            raise Declined(f"Not sent. The words are still in the box of {place}.", final=True) from no
        finally:
            self._goes_to = ""
        box = box_of(now)
        there = words_in(box, now)
        if box is None or there is not None and not same_words(there, text):
            raise RuntimeError(f"The box in {place} changed while I waited, so I did not send anything")
        if not box.focused:
            self.host.point(*box.center)
            inputs.click(*box.center, control)
            control.sleep(0.1)
        inputs.press("enter", control)

        def gone(o: screen.Observation) -> bool:
            left = words_in(box_of(o), o)
            return not (left is not None and same_words(left, text)) and _count(text, o, box_of(o)) > already

        if not self._until(gone, control, 8)[1]:
            raise Unverified(f"I pressed Enter in {place}, but I do not see the words in the chat yet. Please look; I do not send them twice")
        self._asked = text
        return f"asked {place}: “{text[:80]}”"

    def _wait_for_answer(self, before: str, control: Control, still: float = 0.0) -> None:
        """An answer is finished when nothing offers to stop it any more and the page stands still."""
        last, since = "", time.monotonic()

        def finished(o: screen.Observation) -> bool:
            nonlocal last, since
            text = o.page_text or ""
            busy = any(e.kind == "button" and e.name and _BUSY.match(e.name.strip()) for e in o.elements)
            if text != last or busy or text == before:
                last, since = text, time.monotonic()
            return time.monotonic() - since > (still or _STILL)

        control.sleep(still or 0.8)
        if not self._until(finished, control, _ANSWERS)[1]:
            raise LookupError("the answer is not finished after three minutes. Say “read the answer” when it is there")

    def _answer_here(self, control: Control) -> str:
        """The last answer, read from the page; the clipboard is left alone if that works."""
        now = self._observe()
        controls = {e.name for e in now.elements if e.kind != "document"}
        pages = [now.page_text or "", "\n".join(t for _, t in now.texts)]
        with contextlib.suppress(LookupError):
            pages.insert(0, self._page_text().text)
        for page in pages:
            if text := last_answer(page, controls) or answer_below(page, getattr(self, "_asked", ""), controls):
                return str(text)
        return str(self._last_answer(control, False))


def _count(words: str, observation: screen.Observation, box: screen.Element | None) -> int:
    """How often the words stand on the page, without the box they are written in."""
    wanted = names.plain(words)[:120]
    there = names.plain("\n".join([observation.page_text or "", *(t for _, t in observation.texts), *(e.name for e in observation.elements if e is not box and e.name)]))
    return there.count(wanted) if wanted else 0
