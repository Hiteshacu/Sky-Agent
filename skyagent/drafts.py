"""Working on a draft that is open: its lines, the people in them, closing or discarding it, taking back what I did.

It works on what the window shows: boxes that are called To, Cc, Subject..., the people in them, and buttons that say
what they do. So it is not tied to one mail program. A person is never made up: an address comes from the
suggestions of the address book or from the user.
"""

from __future__ import annotations

import json
import re
import time
from typing import TYPE_CHECKING, Any

from . import inputs, instant, letters, names, product, safety, screen, sense, skills
from .fields import Added, Typed, boxes, chosen, page_identity, same_box, words_in
from .safety import Declined, Level, Risk, Unverified
from .winapi import Rect
from .writing import _choice

if TYPE_CHECKING:
    from typing import Any as _Base  # the agent, whose methods are used here

    from .inputs import Control
else:
    _Base = object

_KEEPS = re.compile(r"\b(?:save|keep)\b.*\bclose\b|\bclose\b.*\b(?:save|keep)\b", re.IGNORECASE)
_THROWS = re.compile(r"^(?:discard|delete|throw away)\b(?: (?:this |the )?(?:draft|message|email|mail))?(?!.*\b(?:chat|conversation|account)\b)", re.IGNORECASE)
_TAKES_OUT = re.compile(r"\b(?:remove|delete|close)\b|^[×✕x]$", re.IGNORECASE)
_WRITE = re.compile(r"\W*(?:(?:please|okay|ok|now|and|just|so)\W+)*(?:type|write|put|enter|add)\s+(.+)", re.IGNORECASE)
_NEW_MAIL = re.compile(r"(?:compose|new (?:e-?mail|message|mail)|write (?:an? )?(?:e-?mail|message))(?: \(.*\))?", re.IGNORECASE)
SURE_PERSON, RIVAL = 0.8, 0.07


def person_fit(said: str, row: str) -> float:
    """How well a suggestion ("Maple Leaf maple.leaf@example.com") fits a name as it was heard, also with initials
    and with a name that was heard in pieces ("maple le af")."""
    address = m[0] if (m := skills._ADDRESS.search(row)) else ""
    shown = " ".join(re.sub(r"[<>(),]", " ", row.replace(address, " ")).split())
    whole = names.plain(said).replace(" ", "")
    local = names.plain(address.split("@")[0]).replace(" ", "")
    points = [names.person_likeness(said, shown) if shown else 0.0]
    if whole:
        points += [names.likeness(whole, other) for other in (local, names.plain(shown).replace(" ", "")) if other]
    words, parts = names.plain(names.initials(said)).split(), names.plain(shown).split()
    if len(words) > 1 and len(parts) > 1 and names.likeness(words[0], parts[0]) >= 0.8:
        rest = "".join(words[1:])  # "Maple L", "Maple L F": letters of the other names, or their beginning
        if rest == "".join(p[0] for p in parts[1:]) or parts[1].startswith(rest) or rest == parts[1][0]:
            points.append(0.93)
    return max(points)


def saved_contact(name: str) -> str:
    """Only suggest explicit aliases in this user's local address book. Confirm before use."""
    try:
        book = json.loads((product.data_dir() / "contacts.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return ""
    if not isinstance(book, dict):
        return ""
    key = names.plain(name).replace(" ", "")
    hits = {v for k, v in book.items() if key and names.plain(k).replace(" ", "") == key
            and isinstance(v, str) and skills._ADDRESS.fullmatch(v) and letters.dictated_address(v) == v}
    return hits.pop() if len(hits) == 1 else ""


class Drafts(_Base):
    """Mixed into the agent."""

    _added: list[Added]
    _typed: Typed
    _draft_at: tuple[int, screen.Element, float] | None

    def _in_draft(self, observation: screen.Observation) -> screen.Element | None:
        """Something in the draft that is worked on: the box with the cursor, else the line I worked in last."""
        if observation.focused is not None and observation.focused.editable:
            return observation.focused
        last = self._draft_at
        return last[1] if last and last[0] == observation.window.hwnd and time.monotonic() - last[2] < 300 else observation.focused

    def _do_form(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """Fill ordinary text fields with the user's values. Never guess personal details."""
        start = context.observation
        identity = page_identity(start)
        if safety.runs_commands(start) or skills.address_lines(start):
            raise LookupError("Use the named field command for this window.")
        def available(o: screen.Observation) -> dict[str, screen.Element]:
            if page_identity(o) != identity or o.menu or control.has_messages:
                raise Unverified("The page or request changed. I stopped filling fields.")
            found = {}
            repeated = set()
            for e in boxes(o):
                key = names.plain(e.name)
                if not key or e.kind != "edit" or not e.editable:
                    continue
                if key in found:
                    repeated.add(key)
                found[key] = e
            return {key: e for key, e in found.items() if key not in repeated and not e.password
                    and not safety.is_search_field(e) and not safety.is_composer(e)
                    and not safety.terminal_input(e) and not safety.is_secret(e, o)
                    and not e.value and words_in(e, o) == ""}
        fields = available(start)
        supplied = {names.plain(k): v for k, v in args["values"].items()}
        if len(supplied) != len(args["values"]) or supplied.keys() - fields.keys():
            raise LookupError("I could not match every name to a unique, empty, non-sensitive field. I left the form alone.")
        wanted = list(supplied or fields)
        if not 1 <= len(wanted) <= 12:
            raise LookupError("Specify between one and twelve visible text fields, like “fill this form with City as Jaipur”.")
        count = 0
        for key in wanted:
            control.checkpoint()
            old = fields[key]
            value = supplied.get(key) or self._question(f"What should I put in “{old.name[:70]}”? Say skip to leave it empty.", words=True)
            if not supplied:
                if value.casefold() == "skip":
                    continue
                if instant.directed(value):
                    raise safety.Instead(value)
            now = self._observe()
            target = available(now).get(key)
            if not target or not same_box(target, old) or "\n" in value or "\r" in value:
                raise Unverified(f"I stopped after {count} fields because the next input changed.")
            if self.settings.ask_before_every_action:
                self._confirm(Risk(Level.ALLOW, f"Fill “{target.name}”?"))
            self._into(target, control)
            fresh = self._observe()
            field = available(fresh).get(key)
            if not field or not field.focused or not same_box(field, target):
                raise Unverified("I could not verify the focused field.")
            self._confirm(safety.for_typing(field, value, fresh))
            inputs.type_text(value, control, left=self._box_moved(field))
            def verified(o: screen.Observation) -> bool:
                return page_identity(o) == identity and any(same_box(e, field) and (e.value or words_in(e, o)) == value for e in boxes(o))
            if not self._until(verified, control, 1.5)[1]:
                raise Unverified(f"Check “{field.name}”. I could not verify it and stopped before the next field.")
            count += 1
        return f"verified {count} field(s) and left the form unsubmitted"

    # ------------------------------------------------------------- the people

    def _do_compose(self, args: dict[str, Any], context: Any, control: Control) -> str:
        def ready(o: screen.Observation) -> bool:
            return bool(self._address_line("To", o))

        seen: screen.Observation = context.observation
        new = next((e for e in seen.elements if e.kind in ("button", "link", "splitbutton", "custom", "group") and _NEW_MAIL.fullmatch(" ".join(e.name.split()))), None) if not self._draft_is_empty(seen) else None
        if new is not None:  # the mail program is open already: its own button, as a person would do it
            drafts = sum(e.editable and bool(skills._SUBJECT.search(e.name)) for e in seen.elements)
            inputs.click(*new.center, control)
            seen, _ = self._until(lambda o: sum(e.editable and bool(skills._SUBJECT.search(e.name)) for e in o.elements) > drafts and ready(o), control, 5, "Opening a new email…")
            self._draft_at = None
        if not ready(seen):
            service = self.settings.mail_service
            self._opened = self._open_page(skills.COMPOSE.get(service, skills.COMPOSE["gmail"]), None, control).hwnd or 0
            self._expected = self._opened
            seen, opened = self._until(lambda o: (not self._opened or o.window.hwnd == self._opened) and ready(o),
                                       control, 15, "Waiting for the email draft…")
            if not opened:
                raise LookupError("I could not verify an open email draft. Check sign-in and the To and Subject fields.")
            self._expected = seen.window.hwnd
        context.observation = seen
        if not args.get("to"):
            return self._do_focus_field({"name": "To"}, context, control)
        if skills.panel(seen) and not seen.focused:
            raise LookupError("Several drafts are open. Select the one you want.")
        self._do_add_person({"line": "To", "name": args["to"]}, context, control)
        return "verified the recipient in To and left the draft unsent"

    def _new_mail_here(self, control: Control) -> bool:
        """The mail program is in front and no email is open in it: its own button opens a new one, and nothing is loaded anew."""
        try:
            now: screen.Observation = self._observe()
        except (OSError, RuntimeError):
            return False
        if any(e.editable and skills._SUBJECT.search(e.name) for e in now.elements):
            return self._draft_is_empty(now)
        new = next((e for e in now.elements if e.kind in ("button", "link", "splitbutton", "custom", "group") and _NEW_MAIL.fullmatch(" ".join(e.name.split()))), None)
        if new is None:
            return False
        inputs.click(*new.center, control)
        self._draft_at = None
        self._opened = self._expected = now.window.hwnd
        return bool(self._until(lambda o: any(e.editable and skills._SUBJECT.search(e.name) for e in o.elements), control, 5)[1])

    def _draft_is_empty(self, o: screen.Observation) -> bool:
        """Is there a new email already that nothing was written into?"""
        subject = next((e for e in o.elements if e.editable and skills._SUBJECT.search(e.name)), None)
        if subject is None or (words_in(subject, o) or "").strip():
            return False
        lines = skills.address_lines(o, self._in_draft(o))
        return bool(lines) and not any(any(skills.people_in(line, o, {})) for _, line in lines)

    def _do_draft_second(self, args: dict[str, Any], context: Any, control: Control) -> str:
        if not self._address_line("To", context.observation):
            raise LookupError("I need an open email draft to identify the second field.")
        return self._do_focus_field({"name": "Subject"}, context, control)

    def _address_line(self, name: str, observation: screen.Observation) -> str:
        """"To", "Cc" or "Bcc" if this is what the name means in the draft that is open."""
        what = {"to": "To", "cc": "Cc", "bcc": "Bcc"}.get(names.plain(name).removesuffix(" recipients"), "To" if skills._TO.search(name) else "")
        subject = any(e.editable and skills._SUBJECT.search(e.name) for e in observation.elements)
        if what == "To" and subject and self._closed_line(observation) is not None:
            return what
        return what if subject and any(w == what for w, _ in skills.address_lines(observation, self._in_draft(observation))) else ""

    def _closed_line(self, o: screen.Observation) -> Rect | None:
        """Mail programs close the address line when one leaves it: then there is only "Recipients", or the people, just above the subject. A click opens it."""
        anchor = self._in_draft(o)
        area = skills.panel(o, anchor)
        subjects = [e for e in o.elements if e.editable and skills._SUBJECT.search(e.name) and (area is None or area.contains(*e.center))]
        if len(subjects) != 1 or any(w == "To" for w, _ in skills.address_lines(o, anchor)):
            return None
        s = subjects[0].rect
        above = [(r, t) for r, t in [*((e.rect, e.name) for e in o.elements if not e.editable), *o.texts]
                 if s.top - 80 < r.center[1] < s.top and s.left - 60 < r.center[0] < s.right + 20 and r.height < 60 and (skills._TO.search(t.strip()) or skills._ADDRESS.search(t))]
        return max(above, key=lambda a: (bool(skills._TO.search(a[1].strip())), a[0].center[1]))[0] if above else None

    def _open_line(self, control: Control) -> None:
        now = self._observe()
        if (closed := self._closed_line(now)) is not None:
            inputs.click(*closed.center, control)
            self._until(lambda o: any(w == "To" for w, _ in skills.address_lines(o, self._in_draft(o))), control, 1.5)

    def _line_with_cursor(self, observation: screen.Observation) -> str:
        """The address line the cursor is in; "" if it is somewhere else."""
        f = observation.focused
        if f is None or not any(e.editable and skills._SUBJECT.search(e.name) for e in observation.elements):
            return ""
        return next((what for what, line in skills.address_lines(observation, f) if line.id == f.id), "")

    def _do_add_person(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """Put somebody into the To, Cc or Bcc line of the draft that is open."""
        what = str(args.get("line") or "To")
        if what == "To":
            self._open_line(control)
            context.observation = self._observe()
        anchor = self._in_draft(context.observation)

        def line(o: screen.Observation) -> screen.Element | None:
            return next((e for w, e in skills.address_lines(o, self._in_draft(o) or anchor) if w == what), None)

        done = []
        raw = str(args.get("name") or "").strip(" .")
        if letters.dictated_address(raw) is not None and not re.search(r"@[\w.-]+(?:,|\s+and\s+)", raw, re.IGNORECASE):
            people = [raw]  # a spelling with pauses may contain commas
        else:
            people = re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+(?=[\w.+-]+@)", raw)
        for person in people:
            if person:
                done.append(self._recipient(person, line, control))
        return f"put {' and '.join(done)} into the {what} line"

    def _recipient(self, to: str, pick: Any, control: Control) -> str:
        """An address is typed as it is; a name is chosen from the suggestions of the address book, never made up."""
        others = self._other_names(to)  # as the other recogniser wrote the name
        for attempt in range(6):
            directed = instant.directed(to)
            if directed and directed.args.get("field") in ("To", "Cc", "Bcc"):
                to = str(directed.args["text"])
            elif attempt and directed:
                raise safety.Instead(to)
            candidate = letters.dictated_address(to)
            if candidate is None:
                candidate = saved_contact(to) or None
            if candidate is not None:
                if not candidate:
                    to = self._question("I couldn’t verify one address. Please say or type a single email address.")
                    if letters.dictated_address(to) is None and instant.parse(to):
                        raise safety.Instead(to)
                    continue
                # It is written into the draft without a question: that sends nothing, the user sees it, and before sending the address is named again.
                to = self._as_shown(candidate)
            now, line = self._until(pick, control, 1.5 if attempt else 6)
            if line is None:
                raise LookupError("I cannot find the “To” field")
            hwnd = now.window.hwnd
            self._draft_at = (hwnd, line, time.monotonic())
            known = {a.shown: a.address for a in self._added if a.window == hwnd}
            before, _ = skills.people_in(line, now, known)
            to = letters.address(to)
            if there := [p for p in before if "@" in to and to.lower() in skills._ADDRESS.findall(p.lower())]:
                return there[0]
            if (words_in(line, now) or "").strip():
                raise LookupError("something is half typed in that line already, so I left it")
            query = to if "@" in to or len(names.plain(to).split(" ")[0]) < 3 else to.split()[0]
            line = self._into(line, control)
            self._confirm(safety.for_typing(line, query, now))
            inputs.type_text(query, control, left=self._box_moved(line))
            if "@" in to:
                inputs.press("tab", control)
                shown = self._arrived(pick, before, known, to, control)
                self._added = [*self._added[-19:], Added(hwnd, shown or to, to)]
                return to
            page = skills._page(now)

            def suggestions(o: screen.Observation, page: Any = page) -> list[screen.Element]:
                return [e for e in o.elements if e.kind in ("listitem", "menuitem", "dataitem") and skills._in(e.rect, page) and skills._ADDRESS.search(e.name)]

            _, rows = self._until(suggestions, control, 3)
            row = self._who(to, rows or [])
            if isinstance(row, screen.Element) and (found := skills._ADDRESS.search(row.name)):
                self.host.point(*row.center)
                inputs.click(*row.center, control)
                shown = self._arrived(pick, before, known, found[0], control)
                self._added = [*self._added[-19:], Added(hwnd, shown or " ".join(row.name.split()), found[0])]
                named = " ".join(row.name.replace(found[0], " ").replace("<", " ").replace(">", " ").split())
                return f"{named} <{found[0]}>" if named else found[0]
            fresh = self._observe()
            if (fresh.window.hwnd != hwnd or fresh.focused is None or not same_box(fresh.focused, line)
                    or (words_in(fresh.focused, fresh) or "").strip().casefold() != query.casefold()):
                raise Unverified("The recipient field changed. Check it before trying again.")
            inputs.press("backspace", control, len(query))  # only what I typed: other people in the line stay
            if row is None and others:
                to = others.pop(0)
                continue
            if isinstance(row, list) and row:
                listed = [" ".join(e.name.split())[:70] for e in row]
                answer = self._question("Which one?\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(listed, 1)) + "\nSay the number.", of_these=True)
                n = chosen(answer, len(listed)) or _choice(answer, len(listed), listed)
                to = m[0] if n and (m := skills._ADDRESS.search(listed[n - 1])) else answer
            else:
                to = self._question(f"I find no address for “{to}”. What is the email address?")
                if letters.dictated_address(to) is None and instant.parse(to):
                    raise safety.Instead(to)
        raise Declined("I could not find an address, so nobody was added. The email is still a draft.", final=True)

    def _as_shown(self, address: str) -> str:
        """The address as it stands in this window, if one there sounds just like the one that was heard: "mapel@…" is "maple@…". Another number is another person."""
        try:
            now = self._observe()
        except (OSError, RuntimeError):
            return address
        name, _, host = address.partition("@")
        shown = {a.lower() for text in (now.window.title, *(e.name for e in now.elements), *(t for _, t in now.texts)) for a in skills._ADDRESS.findall(text or "")}
        shown |= {a.address.lower() for a in self._added}
        if not self._spoken or address in shown:
            return address
        near = [a for a in shown if a.endswith("@" + host) and re.sub(r"\D", "", a) == re.sub(r"\D", "", address) and names.likeness(names.plain(a.split("@")[0]).replace(" ", ""), names.plain(name).replace(" ", "")) >= 0.86]
        return near[0] if len(near) == 1 else address

    def _other_names(self, said: str) -> list[str]:
        """The name in what the other recogniser wrote: "Please write Maple Leaf" also names somebody."""
        result: list[str] = []
        for text in self.also_heard:
            commands = instant.parse(text) or []
            written = [str(c.args.get("text") or c.args.get("to") or "") for c in commands if c.action in ("type", "type_in", "email", "compose")]
            m = _WRITE.match(text)
            result += written or ([m[1]] if m else [text] if not commands and len(text.split()) <= 4 else [])
        return [n for n in dict.fromkeys(r.strip(" .,!?") for r in result) if n and names.plain(n) != names.plain(said) and len(n.split()) <= 5]

    def _who(self, said: str, rows: list[screen.Element]) -> screen.Element | list[screen.Element] | None:
        """The suggestion that is meant, those that fit equally well, or None."""
        by_address: dict[str, screen.Element] = {}
        for e in rows:
            if m := skills._ADDRESS.search(e.name):
                by_address.setdefault(m[0].lower(), e)
        heard = [said, *self._other_names(said)]
        scored = sorted(((max(person_fit(h, e.name) for h in heard), -i, e) for i, e in enumerate(by_address.values())), key=lambda s: s[:2], reverse=True)
        good = [(p, e) for p, _, e in scored if p >= SURE_PERSON]
        if not good:
            return [e for p, _, e in scored if p >= 0.5][:6] or None
        rivals = [e for p, e in good if good[0][0] - p < RIVAL]
        return rivals[0] if len(rivals) == 1 else rivals[:6]

    def _arrived(self, pick: Any, before: list[str], known: dict[str, str], address: str, control: Control) -> str:
        """What the line shows for the new person; "" if it says nothing about it."""
        def new(o: screen.Observation) -> str:
            line = pick(o)
            if line is None:
                return ""
            people, _ = skills.people_in(line, o, known)
            return next((p for p in people if p not in before and address.lower() in skills._ADDRESS.findall(p.lower())), "")

        confirmed = self._until(new, control, 1.5)[1]
        if not confirmed:
            raise Unverified("I could not verify the new address in the draft. Please check the recipients.")
        return str(confirmed)

    def _take_out(self, added: Added, pick: Any, control: Control) -> None:
        """Remove one person I added; everybody else has to stay."""
        now = self._observe()
        line = pick(now)
        chips = [] if line is None else [e for e in now.elements if not e.editable and e.name and abs(e.center[1] - line.center[1]) < 40 and (added.address.lower() in e.name.lower() or names.plain(e.name) == names.plain(added.shown))]
        if not chips:
            raise LookupError(f"I do not see {added.address} in the draft any more")
        self._draft_at = (added.window, line, time.monotonic())
        chip = max(chips, key=lambda e: e.rect.width)
        known = {a.shown: a.address for a in self._added if a.window == added.window}
        others = [p for p in skills.people_in(line, now, known)[0] if added.address.lower() not in p.lower()]
        button = next((e for e in now.elements if e.kind == "button" and _TAKES_OUT.search(e.name) and chip.rect.contains(*e.center)), None)
        x, y = (button or chip).center
        self.host.point(x, y)
        inputs.click(x, y, control)
        if button is None:
            control.sleep(0.2)
            inputs.press("backspace", control)

        def gone(o: screen.Observation) -> bool:
            here = pick(o)
            return here is not None and not any(added.address.lower() in p.lower() for p in skills.people_in(here, o, known)[0]) and not any(names.plain(e.name) == names.plain(added.shown) and e.kind != "document" for e in o.elements)

        seen, away = self._until(gone, control, 2)
        here = pick(seen)
        if not away or here is None or [p for p in skills.people_in(here, seen, known)[0] if p in others] != others:
            raise Unverified(f"I tried to take out {added.address}, but the line does not look as it should. Please check it")
        self._added.remove(added)

    def _do_remove_person(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Remove Maple from the recipients": one person who was named; everybody else stays."""
        said, what = str(args.get("name") or ""), str(args.get("line") or "To")
        if what == "To":
            self._open_line(control)
            context.observation = self._observe()
        observation, anchor = context.observation, self._in_draft(context.observation)

        def line(o: screen.Observation) -> screen.Element | None:
            return next((e for w, e in skills.address_lines(o, self._in_draft(o) or anchor) if w == what), None)

        element = line(observation)
        if element is None:
            raise LookupError(f"I see no {what} line of an open email here")
        hwnd = observation.window.hwnd
        known = {a.shown: a.address for a in self._added if a.window == hwnd}
        heard = letters.address(said)
        people = [p for p in skills.people_in(element, observation, known)[0] if skills._ADDRESS.search(p)]
        also = [str(c.args["name"]) for t in self.also_heard for c in instant.parse(t) or () if c.action == "remove_person"]
        good = [p for p in people if heard.lower() in p.lower() or person_fit(said, p) >= SURE_PERSON] or [p for p in people if any(person_fit(a, p) >= SURE_PERSON for a in also)]
        if len(good) != 1:
            raise LookupError(f"I see {'several people' if good else 'nobody'} called “{said}” in the {what} line")
        address = skills._ADDRESS.findall(good[0])[0]
        added = next((a for a in self._added if a.window == hwnd and a.address.lower() == address.lower()), None)
        if added is None:
            added = Added(hwnd, good[0].split(" <")[0], address)
            self._added = [*self._added[-19:], added]
        self._take_out(added, line, control)
        return f"took {address} out of the {what} line"

    # -------------------------------------------------------------- the boxes

    def _do_clear_field(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Delete everything you wrote in the To field", "clear the subject"."""
        name, mine = str(args.get("field") or ""), bool(args.get("mine"))
        observation = context.observation
        if what := self._address_line(name, observation):
            anchor = self._in_draft(observation)

            def line(o: screen.Observation) -> screen.Element | None:
                return next((e for w, e in skills.address_lines(o, self._in_draft(o) or anchor) if w == what), None)

            element = line(observation)
            assert element is not None
            known = {a.shown: a.address for a in self._added if a.window == observation.window.hwnd}
            people, _ = skills.people_in(element, observation, known)
            own = [a for a in self._added if a.window == observation.window.hwnd and any(a.address.lower() in p.lower() for p in people)]
            typed = (words_in(element, observation) or "").strip()
            if typed and self._my_part(element, typed) == typed:
                self._empty_box(element, typed, control)
            elif typed and not own:
                raise LookupError(f"“{typed[:50]}” in the {what} line is not from me, so I left it")
            elif not own:
                raise LookupError(f"I put nobody into the {what} line, so I left it as it is" if people else f"the {what} line is empty already")
            for added in list(own):
                self._take_out(added, line, control)
            stay = len(people) - len(own)
            return f"removed what I put into the {what} line" + (f"; {stay} other{'s' if stay > 1 else ''} stay{'s' if stay == 1 else ''}" if stay > 0 else "")
        element = self._find_or_scroll({"name": name}, context, control, fields=True)
        return str(self._clear_box(element, words_in(element, context.observation), {"mine": mine}, context.observation, control))

    def _do_focus_field(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Go back to the To section": put the cursor there."""
        name = str(args.get("name") or "")
        try:
            element = self._find_or_scroll({"name": name}, context, control, fields=True)
        except LookupError:
            found = max(((sense.fit(name, sense.Thing(link.name, "control")), -i, link) for i, (_, link) in enumerate(screen.out_of_view(context.observation.window.hwnd))), key=lambda f: f[:2], default=None)
            if found is None or found[0] < sense.SURE or screen.bring_into_view(found[2]) is None:
                raise
            return f"scrolled to “{found[2].name[:50]}”"
        element = self._into(element, control)
        self._typed = Typed("", time.monotonic(), context.observation.window.hwnd, element)
        return f"the cursor is in “{element.name[:50]}”"

    def _do_take_back(self, _: dict[str, Any], context: Any, control: Control) -> str:
        """"Undo what you did": the last thing I typed or added here, else the program's own undo."""
        hwnd = context.observation.window.hwnd
        typed = next((m for m in reversed(self._mine) if m.window == hwnd), None)
        added = next((a for a in reversed(self._added) if a.window == hwnd), None)
        if self._sent is not None and self._sent.window == hwnd and self._sent.at > max(typed.at if typed else 0, added.at if added else 0):
            return str(self._do_delete_message({}, context, control))
        if added and (typed is None or added.at > typed.at):
            what = next((w for w, _ in skills.address_lines(context.observation, self._in_draft(context.observation)) if self._holds(added, w, context.observation)), "To")

            def line(o: screen.Observation) -> screen.Element | None:
                return next((e for w, e in skills.address_lines(o, self._in_draft(o)) if w == what), None)

            self._take_out(added, line, control)
            return f"took {added.address} out again"
        if typed and typed.box is not None:
            found = [e for e in boxes(context.observation) if same_box(e, typed.box)]
            words = words_in(found[0], context.observation) if len(found) == 1 else None
            if words and words.strip():
                return str(self._clear_box(found[0], words, {"mine": True}, context.observation, control))
        inputs.press("ctrl+z", control)
        return "pressed undo once"

    def _holds(self, added: Added, what: str, observation: screen.Observation) -> bool:
        line = next((e for w, e in skills.address_lines(observation, self._in_draft(observation)) if w == what), None)
        return line is not None and any(added.address.lower() in p.lower() for p in skills.people_in(line, observation, {added.shown: added.address})[0])

    # --------------------------------------------------------- the whole draft

    def _do_cancel_draft(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """"Cancel the email": close it and keep the draft, or discard it. Which one is asked, never guessed."""
        observation = context.observation

        def drafts(o: screen.Observation) -> list[screen.Element]:
            return [e for e in o.elements if e.editable and skills._SUBJECT.search(e.name)]

        verb = str(args.get("verb") or "cancel").lower()
        open_now = drafts(observation)
        if not open_now:
            if verb == "close" and args.get("app"):
                return str(self._do_close_app({"name": args["app"]}, None, control))
            box, words = self._unsent(observation)
            if box is not None and safety.is_composer(box) and (words or "").strip():
                return str(self._do_clear_draft({"ask": verb != "discard"}, context, control))
            raise LookupError("I see no draft here that could be cancelled")
        anchor = observation.focused if observation.focused in open_now or len(open_now) == 1 else None
        if len(open_now) > 1 and (observation.focused is None or not observation.focused.editable):
            anchor = self._which(open_now[:9], "email", observation, f"There are {len(open_now)} drafts open. Which one? Say its number.")
        anchor = anchor or observation.focused or open_now[0]
        n = 2 if verb in ("discard", "throw away", "delete") else 0
        if not n and verb == "close" and self._draft_button(_KEEPS, observation, anchor) is not None:
            n = 1  # nothing is lost
        if not n:
            answer = self.host.ask("What shall I do with this email?\n1. Close it and keep the draft\n2. Discard it") or ""
            n = _choice(answer, 2, ["close it and keep the draft", "discard it"]) or (1 if re.search(r"\b(?:keep|close|save)\b", answer, re.IGNORECASE) else 0)
            if not n:
                raise Declined("The email is still open.", final=True)
            self._ensure_target()
            observation = self._observe()
        button = self._draft_button(_KEEPS if n == 1 else _THROWS, observation, anchor)
        if button is None:
            raise LookupError("I see no button here that closes the email and keeps it. It is unchanged" if n == 1 else "I see no button here that discards the email. It is unchanged")
        if n == 2:
            now = self._approved(Risk(Level.ALLOW, "discards this email for good"), observation.window.hwnd, anchor, sends=False) or observation
            button = self._still_there(button, now)
        count = len(drafts(self._observe()))
        self.host.point(*button.center)
        x, y = button.center
        inputs.click(x, y, control)
        if not self._until(lambda o: len(drafts(o)) < count, control, 4)[1]:
            raise Unverified("I pressed the button, but the email is still open. Please check")
        self._added = [a for a in self._added if a.window != observation.window.hwnd]
        return "closed the email; it is kept as a draft" if n == 1 else "discarded the email"

    @staticmethod
    def _draft_button(pattern: re.Pattern[str], observation: screen.Observation, anchor: screen.Element) -> screen.Element | None:
        area = skills.panel(observation, anchor)
        found = [e for e in observation.elements if e.kind in ("button", "splitbutton") and pattern.search(e.name) and (area is None or area.contains(*e.center))]
        return min(found, key=lambda e: abs(e.center[0] - anchor.center[0]) + abs(e.center[1] - anchor.center[1]), default=None)


