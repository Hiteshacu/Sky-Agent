"""Whole jobs the agent knows by heart: find a chat and write to it, write an email.

No AI is needed to do them (it only words an email, if it can be reached), so they work the same
every time and cost nothing. Sending always goes through the user's approval.
"""

from __future__ import annotations

import re
import threading
import time
from typing import TYPE_CHECKING, Any

from . import inputs, instant, letters, modes, names, product, research, safety, screen
from .fields import Typed, chosen, same_words, words_in
from .groq import GroqError
from .inputs import Control
from .safety import Declined, Instead, Level, Risk, Unverified
from .winapi import Rect

_LOG_IN = re.compile(
    r"scan (?:to log in|the qr|this qr)|log in with phone number|link with phone number|steps to log in|use whatsapp on your (?:phone|computer)|"
    r"log in to (?:telegram|instagram|slack|discord|messenger)|sign in to|choose an account|enter your password|welcome back", re.IGNORECASE)
_NOTHING = re.compile(r"\W*(?:no|none|nobody|nothing|cancel(?: (?:it|that))?|stop|leave (?:it|that)|forget (?:it|that)|never ?mind)(?: please)?\W*", re.IGNORECASE)
_LOADING = re.compile(r"loading your chats|don.t close this window|organi[sz]ing messages", re.IGNORECASE)
_ROWS = ("listitem", "dataitem", "treeitem", "button", "link", "group", "custom")
_TO = re.compile(r"^to\b|^(?:add )?recipients?\b", re.IGNORECASE)
_LINES = (("To", _TO), ("Cc", re.compile(r"^(?:add )?cc\b", re.IGNORECASE)), ("Bcc", re.compile(r"^(?:add )?bcc\b", re.IGNORECASE)))
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_FILE = re.compile(r"(?P<n>[^\n\"“”<>|:]{1,80}\.(?:pdf|docx?|xlsx?|pptx?|csv|txt|zip|rar|7z|png|jpe?g|gif|webp|mp[34]|wav|mov|heic|exe|html?))\b", re.IGNORECASE)
_SUBJECT = re.compile(r"\bsubject\b", re.IGNORECASE)
_BODY = re.compile(r"message body|^body\b|^message\b", re.IGNORECASE)
_SEND = re.compile(r"send\b(?! (?:options|later|feedback|mode)|.*\boptions\b)", re.IGNORECASE)
COMPOSE = {
    "gmail": "https://mail.google.com/mail/?view=cm&fs=1&tf=1",
    "outlook": "https://outlook.live.com/mail/0/deeplink/compose",
}
# A row reads "Hitesh U 1:20 PM see you": the title ends where the time begins.
_WHEN = re.compile(
    r"\s+(?:\d{1,2}[:.]\d{2}(?:\s*[ap]\.?m\.?)?|yesterday|today|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})(?=\s|$).*$", re.IGNORECASE | re.DOTALL)
_POLITE_WORDS = frozenset(["sir", "madam", "team", "regards", "dear", "hello", "hi", "thank", "thanks", "wishes", "sincerely", "faithfully", "best", "kind", "yours", "please", "good", "morning", "afternoon", "evening"])
_POST = re.compile(r"(?:post|share|publish|tweet)(?: (?:it|now|post|reel|story|photo|video))?$", re.IGNORECASE)
_POSTED = re.compile(r"\b(?:(?:post|photo|video|reel|story|tweet|update) (?:has been |have been |was |is )?(?:now )?(?:shared|posted|published|sent|live)|(?:shared|posted|published) (?:successfully|just now)|successfully (?:shared|posted|published))\b", re.IGNORECASE)
_CAPTION = re.compile(r"\b(?:caption|what(?:.s| is) (?:on your mind|happening)|say something|write (?:something|a post)|start a post|want to talk about)\b", re.IGNORECASE)
_MAIL_SENT = re.compile(r"\b(?:message|mail|email)(?: has been| was)? sent\b", re.IGNORECASE)
SURE = 0.8  # a chat's name has to fit at least this well


def _page(observation: screen.Observation) -> Rect:
    """The web page or app area, without the browser's own bars."""
    pages = [e.rect for e in observation.elements if e.kind == "document"]
    return max(pages, key=lambda r: r.width * r.height, default=observation.window_rect)


def _in(rect: Rect, page: Rect) -> bool:
    return page.contains(*rect.center)


def row_title(name: str) -> str:
    """The name of the chat or email in a row like "Asha 1:28 PM Draft: hello"; "" if it is no such row."""
    title = re.sub(r"\s+(?:draft|\d+ unread messages?|unread|pinned|muted)\b\s*:?.*$", "", _WHEN.sub("", name), flags=re.IGNORECASE | re.DOTALL) if _WHEN.search(name) else name
    title = title.strip(" ,·|-")
    return title if title and title != name.strip() else ""


def chat_name(observation: screen.Observation) -> str:
    """Whose chat is open: from the box ("Type a message to Asha"), else from the line above the messages."""
    box = composer(observation)
    if box is None:
        return ""
    if m := re.search(r"\b(?:to|in|with)\s+(?:group\s+)?(.{2,60})$", box.name, re.IGNORECASE):
        return m[1].strip(" .…")
    page = _page(observation)
    top = page.top + max(90, page.height * 0.16)
    heads = [(r.top // 12, r.left, t) for r, t in observation.texts if r.center[0] > page.left + page.width * 0.25 and page.top <= r.center[1] < top and re.search(r"\w{2}", t) and len(t) < 60]
    return min(heads)[2] if heads else ""


def short_name(e: screen.Element, observation: screen.Observation | None = None) -> str:
    """What a thing is called, without what else its row shows: the start of a private message is repeated nowhere."""
    if title := row_title(e.name):
        return title[:60]
    if observation is not None and e.kind in _ROWS and len(e.name) > 30:
        inside = min(((r.top // 12, r.left, t) for r, t in observation.texts if e.rect.contains(*r.center)), default=None)
        if inside and names.plain(e.name).startswith(names.plain(inside[2])):
            return inside[2][:60]
    return (e.name or e.near).split("\n")[0][:60]


def chats(observation: screen.Observation) -> list[tuple[screen.Element, str]]:
    """The rows of the chat list on the left, each with its title."""
    page = _page(observation)
    found: list[tuple[screen.Element, str]] = []
    for e in observation.elements:
        r = e.rect
        if e.kind not in _ROWS or not _in(r, page) or r.center[0] > page.left + page.width * 0.5 or r.width < 120 or not 24 <= r.height <= 200:
            continue
        inside = sorted((t for t in observation.texts if r.contains(*t[0].center)), key=lambda t: (t[0].top // 12, t[0].left))
        title = inside[0][1] if inside else ""
        if e.name and not (title and names.plain(e.name).startswith(names.plain(title))):
            title = e.name  # the first text is a picture's caption or a counter
        title = _WHEN.sub("", title)
        if title and not any(abs(o.rect.center[1] - r.center[1]) < 8 for o, _ in found):  # a row and its cells are one
            found.append((e, title))
    return found


def choose(person: str, rows: list[tuple[screen.Element, str]]) -> tuple[screen.Element, str] | list[tuple[screen.Element, str]] | None:
    """The chat that is meant, those that are equally likely (also two of the same name), or None."""
    wanted = names.plain(names.initials(person))
    exact = [row for row in rows if names.plain(row[1]) == wanted]
    if exact:
        return exact[0] if len(exact) == 1 else exact[:9]
    scored = sorted(((names.person_likeness(person, title), i) for i, (_, title) in enumerate(rows)), reverse=True)
    good = [(points, rows[i]) for points, i in scored if points >= SURE]
    if not good:
        return None
    rivals = [row for points, row in good if good[0][0] - points < 0.07]
    return good[0][1] if len(rivals) == 1 else rivals[:9]


def panel(observation: screen.Observation, anchor: screen.Element | None = None) -> Rect | None:
    """The part of the window that belongs to one draft, if several stand side by side. None: there is only one."""
    subjects = [e for e in observation.elements if e.editable and _SUBJECT.search(e.name)]
    if len(subjects) < 2:
        return None
    x, y = anchor.center if anchor is not None else observation.focused.center if observation.focused else subjects[0].center
    s = min(subjects, key=lambda e: (max(e.rect.left - x, 0, x - e.rect.right), abs(e.center[1] - y))).rect
    r = observation.window_rect
    same_column = sorted(o.rect.top for o in subjects if o.rect.left < s.right and s.left < o.rect.right)
    below = next((t for t in same_column if t > s.top), r.bottom)
    return Rect(s.left - 60, r.top if s.top == same_column[0] else s.top - 90, s.right + 60, below - 90 if below != r.bottom else r.bottom)


def address_lines(observation: screen.Observation, anchor: screen.Element | None = None) -> list[tuple[str, screen.Element]]:
    """The To, Cc and Bcc lines of the draft."""
    area = panel(observation, anchor)
    lines = []
    for what, pattern in _LINES:
        found = [e for e in observation.elements if (e.editable or e.kind in ("combobox", "edit")) and pattern.search(e.name) and (area is None or area.contains(*e.center))]
        lines += [(what, max(found, key=lambda e: e.rect.width))] if found else []
    return lines


def people_in(line: screen.Element, observation: screen.Observation, known: dict[str, str]) -> tuple[list[str], list[str]]:
    """The addresses in such a line, and what stands there without an address that can be read."""
    page = _page(observation)
    r = line.rect
    subject = next((e.rect.left - 20 for e in observation.elements if e.editable and _SUBJECT.search(e.name) and e.rect.left <= r.right and r.left <= e.rect.right), r.left - page.width // 3)
    chips = [e for e in observation.elements if not e.editable and e.name and e.kind in ("button", "listitem", "dataitem", "group", "custom", "link") and abs(e.center[1] - r.center[1]) < 40
             and subject < e.center[0] < r.right + 20 and _in(e.rect, page) and not any(p.search(e.name) for _, p in _LINES)
             and not re.search(r"^(?:from|send|close|minimi[sz]e|expand|full screen|pop out|more|select|contacts?|remove|delete|subject|discard|show|hide)\b", e.name, re.IGNORECASE)]  # fmt: skip
    people: list[str] = []
    unread: list[str] = []
    for e in chips:
        name = " ".join(e.name.split())
        if _ADDRESS.search(name):
            people.append(name[:80])
        elif address := next((a for shown, a in known.items() if names.plain(shown) == names.plain(name)), ""):
            people.append(f"{name[:50]} <{address}>")
        elif e.kind in ("listitem", "dataitem", "group", "custom"):
            unread.append(name)
    typed = (words_in(line, observation) or "").strip(" ,;")
    if typed and (found := _ADDRESS.findall(typed)):
        people += found
    elif typed and not (e_name := names.plain(typed)) == names.plain(line.name) and e_name:
        unread.append(typed)
    # A chip and the button inside it are one person.
    people = [p for p in dict.fromkeys(people) if not any(p != o and p in o for o in people)]
    return people, [u for u in dict.fromkeys(unread) if not any(names.plain(u) in names.plain(p) for p in people)]


def sender(observation: screen.Observation) -> str:
    """The account an email goes out from, as far as the window says it."""
    for e in observation.elements:
        if re.match(r"from\b", e.name, re.IGNORECASE) and (m := _ADDRESS.search(f"{e.name} {e.value or ''}")):
            return m[0]
    m = _ADDRESS.search(observation.window.title)
    if m is None:  # the account button of the page: "Google Account: Asha (asha@example.com)"
        m = next((found for e in observation.elements if re.search(r"\baccount\b", e.name, re.IGNORECASE) and (found := _ADDRESS.search(e.name))), None)
    return m[0] if m else ""


def attachments(observation: screen.Observation, area: Rect | None = None) -> list[str]:
    """Files that would go out with it."""
    box = composer(observation) or next((e for e in observation.elements if e.editable and _BODY.search(e.name)), None)
    if box is None:
        return []
    left = box.rect.left - 80
    seen = [(e.rect, e.name) for e in observation.elements if not e.editable and e.kind not in ("document", "tab", "text")]
    found = [m["n"].strip() for r, name in seen if r.center[0] > left and (area is None or area.contains(*r.center)) and r.top > box.rect.top - 200
             and (re.search(r"\b(?:attach|remove|preview)", name, re.IGNORECASE)) and (m := _FILE.search(re.sub(r"^\W*(?:remove|preview|open)?\W*attach(?:ment|ed)?\W*|^(?:remove|preview)\W+", "", name, flags=re.IGNORECASE)))]  # fmt: skip
    return list(dict.fromkeys(found))[:9]


def composer(observation: screen.Observation) -> screen.Element | None:
    """The box a chat message is written in: right of the list, near the bottom."""
    page = _page(observation)
    boxes = [
        e for e in observation.elements
        if e.editable and e.kind != "document" and _in(e.rect, page) and not safety.is_search_field(e)
        and safety.is_composer(e) and e.rect.center[0] > page.left + page.width * 0.3
    ]  # fmt: skip
    return max(boxes, key=lambda e: e.rect.bottom, default=None)


def search_box(observation: screen.Observation) -> screen.Element | None:
    page = _page(observation)
    boxes = [e for e in observation.elements if (e.editable or e.kind == "edit") and _in(e.rect, page) and safety.is_search_field(e) and e.kind != "document"]
    return min(boxes, key=lambda e: (e.rect.left, e.rect.top), default=None)


def open_chat(observation: screen.Observation, title: str, person: str = "") -> bool:
    """Is this chat the open one? Its title stands above the messages or in the box."""
    page, box = _page(observation), composer(observation)
    if box is None:
        return False
    wanted = names.plain(title)
    if wanted and f" {wanted} " in f" {names.plain(box.name)} ":
        return True
    top = page.top + max(90, page.height * 0.16)
    heads = [t for r, t in observation.texts if r.center[0] > page.left + page.width * 0.25 and r.center[1] < top]
    heads += [e.name for e in observation.elements if e.name and e.rect.center[0] > page.left + page.width * 0.25 and page.top < e.rect.center[1] < top]
    for head in filter(None, map(names.plain, heads)):
        # A contact's row goes on after the name ("Asha Hey there! I am using WhatsApp").
        if head == wanted or (wanted.startswith(head + " ") and names.person_likeness(person, head) >= SURE):
            return True
    return False


if TYPE_CHECKING:
    from typing import Any as _Base  # the agent, whose methods are used here
else:
    _Base = object


def _waited(control: Control) -> float:
    seconds = getattr(control, "waited", 0.0)
    return seconds if isinstance(seconds, float) else 0.0


class Skills(_Base):
    """Mixed into the agent."""

    def _question(self, question: str, words: bool = False, of_these: bool = False) -> str:
        """``words``: the answer is a text to be written, and may be anything. Else a new instruction takes the place of the old one. ``of_these``: "open the second one" is about what was listed."""
        answer = self.host.ask(question)
        if not answer:
            raise Declined("You did not answer, so I stopped.", final=True)
        if not words and (other := instant.instead(answer, self._is_work, of_these)):
            raise Instead(other)
        if _NOTHING.fullmatch(answer):
            raise Declined("All right, I left it.", final=True)
        self._focus_expected()
        return answer.strip()

    def _focus_expected(self) -> None:
        if self._expected:
            self._ensure_target()

    def _until(self, test: Any, control: Control, seconds: float, status: str = "") -> tuple[screen.Observation, Any]:
        """Look again and again until ``test`` finds something on the screen."""
        deadline = time.monotonic() + seconds
        told = False
        waited = _waited(control)
        while True:
            control.checkpoint()
            if (more := _waited(control) - waited) > 0:  # the user had the mouse, or an errand came in between: that does not count
                deadline, waited = deadline + more, waited + more
            observation = self._observe()
            found = test(observation)
            if found or time.monotonic() >= deadline:
                return observation, found
            if status and not told and time.monotonic() > deadline - seconds + 2:
                told = True
                self.host.status(status)
            control.sleep(0.25)

    def _put(self, pick: Any, text: str, control: Control, what: str, again: bool = False) -> screen.Observation:
        """Write into a field and make sure that the words arrived. ``again``: a part of them may be there already."""
        for attempt in range(again, 4):
            observation, field = self._until(pick, control, 1.5 if attempt else 6)  # it was there a moment ago
            if field is None:
                raise LookupError(f"I cannot find {what}")
            try:
                self._typed = Typed(text, time.monotonic(), observation.window.hwnd, field)
                self._do_type_text({"text": text, "id": field.id, "replace": attempt > 0}, _context(observation), control)
            except inputs.Interrupted:
                continue  # the user had the mouse for a moment: write it again, from the start
            control.sleep(0.15)
            now = self._observe()
            field = pick(now)
            there = (now.focused_text if field is not None and field.focused and now.focused_text is not None else field.value if field else None) or ""
            if not there or names.plain(text)[:200] in names.plain(there):
                return now  # some boxes do not tell what they hold; the approval shows it anyway
        raise RuntimeError(f"The words did not arrive in {what}")

    # ------------------------------------------------------------------ messages

    def _do_message(self, args: dict[str, Any], _: Any, control: Control) -> str:
        """Open somebody's chat and, if there is something to say, write it and send it after approval."""
        person, text, app = (str(args.get(k) or "").strip() for k in ("person", "text", "app"))
        if self.mode != modes.DRIVE:
            raise LookupError("this needs the mouse and keyboard")
        if not person:
            person = self._question("Who is the message for?")
        app = letters.CHAT_APPS.get(app.lower(), app.lower())
        if app:
            self._do_open_app({"name": app}, None, control)
            control.sleep(0.2)
            self._expected = self._front()
        else:
            self._expected = self._front()
            if composer(self._observe()) is None and not chats(self._observe()):
                raise LookupError("no chat app is in front")
        place = app.title().replace("Whatsapp", "WhatsApp") or "this app"
        self._chat_list(place, control)
        person, title = self._to_chat(person, place, control)
        if not text and args.get("ask_text"):
            text = self._question(f"What should I write to {title}?", words=True)
        if not text:
            return f"opened the chat with {title}"
        now, box = self._until(composer, control, 6)
        if box is None:
            raise LookupError(f"there is no box to write in for {title}")
        draft = words_in(box, now) or ""
        mine = bool(self._typed.text) and same_words(draft, self._typed.text)  # words I wrote and the user corrected
        if draft.strip() and not mine and not same_words(draft, text):
            raise Declined(f"There is already an unsent message in the chat with {title}, so I did not write over it.", final=True)
        self.host.status(f"Writing to {title}…")
        for attempt in range(3):
            if same_words(draft, text):
                break
            try:  # only while this very chat is open: the user may click another one in between
                now = self._put(lambda o: composer(o) if open_chat(o, title, person) else None, text, control, "the message box", attempt > 0 or mine and bool(draft.strip()))
                break
            except LookupError:
                if attempt == 2:
                    raise
                self._to_chat(person, place, control)
        if not open_chat(now, title, person):
            raise RuntimeError(f"I am not sure that the chat with {title} is open, so I did not send anything")
        there = words_in(composer(now), now)
        if there is not None and not same_words(there, text):
            raise RuntimeError(f"The box holds other words than yours, so I did not send anything. They are in the chat with {title}")
        try:
            now = self._approved(Risk(Level.COUNTDOWN, f"sends this to {title} on {place}"), now.window.hwnd) or now
        except Declined as no:
            raise Declined(f"Not sent. The words are still in the chat with {title}.", final=True) from no
        box = composer(now)
        there = words_in(box, now)
        if box is None or not open_chat(now, title, person) or there is not None and not same_words(there, text):
            raise RuntimeError("The chat changed while I waited, so I did not send anything")
        if not box.focused:
            self.host.point(*box.center)
            inputs.click(*box.center, control)
            control.sleep(0.1)
        inputs.press("enter", control)
        return self._sent_or_not(text, title, now, control, f" on {place}")

    def _sent_or_not(self, words: str, to: str, before: screen.Observation, control: Control, where: str = "") -> str:
        """Sent is said only if the message is seen in its chat."""
        gone = self._went_out(words, to, before.window.hwnd, control, before)
        whom = f" to {to}{where}" if to else ""
        if gone is False:
            raise Unverified("I pressed Send, but the words are still in the box. Please look whether they were sent; I do not send them twice")
        if gone is None:
            raise Unverified(f"I pressed Send for the message{whom}, but I cannot see it in the chat. Please check; I do not send it twice")
        return f'sent "{words[:80]}"{whom}'

    def _send_button(self, now: screen.Observation, like: re.Pattern[str] = _SEND, title: str = "Send") -> screen.Element | None:
        """The Send button that belongs to the box with the words; the user is asked if several could be meant."""
        found = [e for e in now.elements if e.kind in ("button", "splitbutton", *(("link",) if like is _POST else ())) and like.match(e.name.strip())]
        if len(found) < 2:
            return found[0] if found else None
        focused = self._in_draft(now)
        box = focused if focused is not None and focused.editable and not safety.is_search_field(focused) else composer(now)
        if box is None:
            return self._which(found[:9], title, now)
        b = box

        def far(e: screen.Element) -> float:
            dx = max(b.rect.left - e.center[0], 0, e.center[0] - b.rect.right)
            dy = max(b.rect.top - e.center[1], 0, e.center[1] - b.rect.bottom)
            return float(dx + dy)

        found.sort(key=far)
        return found[0] if far(found[0]) + 40 < far(found[1]) else self._which(found[:9], title, now)

    def _post_it(self, control: Control) -> str:
        """"Please post that": the button of the page that makes the post public, whatever it is called there. Never clicked twice."""
        now = self._observe()
        self._expected = self._expected or now.window.hwnd
        button = self._send_button(now, _POST, "Post")
        if button is None:
            raise LookupError("I see no button here that posts it")
        empty = [e for e in now.elements if e.editable and _CAPTION.search(e.name) and not (words_in(e, now) or "").strip()]
        without = f". No words are written in “{empty[0].name.strip()[:40]}”" if empty else ""
        try:
            fresh = self._approved(Risk(Level.COUNTDOWN, f'clicks "{button.name.strip()}", so that others can see it{without}'), now.window.hwnd, button) or now
        except Declined as no:
            raise Declined("Not posted. Everything is still there.", final=True) from no
        button, before = self._still_there(button, fresh), len(_POSTED.findall(fresh.page_text))
        x, y = button.center
        self.host.point(x, y)
        inputs.click(x, y, control)
        told = self._until(lambda o: next((m[0] for m in list(_POSTED.finditer(o.page_text))[before:]), "") or next((m[0] for _, t in o.texts if (m := _POSTED.search(t)) and t not in fresh.page_text), ""), control, 25, "Waiting until the page says that it is posted…")[1]
        if not told:
            raise Unverified(f"I clicked “{button.name.strip()}”, but the page does not say that it was posted. Please look; I do not click it a second time")
        return f"posted it: the page says “{told}”"

    def _do_send(self, args: dict[str, Any], __: Any, control: Control) -> str:
        """"Send it": what already stands in the message box or the email in front."""
        if args.get("how") == "post":
            return self._post_it(control)
        now = self._observe()
        self._expected = self._expected or now.window.hwnd
        hwnd, box, button = now.window.hwnd, composer(now), self._send_button(now)
        mail = any(e.editable and _SUBJECT.search(e.name) for e in now.elements)
        if mail and button is not None and not any(people_in(line, now, {a.shown: a.address for a in self._added})[0] for _, line in address_lines(now, button)):
            self._receiver(now, button)  # says which name has no address
            raise LookupError("this email has no receiver yet. Say who it is for, for example “in the To field write” and the name")
        words = words_in(box, now)
        if button is None and (box is None or words is not None and not words.strip()):
            raise LookupError("there is nothing written here that could be sent")
        try:
            fresh = self._approved(Risk(Level.COUNTDOWN, f'clicks "{button.name}"' if button else "sends the message"), hwnd, button) or now
        except Declined as no:
            raise Declined("Not sent. The words are still there.", final=True) from no
        to = self._receiver(fresh, button)
        if button is not None:
            button = self._still_there(button, fresh)
            self.host.point(*button.center)
            x, y = button.center
            inputs.click(x, y, control)
        else:
            box = composer(fresh)
            if box is None:
                raise LookupError("the message box has gone, so I did not send anything")
            if not box.focused:
                self.host.point(*box.center)
                inputs.click(*box.center, control)
                control.sleep(0.1)
            inputs.press("enter", control)
        if mail:
            return self._mail_sent("", to, control, fresh)
        if not (words or "").strip():
            raise Unverified("I clicked Send" + (f" for {to}" if to else "") + ". I cannot read this app's box, so please check whether it was sent")
        return self._sent_or_not(words or "", to, fresh, control)

    def _mail_sent(self, subject: str, to: str, control: Control, before: screen.Observation) -> str:
        """Sent is said only if the program says so. A window that is gone may as well have been closed."""
        said = len(_MAIL_SENT.findall(before.page_text))

        def done(o: screen.Observation) -> bool:
            return len(_MAIL_SENT.findall(o.page_text)) > said

        what = f"the email{f' “{subject}”' if subject else ''}{f' to {to}' if to else ''}"
        now, sent = self._until(done, control, 8)
        if sent:
            return f"sent {what}"
        still = any(e.editable and _SUBJECT.search(e.name) for e in now.elements)
        raise Unverified(f"I clicked Send for {what}, but " + ("it is still open. Please check whether something is missing" if still else "I see no “message sent”. Please look into the Sent folder; I do not send it twice"))

    def _front(self) -> int:
        return self._observe().window.hwnd

    def _chat_list(self, place: str, control: Control) -> None:
        """Wait until the app shows its chats."""
        def ready(o: screen.Observation) -> bool:
            return not _LOADING.search(o.page_text) and (search_box(o) is not None or len(chats(o)) > 2 or bool(_LOG_IN.search(o.page_text)))

        seen, ok = self._until(ready, control, 40, f"Waiting for {place} to load…")
        if search_box(seen) is None and _LOG_IN.search(seen.page_text):
            self._question(f"{place} needs you to log in first. Do that, then say “done”.")
            seen, ok = self._until(ready, control, 40)
        if not ok:
            raise LookupError(f"{place} does not show its chats")

    def _to_chat(self, person: str, place: str, control: Control) -> tuple[str, str]:
        """Click the right chat: from the list, else with the app's own search."""
        for attempt in range(3):
            self.host.status(f"Looking for {person}…")
            seen = self._observe()
            choice = choose(person, chats(seen))
            if not isinstance(choice, tuple) or names.person_likeness(person, choice[1]) < 0.9:
                choice = self._search_chat(person, control) or choice
            if isinstance(choice, tuple):
                title = " ".join(choice[1].split())[:60]
                self._click_row(title, person, control)
                return person, title
            if choice and len({names.plain(t) for _, t in choice}) == 1:  # two chats of the same name
                title = " ".join(choice[0][1].split())[:60]
                row = self._which([e for e, _ in choice], title, self._observe(), f"There are {len(choice)} chats called {title}. Which one? Say its number.")
                self._click_row(title, person, control, row)
                return person, title
            if attempt == 2:
                break
            if choice:
                titles = list(dict.fromkeys(" ".join(t.split())[:40] for _, t in choice))[:4]
                answer = self._question(f"Which one: {', '.join(titles[:-1])} or {titles[-1]}?", of_these=True)
                person = titles[n - 1] if (n := chosen(answer, len(titles))) else answer
            else:
                person = self._question(f"I cannot find “{person}” on {place}. What is the chat called exactly?")
        raise Declined(f"I could not find that chat on {place}.", final=True)

    def _search_chat(self, person: str, control: Control) -> tuple[screen.Element, str] | list[tuple[screen.Element, str]] | None:
        plain_name = re.sub(r"\s+(?:group|grp)$", "", person, flags=re.IGNORECASE)
        first = plain_name.split()[0]
        choice: tuple[screen.Element, str] | list[tuple[screen.Element, str]] | None = None
        for query in dict.fromkeys((plain_name, first if len(first) > 2 else plain_name)):
            seen, box = self._until(search_box, control, 3)
            if box is None:
                return None
            before = [t for _, t in chats(seen)]

            def changed(o: screen.Observation, before: list[str] = before) -> bool:
                return [t for _, t in chats(o)] != before

            self._do_type_text({"text": query, "id": box.id, "replace": True}, _context(seen), control)
            self._until(changed, control, 2.5)
            control.sleep(0.5)  # the list fills up in two steps: chats, then contacts
            choice = choose(person, chats(self._observe()))
            if choice:
                return choice
        return choice

    def _click_row(self, title: str, person: str, control: Control, row: screen.Element | None = None) -> None:
        for again in range(2):
            seen = self._observe()
            if again or row is None:
                row = next((e for e, t in chats(seen) if " ".join(t.split())[:60] == title), None)
            if row is not None:
                self.host.point(*row.center)
                inputs.click(*row.center, control)
            if self._until(lambda o: open_chat(o, title, person), control, 4)[1]:
                return
        raise LookupError(f"the chat with {title} did not open")

    # --------------------------------------------------------------------- email

    def _do_email(self, args: dict[str, Any], _: Any, control: Control) -> str:
        """Write an email in the user's own webmail; it is sent only after approval."""
        to, subject, body, app = (str(args.get(k) or "").strip() for k in ("to", "subject", "body", "app"))
        if self.mode != modes.DRIVE:
            raise LookupError("this needs the mouse and keyboard")
        if not to:
            to = letters.address(self._question("Who is the email for? Say the name or the address."))
        if not body:
            body = self._question(f"What should the email to {to} say?", words=True)
        written: list[tuple[str, str]] = []
        writer = None
        if args.get("exact") and not (self._task_brain() is not None and (args.get("told") and len(body.split()) >= 4 or not subject)):
            written.append((subject or letters.plain_email(to, body)[0], body))
        else:  # the page needs a few seconds to open anyway
            writer = threading.Thread(target=lambda: written.append(self._word_email(to, subject, body, control, bool(args.get("exact") and not args.get("told")))), daemon=True)
            writer.start()
        app = letters.MAIL_APPS.get(app.lower(), "") or self.settings.mail_service
        address = COMPOSE.get(app, COMPOSE["gmail"])
        self.host.status(f"Opening {app.title()}…")
        if not (not args.get("app") and not args.get("browser") and self._new_mail_here(control)):
            self._opened = self._open_page(address, args.get("browser"), control).hwnd or 0
            control.sleep(1.0)
            self._expected = self._opened or self._front()

        def field(pattern: re.Pattern[str]) -> Any:
            return lambda o: next((e for e in o.elements if e.kind in ("edit", "combobox", "group", "document", "custom") and pattern.search(e.name) and _in(e.rect, _page(o))
                                   and (e.editable or e.kind == "combobox") and e.rect != _page(o)), None)  # fmt: skip

        def ready(o: screen.Observation) -> bool:
            return field(_SUBJECT)(o) is not None or bool(_LOG_IN.search(o.page_text + " " + o.window.title))

        seen, ok = self._until(ready, control, 30, f"Waiting for {app.title()}…")
        if ok and field(_SUBJECT)(seen) is None:
            self._question(f"{app.title()} needs you to sign in. Do that, then say “done”.")
            seen, ok = self._until(lambda o: field(_SUBJECT)(o), control, 40)
        if not ok:
            raise LookupError(f"{app.title()} did not open a new email")
        receiver = self._recipient(to, field(_TO), control)
        if writer:
            self.host.status("Writing the email…")
            while writer.is_alive():
                control.sleep(0.1)
        subject, body = written[0]
        self._put(field(_SUBJECT), subject, control, "the subject line")
        now = self._put(field(_BODY), body, control, "the email's text")
        self.results["R" + str(len(self.results) + 1)] = body
        try:
            now = self._approved(Risk(Level.COUNTDOWN, f"sends this email to {receiver}"), now.window.hwnd, self._send_button(now)) or now
        except Declined as no:
            raise Declined("Not sent. The email is still open as a draft.", final=True) from no
        button = self._send_button(now)
        if button is None:
            raise LookupError("I cannot find the Send button; the email is ready, please send it yourself")
        x, y = button.center
        self.host.point(x, y)
        inputs.click(x, y, control)
        return self._mail_sent(subject, receiver, control, now)

    def _well_worded(self, mind: Any, to: str, subject: str, about: str, exact: bool, control: Control) -> tuple[str, str] | None:
        """Subject and text of an email from the task AI. None if it says something the user did not say, or gives no answer in time."""
        from . import offline  # it is made of this module too

        until = time.monotonic() + (60 if mind.online else 150)
        about_me = self.settings.about_me
        source = f"{self._request}\n{to}\n{subject}\n{about}\n{about_me}"
        rules = ("You write an email for the user. It was dictated, so a word may be misheard: use what fits the sense. Use only what the user said: never add names, dates, numbers, reasons, offers or promises, and no placeholders in brackets. "
                 "What the user says to you, such as “keep it polite” or “then send it”, is not part of the email. body: a greeting, then every point the user named in clear, correct sentences in paragraphs, then a closing"
                 + (" with the user's name if it is in ABOUT THE USER, else without a name." if about_me else " without a name.")
                 + " Write as the user (I), to the receiver (you). subject: three to eight words that say what it is about" + (", exactly as the user gave it." if subject else "."))
        job = f"THE USER SAID: {self._request}\n\nTO: {to}\n" + (f"SUBJECT: {subject}\n" if subject else "") + f"WHAT IT SAYS: {about}\n" + (f"ABOUT THE USER: {about_me}\n" if about_me else "")
        form = {"type": "object", "properties": {"subject": {"type": "string", "maxLength": 120}, "body": {"type": "string", "maxLength": 3000}}, "required": ["subject", "body"]}
        for _ in (0, 1):
            try:
                answer = mind.decide([{"role": "system", "content": rules}, {"role": "user", "content": job}], form, lambda: control.stopped or time.monotonic() > until, 900)
            except (GroqError, OSError):
                return None
            title, body = subject or answer["subject"].strip(" ."), re.sub(r"\n+\s*\[[^\]\n]{1,30}\][\s,.]*$", "", answer["body"].strip())
            if exact:
                return title, about
            new = [w for part in re.split(r"[\n.!?]+", body) for w in offline._names(part) if w not in source.lower() and w not in _POLITE_WORDS]
            if len(body) > 10 and "[" not in body and not new and offline._numbers(body) <= offline._numbers(source):
                return title, body
            job += f"\n\nYour last text held something the user did not say ({', '.join(new) or 'a number or a placeholder'}). Write it again without that."
        return None

    def _word_email(self, to: str, subject: str, about: str, control: Control, exact: bool = False) -> tuple[str, str]:
        """The AI words the email; if it cannot be reached in time, a plain text has to do. exact: only the subject is wanted."""
        if (mind := self._task_brain()) is not None and (made := self._well_worded(mind, to, subject, about, exact, control)) is not None:
            return made
        if exact:
            return subject or letters.plain_email(to, about)[0], about
        until = time.monotonic() + 15
        if not product.ONLINE_AI:
            plain_subject, body = letters.plain_email(to, about)  # the small model adds reasons nobody gave
            return subject or plain_subject, body
        job = (
            f"Write a short, polite email to {to if '@' not in to else 'the receiver'}. What it should say, in the sender's words: {about}\n"
            + (f"The subject is: {subject}\n" if subject else "")
            + "Use only these facts; do not invent names, dates or reasons, and do not use placeholders such as [Name]. "
            "Answer with the subject on the first line as “Subject: …”, an empty line, then the text of the email and nothing else."
        )
        try:
            answer = research.ask(self.groq, job, context="About the sender: " + self.settings.about_me if self.settings.about_me else "",
                                  cancelled=lambda: control.stopped or time.monotonic() > until)  # fmt: skip
        except (GroqError, OSError):
            answer = ""
        m = re.match(r"\W*subject\W*:\s*(?P<s>[^\n]+)\n+(?P<b>.+)", answer.strip(), re.IGNORECASE | re.DOTALL)
        if m and len(m["b"].strip()) > 10 and "[" not in m["b"]:
            return subject or m["s"].strip(" *"), research.plain(m["b"]).strip()
        plain_subject, body = letters.plain_email(to, about)
        return subject or plain_subject, body


def _context(observation: screen.Observation) -> Any:
    from .agent import TurnContext

    return TurnContext(observation)
