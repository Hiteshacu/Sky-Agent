"""Typing, unsent words, and the approval of what is sent or deleted.

The rules, the same in every program:
* "type ..." puts words into one box and does nothing else: no new tab, no Enter, nothing is sent.
  Without a box that is certain the user is asked, or told that there is none.
* What was approved is what happens: the words, the receiver and the button are read again after the
  user's yes, and if anything changed the user is asked again.
* Words are only erased where they were really read, and only unsent ones.
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING, Any

from . import inputs, modes, names, safety, screen, sight, skills, winapi
from .fields import (
    Added,
    Sent,
    Typed,
    boxes,
    chosen,
    in_browser,
    is_address,
    same_box,
    same_words,
    words_in,
)
from .safety import Declined, Level, Risk, Unverified

if TYPE_CHECKING:
    from typing import Any as _Base  # the agent, whose methods are used here

    from .inputs import Control
else:
    _Base = object

TYPED_AGAIN = 30.0  # seconds in which a word said once more corrects the one typed
SAME_BOX = 300.0  # seconds in which "type" goes on in the box that was used last
BLIND_SECONDS = 90.0  # as long a "yes, type there" counts, for this window with this title
DELETE_WITHIN = 900.0  # seconds in which "the message I just sent" is one that I sent
SHORT = 300  # unsent words up to this length are erased without another question
_EMPTY_TAB = re.compile(r"new (?:private |incognito |inprivate )?tab|start page|speed dial|about:blank|untitled", re.IGNORECASE)
_COUNTER = re.compile(r"\(\d+\+?\)|^[●*•]\s*")
_DELETE = re.compile(r"(?:delete|unsend|remove)\b(?!.*\b(?:chat|account|contact|group|conversation)\b)", re.IGNORECASE)
_SCOPE = re.compile(r"(?:delete|remove|unsend) (?:message )?for (?:everyone|me|all|yourself|you)|^(?:delete|unsend|remove)$", re.IGNORECASE)
_YES = re.compile(r"\W*(?:yes|yeah|yep|ok|okay|sure|right|correct|haan|do it|go ahead|type it)\b", re.IGNORECASE)


class Writing(_Base):
    """Mixed into the agent."""

    def _start_writing(self) -> None:
        self._typed = Typed()
        self._sent: Sent | None = None
        self._blind_ok: tuple[int, str, float] = (0, "", 0.0)  # window, title and time for which typing without a visible box was allowed
        self._mine: list[Typed] = []  # what I typed into boxes, the latest last
        self._added: list[Added] = []  # the people I put into drafts
        self.draft_shown = ""  # the words of the preview on screen, for the "Edit" button

    # ---------------------------------------------------------- where words go

    def _where_to_type(self, observation: screen.Observation) -> tuple[str, list[screen.Element]]:
        """"here": the cursor is in a box. "box": into this one. "ask": one of these. "address": an empty tab,
        "terminal", "blind": the program does not show its boxes. "none": there is no place for words."""
        focused, focus = observation.focused, self._focus(observation)
        chat = skills.composer(observation)
        if focus == "address" and chat is not None and not self._asked_for_address():
            return "ask", [chat, *([focused] if focused else [])]  # after a chat was opened by its address the cursor may still be up there
        if focus or focused is not None and focused.password:
            return "here", [focused] if focused else []
        if safety.runs_commands(observation):
            return "terminal", []
        if observation.focused_text is not None and not in_browser(observation):
            return "here", [focused] if focused else []
        found = boxes(observation)
        last = self._typed
        if last.box is not None and last.window == observation.window.hwnd and time.monotonic() - last.at < SAME_BOX:
            again = [e for e in found if same_box(e, last.box)]
            if len(again) == 1:
                return "box", again
        if chat is not None:
            return "box", [chat]
        if len(found) == 1:
            return "box", found
        if found:
            return "ask", found[:9]
        if not in_browser(observation):
            return "blind", []
        page = [e for e in observation.elements if e.kind != "document" and any(d.rect.contains(*e.center) for d in observation.elements if d.kind == "document")]
        bar = [e for e in observation.elements if e.editable and is_address(e, observation)]
        if bar and (_EMPTY_TAB.match(observation.window.title) or len(page) <= 2 and not observation.page_text.strip()):
            return "address", bar
        return "none", []

    def _likeliest(self, found: list[screen.Element], text: str, observation: screen.Observation) -> screen.Element | None:
        """Of several boxes the one these words surely belong into: made for them, under the user's pointer, or the
        only one that is still empty. None if it is not that clear; then the user is asked."""
        if suited := sight.suits(text, found):
            return suited
        pointed = [e for e in found if e.rect.contains(*winapi.cursor_pos())]
        if len(pointed) == 1:
            return pointed[0]
        empty = [e for e in found if words_in(e, observation) == "" and not safety.is_search_field(e) and not safety.is_secret(e, observation)]
        return empty[0] if len(empty) == 1 else None

    def _asked_for_address(self) -> bool:
        """Did the user just go to the address bar with my help?"""
        last = self._last_command
        return bool(last and last[0].args.get("keys") in ("ctrl+l", "ctrl+t", "ctrl+n") and time.monotonic() - last[1] < 60)

    def _place_to_type(self, context: Any, control: Control, text: str = "") -> None:
        """Put the cursor where the words belong. Never opens or leaves anything for it."""
        if self.mode != modes.DRIVE:
            return
        observation = context.observation
        how, found = self._where_to_type(observation)
        if how == "ask" and (likely := self._likeliest(found, text, observation)):
            how, found = "box", [likely]
        if how in ("here", "terminal"):
            return
        said = f" “{text[:60]}”" if text else " that"
        if how == "none":
            raise LookupError(f"I see no box to type{said} in here. Click into one first, or say “search for{said}”")
        if how == "blind":
            hwnd, titled, at = self._blind_ok
            if (hwnd, titled) == (observation.window.hwnd, observation.window.title) and time.monotonic() - at < BLIND_SECONDS:
                return
            title = observation.window.title[:50] or "this window"
            if not _YES.match(self.host.ask(f"I cannot see where the cursor is in “{title}”. Shall I type{said} there?") or ""):
                raise Declined("I typed nothing.", final=True)
            self._ensure_target()
            now = self._observe()
            if now.window.hwnd != observation.window.hwnd:
                raise LookupError("another window is in front now, so I typed nothing")
            self._blind_ok = (now.window.hwnd, now.window.title, time.monotonic())
            return
        if how == "address":
            inputs.press("ctrl+l", control)
        else:
            box = found[0] if how == "box" else self._which(found, text, observation, f"Where shall I type{said}? Say its number.")
            self._confirm(safety.for_typing(box, text, observation))
            self._ensure_target()
            self.host.point(*box.center)
            x, y = box.center
            inputs.click(x, y, control)
        for _ in range(4):
            control.sleep(0.12)
            context.observation = now = self._observe()
            focused = now.focused
            if focused is not None and (focused.editable or focused.kind in ("edit", "document")) and (how == "address" or same_box(focused, box)):
                return
        if how != "address" and (now.focused is None or not now.focused.editable):
            return  # it does not tell what has the cursor; the click was on the right box
        raise LookupError("the cursor did not go into that box, so I typed nothing")

    def _after_typing(self, text: str, context: Any, control: Control, last: bool = True) -> str:
        """See whether the words arrived, remember where they are, and say what was not done."""
        before = context.observation
        if self.mode != modes.DRIVE:
            return ""
        arrived: bool | None = None
        box = None
        for _ in range(4):
            control.sleep(0.1)
            now = self._observe()
            if now.window.hwnd != before.window.hwnd:
                break
            box = now.focused
            there = words_in(box, now)
            arrived = None if there is None else names.plain(text)[:200] in names.plain(there) or not names.plain(text)
            if arrived is not False:
                break
        if box is not None and box.password:
            box = None
        self._typed = Typed(text, time.monotonic(), before.window.hwnd, box)
        if box is not None and arrived is not False:
            self._mine = [*self._mine[-19:], self._typed]
        focus = self._focus(now)
        if arrived is False:
            return ", but I do not see it there. Please check"
        if focus == "address":
            if screen.selected_text_length() > 0:
                inputs.press("delete", control)  # the browser's own guess behind the words: Enter must not open that
            return " in the address bar. Say “press Enter” to open it" if last else " in the address bar"
        if focus == "chat":
            return f" into “{box.name[:50]}”; it is not sent" if box and box.name else "; it is not sent"
        where = f" into “{box.name[:50]}”" if box is not None and box.name and box.kind != "document" else ""
        return where + (". Say “press Enter” to search" if focus == "search" and last else "")

    def _box_moved(self, box: screen.Element | None) -> Any:
        """A test for the typing: has the cursor left the box?"""
        return lambda: screen.focus_left(box)

    # ------------------------------------------------------------ unsent words

    def _unsent(self, observation: screen.Observation) -> tuple[screen.Element | None, str | None]:
        """The box with the words that were not sent yet, and these words. The box with the cursor is the one that is
        meant, also if it is empty: another one is never taken in its place without asking."""
        focused, focus = observation.focused, self._focus(observation)
        if focused is not None and focus not in ("", "address"):
            words = words_in(focused, observation)
            if focus != "search" or words is None or words.strip():
                return focused, words
        tries: list[screen.Element | None] = []
        if self._typed.box is not None and self._typed.window == observation.window.hwnd:
            again = [e for e in boxes(observation) if same_box(e, self._typed.box)]
            tries += again if len(again) == 1 else []
        tries += [skills.composer(observation), focused if focus in ("address", "search") else None]
        known = [(e, words_in(e, observation)) for e in tries if e is not None]
        return next(((e, w) for e, w in known if w and w.strip()), None) or next(iter(known), (None, None))

    def _written_elsewhere(self, observation: screen.Observation, box: screen.Element | None) -> tuple[screen.Element, str] | None:
        """Another box here with words that I typed."""
        for typed in reversed(self._mine):
            if typed.window != observation.window.hwnd or typed.box is None or time.monotonic() - typed.at > SAME_BOX:
                continue
            found = [e for e in boxes(observation) if same_box(e, typed.box) and (box is None or not same_box(e, box))]
            if len(found) == 1 and typed.text.strip() and names.plain(typed.text) in names.plain(words_in(found[0], observation) or ""):
                return found[0], typed.text
        return None

    def _into(self, box: screen.Element, control: Control) -> screen.Element:
        """Put the cursor into this box and make sure that it is there: nothing is erased otherwise."""
        now = self._observe()
        here = [e for e in now.elements if same_box(e, box)]
        if len(here) != 1:
            raise LookupError("I cannot tell which box you mean any more, so I changed nothing")
        if here[0].focused:
            return here[0]
        self.host.point(*here[0].center)
        x, y = here[0].center
        inputs.click(x, y, control)
        for _ in range(5):
            control.sleep(0.12)
            focused = self._observe().focused
            if focused is not None and same_box(focused, here[0]):
                return focused
        raise LookupError("the cursor did not go into that box, so I left it")

    def _empty_box(self, box: screen.Element, old: str, control: Control, only: str = "") -> None:
        """Take the words out of a box, after making sure that these words are still in it. ``only``: not all of
        them, but these at the end."""
        def others(o: screen.Observation) -> list[tuple[str, str | None]]:
            return [(e.name, words_in(e, o)) for e in boxes(o) if not same_box(e, box)]

        now = self._observe()
        here = next((e for e in now.elements if same_box(e, box)), None)
        if here is None or not same_words(words_in(here, now) or "", old):
            raise LookupError("the words in that box have changed, so I left them")
        self._confirm(safety.for_typing(here, "", now))
        here = self._into(here, control)
        before = others(self._observe())
        if only:
            inputs.press("ctrl+end", control)
            inputs.press("backspace", control, len(only))
        else:
            inputs.press("ctrl+a", control)
            inputs.press("backspace", control)
        left = old.rstrip()[: len(old.rstrip()) - len(only)] if only else ""
        for _ in range(6):
            control.sleep(0.1)
            now = self._observe()
            here = next((e for e in now.elements if same_box(e, box)), None)
            if here is not None and same_words(words_in(here, now) or "", left):
                if others(now) != before:
                    raise Unverified("I erased it, but another box changed too. Say “undo” if that was wrong")
                return
        raise Unverified("I tried to erase it, but the box does not look as it should. Please check, or say “undo”")

    def _do_clear_draft(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Erase everything": the unsent words, never a chat or something that was sent."""
        observation = context.observation
        if (line := self._line_with_cursor(observation)) and any(a.window == observation.window.hwnd for a in self._added):
            return str(self._do_clear_field({"field": line, "mine": True}, context, control))
        box, words = self._unsent(observation)
        elsewhere = self._written_elsewhere(observation, box)
        if elsewhere and not (words or "").strip():  # the cursor has moved on since
            box, words = elsewhere[0], words_in(elsewhere[0], observation)
            args = {**args, "ask": True}
        if box is None:
            raise LookupError("I see no unsent text here. I never clear a chat or anything that was sent")
        if words is None:
            raise LookupError("I cannot read what is in this box, so I did not erase it. Click into it and say “select all”, then “delete this”")
        if not words.strip():
            return f"there is no unsent text{f' in “{box.name[:40]}”' if box.name else ''}; the box is empty already"
        return self._clear_box(box, words, args, observation, control)

    def _clear_box(self, box: screen.Element, words: str | None, args: dict[str, Any], observation: screen.Observation, control: Control) -> str:
        if words is None:
            raise LookupError("I cannot read what is in this box, so I did not erase it")
        if not words.strip():
            return f"“{box.name[:40]}” is empty already"
        only = self._my_part(box, words) if args.get("mine") else ""
        if args.get("mine") and not only:
            raise LookupError("what I typed there has been changed since, so I left it. Say “erase everything” to empty the box")
        only = "" if same_words(only, words) else only
        if args.get("ask"):
            where = f" in “{box.name[:40]}”" if box.name else ""
            if not _YES.match(self.host.ask(f"Shall I remove “{(only or words).strip()[:80]}”{where}?") or ""):
                raise Declined("I erased nothing.", final=True)
            self._ensure_target()
        if len(words) > SHORT or box.kind == "document" and not safety.is_composer(box):
            self._confirm(Risk(Level.ALLOW, f'erases {f"the last {len(only)}" if only else f"all {len(words)}"} characters in “{box.name[:50] or observation.window.title[:50]}”'))
            self._ensure_target()
        self._empty_box(box, words, control, only)
        self._typed = Typed("", 0.0, observation.window.hwnd, box)
        self._mine = [m for m in self._mine if m.box is None or m.window != observation.window.hwnd or not same_box(m.box, box)]
        return ("removed what I typed" if only else "erased the unsent text") + ". Say “undo” to get it back"

    def _my_part(self, box: screen.Element, words: str) -> str:
        """The end of the box's words that I typed; "" if it is not mine any more."""
        whole = words.rstrip()
        end = len(whole)
        for typed in reversed(self._mine):
            if typed.box is None or not same_box(typed.box, box):
                continue
            rest, text = whole[:end].rstrip(), typed.text.strip()
            if not text or not rest.endswith(text):
                break
            end = len(rest) - len(text)
        return whole[end:]

    def _do_delete_what(self, _: dict[str, Any], context: Any, control: Control) -> str:
        """Only "delete": what it can mean here, and nothing without an answer."""
        observation = context.observation
        box, words = self._unsent(observation)
        choices: list[tuple[str, Any]] = []
        if box is not None and (words or "").strip():
            choices.append((f"the unsent text “{(words or '').strip()[:50]}”", lambda: self._do_clear_draft({}, context, control)))
        if observation.window.process == "explorer.exe" and (chosen_now := [e for e in observation.elements if e.selected and e.kind in ("listitem", "dataitem")]):
            what = f"“{chosen_now[0].name[:50]}”" if len(chosen_now) == 1 else f"the {len(chosen_now)} selected files"
            choices.append((what, lambda: self._do_press_keys({"keys": "delete"}, context, control)))
        if self._my_messages(observation):
            choices.append(("the message I sent last", lambda: self._do_delete_message({}, context, control)))
        if not choices:
            raise LookupError("I do not know what to delete here. Select it first, or say its name")
        listed = "\n".join(f"{i}. {name}" for i, (name, _do) in enumerate(choices, 1))
        answer = self.host.ask(f"What shall I delete?\n{listed}\n{'Say the number.' if len(choices) > 1 else 'Say “yes” or “no”.'}") or ""
        n = _choice(answer, len(choices), [name for name, _do in choices]) or (1 if len(choices) == 1 and _YES.match(answer) else 0)
        if not n:
            raise Declined("I deleted nothing.", final=True)
        self._ensure_target()
        return str(choices[n - 1][1]())

    def _do_redraft(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Change it to ...": other words in place of the unsent ones."""
        text = str(args.get("text") or "")
        box, words = self._unsent(context.observation)
        if box is None or words is None:
            raise LookupError("I see no unsent text here that I could change")
        self._confirm(safety.for_typing(box, text, context.observation))
        if words.strip():
            self._empty_box(box, words, control)
            context.observation = self._observe()
        else:
            self._place_to_type(context, control, text)
        inputs.type_text(text, control, soft_breaks=True)
        return f'typed "{text[:80]}" instead' + self._after_typing(text, context, control)

    def _do_retype(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """The word that was typed a moment ago was wrong: take it back and type the right one."""
        text, last, observation = str(args.get("text") or ""), self._typed, context.observation
        if not last.text or last.window != observation.window.hwnd or time.monotonic() - last.at > 2 * TYPED_AGAIN:
            raise LookupError("I have not typed anything here just now")
        box = observation.focused
        if box is None or last.box is None or not same_box(box, last.box):
            raise LookupError("the cursor is not in the box I typed into any more, so I changed nothing")
        self._confirm(safety.for_typing(box, text, observation))
        there = (words_in(box, observation) or "").rstrip()
        if same_words(there, last.text) or self._focus(observation) == "address" and there.lower().startswith(last.text.lower()):
            inputs.press("ctrl+a", control)
        elif there.endswith(last.text.rstrip()):
            inputs.press("backspace", control, len(last.text.rstrip()))
        else:
            raise LookupError("what I typed has been changed since, so I left it")
        inputs.type_text(text, control)
        return f'typed "{text[:80]}" instead' + self._after_typing(text, context, control)

    # ---------------------------------------------------------- what is approved

    def _receiver(self, observation: screen.Observation, anchor: screen.Element | None = None, sends: bool = True) -> str:
        """Who would get it: the open chat, or everybody in the To, Cc and Bcc lines of the draft."""
        lines = skills.address_lines(observation, anchor)
        if not lines:
            return getattr(self, "_goes_to", "") or skills.chat_name(observation)
        found = []
        for what, line in lines:
            people, unread = skills.people_in(line, observation, {a.shown: a.address for a in self._added if a.window == observation.window.hwnd})
            if unread and not sends:
                people = [*people, *unread]
            elif unread:
                raise LookupError(f"I cannot read the address behind “{unread[0][:40]}” in the {what} line, so I did not send it. Please check it and press Send yourself")
            found += [f"{p}{'' if what == 'To' else f' ({what})'}" for p in people]
        return ", ".join(dict.fromkeys(found))

    def _what_is_there(self, hwnd: int, anchor: screen.Element | None = None, sends: bool = True) -> tuple[tuple[Any, ...], str, screen.Observation]:
        """What an approval is about: the window, the sender, the receivers, the files and all words that would go out.
        Something to compare, the same in words for the user, and the screen it was read from. ``anchor``: something
        in the draft that is meant, if several are open."""
        now = screen.observe(hwnd, settle_browser=False)
        title = " ".join(_COUNTER.sub("", now.window.title).split())
        area = skills.panel(now, anchor)
        mail = bool(skills.address_lines(now, anchor))
        receiver = self._receiver(now, anchor, sends)
        described = f' in "{title[:60]}"' + (f"\nTo: {receiver}" if receiver else "")
        sender, files = skills.sender(now) if mail else "", skills.attachments(now, area)
        if mail:
            described += f"\nFrom: {sender or '(I cannot see which account; please look)'}"
        if files:
            described += f"\nAttached: {', '.join(files)}"
        texts: list[tuple[str, str | None]] = []
        lines = empty = ""
        for e in now.elements:
            if not e.editable or e.password or safety.is_search_field(e) or is_address(e, now) or area is not None and not area.contains(*e.center):
                continue
            words = words_in(e, now)
            texts.append((e.name, words))
            writes = e.kind != "document" and safety.is_composer(e)
            if words is None and writes:
                lines += f'\n{e.name[:60] or "Text"}: (this app does not let me read it; please look at it yourself)'
            elif words and words.strip():
                self.draft_shown = words.strip() if writes or not self.draft_shown else self.draft_shown
                lines += f'\n{e.name[:60] or "Text"}: "{words.strip()}"'
            elif writes:
                empty = f'\nBut "{e.name[:60]}" is empty.'
        return (now.window.hwnd, title if not receiver else "", receiver, sender, tuple(files), tuple(texts)), described + (lines or empty), now

    def _approved(self, risk: Risk, hwnd: int, anchor: screen.Element | None = None, sends: bool = True) -> screen.Observation | None:
        """Ask with everything that would go out on show. After the yes it is read again: only the same thing
        may happen, anything else is asked about anew. Returns the screen as it is then, None if nothing was asked."""
        if risk.level in (Level.NONE, Level.REFUSE):
            self._confirm(risk)
            return None
        note = ""
        for _ in range(3):
            self.draft_shown = ""
            before, shown, _now = self._what_is_there(hwnd, anchor, sends)
            self._confirm(Risk(risk.level, note + risk.reason + shown))
            self._ensure_target()
            after, _shown, now = self._what_is_there(hwnd, anchor, sends)
            if after == before:
                return now
            note = "This changed while I waited, so I ask again. Now it "
        raise Declined("It kept changing while I asked, so I did nothing.", final=True)

    # -------------------------------------------------------------- after sending

    def _copies(self, words: str, observation: screen.Observation) -> list[screen.Element]:
        """The messages in the open chat with exactly these words, from top to bottom."""
        page, box = skills._page(observation), skills.composer(observation)
        wanted = names.plain(words)
        if not wanted or box is None:
            return []
        left, bottom = page.left + page.width * 0.3, box.rect.top
        found = [(rect, text) for rect, text in observation.texts if names.plain(text) == wanted]
        # Some programs give a message as one row: "You: hello, 10:42, Delivered".
        found += [(e.rect, e.name) for e in observation.elements if e.kind in ("listitem", "dataitem", "group", "custom", "document") and not e.editable and e.rect.height < page.height / 2
                  and f" {wanted} " in f" {names.plain(e.name)} " and not any(e.rect.contains(*r.center) for r, _ in found)]
        inside = sorted({(r.top, r.left): (r, t) for r, t in found if r.center[0] > left and r.bottom <= bottom + 4}.items())
        return [screen.Element(30_000 + i, "text", words.strip(), r) for i, (_, (r, _t)) in enumerate(inside)]

    def _went_out(self, words: str, to: str, hwnd: int, control: Control, before: screen.Observation | None = None) -> bool | None:
        """Was the message sent? True only if it stands in the same chat now and did not before; False if it is still
        in its box; None if that cannot be seen."""
        chat = skills.chat_name(before) if before is not None else to
        already = len(self._copies(words, before)) if before is not None else 0
        result: bool | None = None
        for _ in range(15):
            control.sleep(0.2)
            try:
                now = screen.observe(hwnd, settle_browser=False)
            except (OSError, RuntimeError):
                return None
            box = skills.composer(now)
            if box is None or chat and names.plain(skills.chat_name(now)) != names.plain(chat):
                result = None  # another page or chat is shown: that says nothing about the message
                continue
            there = words_in(box, now)
            if there is not None and there.strip() and same_words(there, words):
                result = False
                continue
            result = None
            if len(self._copies(words, now)) > already:
                self._sent = Sent(words.strip(), skills.chat_name(now), hwnd, time.monotonic())
                self._typed = Typed("", 0.0, hwnd, self._typed.box)
                return True
        return result

    # ------------------------------------------------------- deleting a message

    def _my_messages(self, observation: screen.Observation) -> list[screen.Element]:
        """The message sent last from here, if this is surely its chat. Several if its words stand there more than once."""
        sent, chat = self._sent, names.plain(skills.chat_name(observation))
        if sent is None or sent.window != observation.window.hwnd or time.monotonic() - sent.at > DELETE_WITHIN:
            return []
        return self._copies(sent.text, observation) if chat and chat == names.plain(sent.to) else []

    def _do_delete_message(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """The message sent last: its own menu, and only after the user approved exactly this message."""
        observation, scope = context.observation, str(args.get("scope") or "")
        box = skills.composer(observation)
        if box is None:
            raise LookupError("I see no chat here in which I sent a message. Open it first; or say “click” and the name of what you want to press")
        if (words_in(box, observation) or "").strip() and not scope:
            answer = self.host.ask("There is unsent text in the box. Do you mean\n1. the unsent text\n2. the message that was sent last\nSay the number.") or ""
            n = _choice(answer, 2)
            if n == 1:
                return self._do_clear_draft({}, context, control)
            if n != 2:
                raise Declined("I deleted nothing.", final=True)
        found = self._my_messages(observation)
        if not found:
            raise LookupError("I only delete a message that I sent myself a moment ago, in its own chat, to be sure that it is the right one. "
                              "For another one, right-click it and choose Delete, or say “show numbers” and I click what you choose")
        message = found[0] if len(found) == 1 else self._which(found, "message", observation, f"There are {len(found)} messages with these words. Which one shall I delete? Say its number.")
        sent = self._sent
        assert sent is not None
        whom = {"me": " only for you", "everyone": " for everyone"}.get(scope, "")
        self._confirm(Risk(Level.ALLOW, f'deletes the message you sent to {sent.to}{whom}: "{sent.text}"'))
        self._ensure_target()
        now = self._observe()
        copies = self._my_messages(now)
        if now.window.hwnd != observation.window.hwnd or len(copies) != len(found):
            raise LookupError("the chat has changed while I asked, so I deleted nothing")
        message = min(copies, key=lambda e: abs(e.center[1] - message.center[1]) + abs(e.center[0] - message.center[0]))
        beside = _neighbours(now, message)
        old = {(e.kind, e.name) for e in now.elements}
        self.host.point(*message.center)
        inputs.click(*message.center, control, button="right")
        now, item = self._until(lambda o: next((e for e in o.elements if e.kind in ("menuitem", "listitem", "button") and _DELETE.match(e.name) and (e.kind, e.name) not in old), None), control, 2.5)
        if item is None:
            inputs.press("esc", control)
            raise LookupError("this message's menu shows no Delete, so I deleted nothing")
        seen = {(e.kind, e.name) for e in now.elements}

        def choices(o: screen.Observation) -> list[screen.Element]:
            return [e for e in o.elements if e.kind in ("button", "menuitem", "listitem", "radio") and _SCOPE.search(e.name) and (e.kind, e.name) not in seen]

        if _SCOPE_NAMED.search(item.name):  # the menu itself says for whom
            offered = [e for e in now.elements if e.kind == item.kind and (e.kind, e.name) not in old and _SCOPE_NAMED.search(e.name)]
            item = self._scope(offered, scope, sent.text, control)
        x, y = item.center
        inputs.click(x, y, control)
        now, scopes = self._until(choices, control, 2.0)
        if scopes:
            wanted = self._scope(scopes, scope, sent.text, control)
            now = self._observe()
            fresh = next((e for e in choices(now) if e.name == wanted.name), None)
            if fresh is None:
                raise LookupError("the question about deleting has gone, so I did not go on")
            inputs.click(*fresh.center, control)
        elif scope and not _SCOPE_NAMED.search(item.name):
            raise Unverified(f"this app did not ask for whom to delete, so I cannot say whether it is gone{whom}. Please check")

        def gone(o: screen.Observation) -> bool:
            """Only in the same chat, with the messages around it still in view, does it count that it is missing."""
            if o.window.hwnd != observation.window.hwnd or choices(o) or names.plain(skills.chat_name(o)) != names.plain(sent.to):
                return False
            around = {names.plain(t) for _, t in o.texts}
            if any(_DELETED.search(t) for _, t in o.texts) and len(self._copies(sent.text, o)) < len(copies):
                return True
            return len(self._copies(sent.text, o)) < len(copies) and (not beside or bool(beside & around))

        if not self._until(gone, control, 4)[1]:
            raise Unverified("I chose Delete, but I cannot see that this message is gone. Please check")
        self._sent = None
        return f"deleted the message to {sent.to}{whom}"

    def _scope(self, offered: list[screen.Element], scope: str, words: str, control: Control) -> screen.Element:
        """The button for deleting only here or for everyone: the one that was asked for, never another one."""
        named = [e for e in offered if _SCOPE_NAMED.search(e.name)]
        listed = "\n".join(f"{i}. {e.name}" for i, e in enumerate(offered, 1))
        if scope:
            pattern = _FOR_ME if scope == "me" else _FOR_ALL
            if fits := [e for e in named if pattern.search(e.name)]:
                return fits[0]
            self._ensure_target()
            inputs.press("esc", control)
            here = ", ".join(f"“{e.name}”" for e in named) or "nothing like that"
            raise Declined(f"“Delete for {scope}” is not offered for this message, only {here}. I deleted nothing.", final=True)
        if not named:
            return offered[0]  # just "Delete": that was approved
        question = f"How shall I delete “{words[:80]}”?\n{listed}\nSay the number." if len(offered) > 1 else f"Only “{offered[0].name}” is possible for “{words[:80]}”. Shall I do that?"
        answer = self.host.ask(question) or ""
        n = _choice(answer, len(offered), [e.name for e in offered]) or (1 if len(offered) == 1 and _YES.match(answer) else 0)
        self._ensure_target()
        if not n:
            inputs.press("esc", control)
            raise Declined("I deleted nothing.", final=True)
        return offered[n - 1]


_SCOPE_NAMED = re.compile(r"\bfor (?:everyone|me|all|yourself|you|both|\w+ and me)\b", re.IGNORECASE)
_FOR_ME = re.compile(r"\bfor (?:me|yourself|you)\b", re.IGNORECASE)
_FOR_ALL = re.compile(r"\bfor (?:everyone|all|both)\b", re.IGNORECASE)
_DELETED = re.compile(r"\b(?:you deleted this message|message (?:was )?deleted|message (?:was )?unsent|you unsent a message)\b", re.IGNORECASE)


def _neighbours(observation: screen.Observation, message: screen.Element) -> set[str]:
    """The texts nearest to a message in its chat: while they are in view, nobody scrolled or went to another chat."""
    page = skills._page(observation)
    near = sorted(((abs(r.center[1] - message.center[1]), names.plain(t)) for r, t in observation.texts
                   if r.center[0] > page.left + page.width * 0.3 and not r.contains(*message.center) and len(names.plain(t)) > 1 and names.plain(t) != names.plain(message.name)), key=lambda f: f[0])  # fmt: skip
    return {t for _, t in near[:6]}


def _choice(answer: str, count: int, called: list[str] | None = None) -> int:
    """The number the user chose from a short list, by number or by the words; 0 for none."""
    if n := chosen(answer, count):
        return n
    plain = names.plain(answer)
    fits = [i for i, name in enumerate(called or [], 1) if plain and (plain in names.plain(name) or names.plain(name) in plain)]
    return fits[0] if len(fits) == 1 else 0
