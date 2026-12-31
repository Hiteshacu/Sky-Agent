"""What the review of the second recording asked for: which browser profile, people in an email, deleting only what was
meant, proof before "sent" or "closed", one new tab, menus, and a microphone that no error can switch off."""

from __future__ import annotations

import dataclasses
import unittest
from typing import Any
from unittest import mock

from skyagent import agent as agent_module
from skyagent import (
    apps,
    browsers,
    drafts,
    fields,
    instant,
    names,
    sense,
    skills,
    voice,
    winapi,
    wishes,
)
from skyagent.config import Settings
from skyagent.names import Place
from skyagent.safety import Declined, Instead, Unverified
from skyagent.screen import Element
from skyagent.sense import World
from skyagent.winapi import Rect
from tests.test_offline import observation
from tests.test_v9 import FakeScreen, Played, element

PEOPLE = (Place("Maple", "profile", "Profile 1", "chrome", ("Maple Leaf", "maple@example.com")),
          Place("Cedar", "profile", "Default", "chrome", ("Cedar Tree", "cedar@example.com")),
          Place("Work", "profile", "Profile 3", "chrome", ("Maple Work", "work@example.com")))  # fmt: skip


def parsed(text: str) -> list[tuple[str, dict[str, Any]]]:
    return [(c.action, c.args) for c in instant.parse(text) or []]


class Grammar(unittest.TestCase):
    def test_delete_keeps_its_scope(self) -> None:
        for text, expected in {
            "delete": ("delete_what", {}), "remove it": ("delete_what", {}), "can delete the message": ("delete_message", {}),
            "delete the message for me": ("delete_message", {"scope": "me"}), "please delete it for everyone": ("delete_message", {"scope": "everyone"}),
            "Or go back, delete everything.": ("clear_draft", {"ask": True, "mine": True}), "remove what you typed": ("clear_draft", {"mine": True}),
            "Delete everything that you have written in the two sections.": ("clear_field", {"field": "To", "mine": True}),
            "clear the subject": ("clear_field", {"field": "Subject", "mine": False}),
        }.items():  # fmt: skip
            self.assertEqual(parsed(text), [expected], text)

    def test_a_chat_is_no_message(self) -> None:
        for text in ("delete this chat", "delete the conversation", "delete my account", "remove this contact"):
            self.assertFalse({a for a, _ in parsed(text)} & {"delete_message", "delete_what", "clear_draft", "clear_field"}, text)
            meant = sense.read([text], World()).text
            self.assertFalse({a for a, _ in parsed(meant)} & {"delete_message", "delete_what", "clear_draft"}, meant)

    def test_email_lines(self) -> None:
        for text, expected in {
            "In the two section, please write maple leaf": ("type_in", {"text": "maple leaf", "field": "To"}),
            "Okay in the subject please write it": ("type_in", {"text": "it", "field": "Subject"}),
            "Go back to the two section of the email.": ("focus_field", {"name": "To"}),
            "Okay, just cancel the email.": ("cancel_draft", {"verb": "cancel", "app": ""}),
            "So this is a new agent that works well. Please write it there.": ("type", {"text": "this is a new agent that works well"}),
            "Send.": ("send", {}), "send the email": ("send", {}), "please send it": ("send", {}),
        }.items():  # fmt: skip
            self.assertEqual(parsed(text), [expected], text)

    def test_one_tab(self) -> None:
        for text in ("Okay in the new tab, please open WhatsApp.", "open WhatsApp in a new tab", "open a new tab and open WhatsApp"):
            self.assertEqual(parsed(text), [("open_tab", {"name": "WhatsApp"})], text)
        self.assertEqual(parsed("open a new tab"), [("press", {"keys": "ctrl+t"})])

    def test_pointing_and_formatting(self) -> None:
        self.assertEqual(parsed("do it"), [("do_shown", {})])
        self.assertEqual(parsed("click a bit lower"), [("nudge", {"side": "down", "little": True})])
        self.assertEqual(parsed("make it a heading"), [("format", {"how": "heading 1"})])
        self.assertEqual(parsed("double line spacing"), [("format", {"how": "double spacing"})])


class Menus(unittest.TestCase):
    def test_a_question_is_no_click(self) -> None:
        world = sense.World([sense.Thing("Compose", "control")])
        for text in ("where is compose", "show me where the compose button is", "point at compose"):
            self.assertEqual(parsed(sense.read([text], world).text), [("show_where", {"name": "Compose"})], text)

    def test_nothing_else_is_opened_for_a_menu_entry(self) -> None:
        world = World(menu=("New File", "Open File...", "Open Recent", "Close Window"))
        for heard in (["Then open recent"], ["Then open resent"], ["open recent"]):
            self.assertEqual(sense.read(heard, world).text, 'click "Open Recent"', heard)

    def test_without_a_menu_it_is_asked(self) -> None:
        self.assertFalse(sense.read(["open resent"], World()).sure)


class Profiles(Played):
    def setUp(self) -> None:
        super().setUp()
        self.opened: list[tuple[str, str]] = []
        self.everyone = list(PEOPLE)
        for target, name, does in (
            (names, "profiles", lambda b: self.everyone if b == "chrome" else []),
            (apps, "open_place", lambda p, *_: self.opened.append((p.browser, p.target)) or apps.OpenResult(f"Opened {p.title}.", 77)),
            (apps, "open_app", lambda i, n, *_: self.opened.append((n, "")) or apps.OpenResult("Opened.", 77)),
            (apps, "set_preferred_browser", lambda *_: None), (winapi, "window_open", lambda h: True),
        ):  # fmt: skip
            patch = mock.patch.object(target, name, side_effect=does)
            patch.start()
            self.addCleanup(patch.stop)
        self.agent._is_locked = lambda hwnd: False  # type: ignore[method-assign]
        self.agent.settings.browser_profile = "ask"

    def test_nobody_is_asked_unless_they_wished_it(self) -> None:
        self.agent.settings.browser_profile = Settings().browser_profile
        self.assertTrue(self.do("will you please open Google Chrome").success)
        self.assertEqual((self.asked, len(self.opened)), ([], 1))

    def test_asked_and_answered(self) -> None:
        for answer, folder in (("Cedar", "Default"), ("the second one", "Default"), ("open the third one", "Profile 3"), ("Maple", "Profile 1"), ("sedar", "Default")):
            self.opened.clear()
            self.assertTrue(self.do("Please open Chrome", answer).success, answer)
            self.assertEqual(self.opened, [("chrome", folder)], answer)
        self.assertIn("1. Maple", self.asked[0])

    def test_more_profiles_than_fit_can_be_named(self) -> None:
        self.everyone = [Place(f"{n} team", "profile", n, "chrome") for n in ("Alpha", "Bravo", "Delta", "Hotel", "India", "Kilo", "Lima", "Oscar", "Quebec", "Tango", "Victor", "Zulu")]
        self.assertTrue(self.do("open Chrome", "Victor team").success)
        self.assertIn("4 more", self.asked[0])
        self.assertFalse(self.do("open Chrome", "eleven", "cancel").success)  # no number eleven was shown
        self.assertEqual(self.opened, [("chrome", "Victor")])

    def test_no_answer_opens_nothing(self) -> None:
        for answers in (("cancel",), ("no",), ()):
            self.assertFalse(self.do("open Chrome", *answers).success)
        self.assertEqual(self.opened, [])

    def test_a_name_that_fits_two_is_asked_again(self) -> None:
        self.everyone = [Place("Asha", "profile", "P1", "chrome", ("Asha Rao",)), Place("Asha", "profile", "P2", "chrome", ("Asha Nair",))]
        self.assertTrue(self.do("open Chrome", "Asha", "2").success)
        self.assertEqual((self.opened, len(self.asked)), ([("chrome", "P2")], 2))

    def test_another_instruction_replaces_the_question(self) -> None:
        with mock.patch.object(self.agent, "_do_volume", return_value="louder", create=True) as volume:
            self.do("open Chrome", "volume up")
        self.assertEqual(self.opened, [])
        self.assertTrue(volume.called or "volumeup" in self.page.events, self.page.events)

    def test_named_in_one_go_and_settings(self) -> None:
        self.assertTrue(self.do("open Chrome with Cedar").success)
        self.agent.settings.browser_profile = "Work"
        self.assertTrue(self.do("open Chrome").success)
        self.assertEqual((self.opened, self.asked), ([("chrome", "Default"), ("chrome", "Profile 3")], []))

    def test_a_locked_profile_is_waited_for(self) -> None:
        states = [True, True, False]
        self.agent._is_locked = lambda hwnd: states.pop(0)  # type: ignore[method-assign]
        self.agent._opened = 77
        with mock.patch.object(agent_module.Control if hasattr(agent_module, "Control") else drafts.inputs.Control, "sleep"):
            self.assertIn("unlocked", self.agent._locked(drafts.inputs.Control()))
        with mock.patch.object(browsers, "UNLOCK_SECONDS", 0.0):
            self.agent._is_locked = lambda hwnd: True  # type: ignore[method-assign]
            with self.assertRaises(Unverified):
                self.agent._locked(drafts.inputs.Control())

    def test_pages_stay_with_the_chosen_profile(self) -> None:
        self.agent._chosen = browsers.Chosen(55, "chrome", "Profile 3")
        self.agent.host.own_window = lambda h: True  # type: ignore[method-assign]
        calls: list[Any] = []
        with mock.patch.object(apps, "open_url", side_effect=lambda url, browser=None, **k: calls.append((browser, k.get("profile"))) or apps.OpenResult("Opened.", 55)), mock.patch.object(winapi, "focus_window", return_value=True), mock.patch.object(winapi, "window_text", return_value="WhatsApp"):
            self.agent._do_open_tab({"name": "WhatsApp"}, None, drafts.inputs.Control())
        self.assertEqual(calls, [("chrome", "Profile 3")])  # one tab, once

    def test_an_empty_tab_is_the_new_tab(self) -> None:
        self.agent._chosen = browsers.Chosen(55, "chrome", "")
        self.agent.host.own_window = lambda h: True  # type: ignore[method-assign]
        titles = ["New Tab - Google Chrome"]
        with mock.patch.object(apps, "open_url", side_effect=AssertionError("a second tab")), mock.patch.object(winapi, "focus_window", return_value=True), mock.patch.object(winapi, "window_text", side_effect=lambda h: titles.pop(0) if titles else "WhatsApp"):
            self.agent._do_open_tab({"name": "WhatsApp"}, None, drafts.inputs.Control())
        self.assertTrue(self.page.address.endswith("https://web.whatsapp.com/"))
        self.assertIn("enter", self.page.events)


class MailScreen(FakeScreen):
    """An email that is being written: To with people in it, Subject, body, suggestions, and buttons."""

    BOOK = ("Maple Leaf maple.leaf@example.com", "Maple Lane lane@example.com", "Cedar Tree cedar@example.com")

    def __init__(self) -> None:
        super().__init__()
        self.title = "Compose Mail - Mail"
        self.places = {"To recipients": Rect(500, 200, 1100, 230), "Subject": Rect(500, 240, 1100, 270), "Message Body": Rect(500, 280, 1100, 700)}
        self.boxes = dict.fromkeys(self.places, "")
        self.people = ["Old Friend <friend@example.com>"]
        self.closed = self.how = ""
        self.confirms_sending = True

    def _chips(self) -> list[Element]:
        return [element(40 + i, "listitem", p, rect=Rect(520 + 130 * i, 202, 640 + 130 * i, 228)) for i, p in enumerate(self.people)]

    def _rows(self) -> list[Element]:
        said = self.boxes["To recipients"].lower()
        rows = [r for r in self.BOOK if said and any(w.startswith(said) for w in r.lower().split())]
        return [element(60 + i, "listitem", r, rect=Rect(500, 300 + 40 * i, 900, 335 + 40 * i)) for i, r in enumerate(rows)]

    def see(self, *_: Any, **__: Any) -> Any:
        elements = [element(100, "document", "Mail", rect=Rect(0, 80, 1400, 900))]
        if not self.closed:
            elements += [element(i, "combobox" if n.startswith("To") else "edit", n, rect=self.places[n], editable=True, focused=self.focus == n, value=t or None) for i, (n, t) in enumerate(self.boxes.items(), 1)]
            elements += [*self._chips(), *self._rows(), element(80, "button", "Send", rect=Rect(500, 720, 600, 750)), element(81, "button", "Save & close", rect=Rect(1050, 160, 1080, 180)), element(82, "button", "Discard draft", rect=Rect(1050, 720, 1080, 750))]
        seen = observation("chrome.exe", elements)
        seen.window = dataclasses.replace(seen.window, title=self.title)
        seen.window_rect = Rect(0, 0, 1400, 900)
        seen.texts = [(Rect(100, 800, 200, 820), "Message sent")] if self.closed == "sent" and self.confirms_sending else []
        seen.page_text = seen.texts[0][1] if seen.texts else ""
        seen.focused_text = self.boxes.get(self.focus)
        return seen

    def click(self, x: int, y: int, *_: Any, **__: Any) -> None:
        hit = next((e for e in self.see().elements[::-1] if e.kind != "document" and e.rect.contains(x, y)), None)
        self.events.append(f"click {hit.name if hit else 'nothing'}")
        if hit is None:
            return
        if hit.name in self.boxes:
            self.focus = hit.name
        elif hit.id in range(60, 70):
            name, address = hit.name.rsplit(" ", 1)
            self.people.append(f"{name} <{address}>")
            self.boxes["To recipients"] = ""
        elif hit.id in range(40, 60):
            self.focus = hit.name
        elif hit.name in ("Send", "Save & close", "Discard draft"):
            self.closed = {"Send": "sent", "Save & close": "kept", "Discard draft": "discarded"}[hit.name]

    def press(self, keys: str, *more: Any) -> None:
        self.events.append(keys)
        if keys == "ctrl+a":
            self.all = True
        elif keys == "backspace":
            if self.focus in self.people:
                self.people.remove(self.focus)
                self.focus = "To recipients"
            elif self.focus in self.boxes:
                n = int(more[1]) if len(more) > 1 else 1
                self.boxes[self.focus] = "" if getattr(self, "all", False) else self.boxes[self.focus][:-n]
            self.all = False
        elif keys in ("tab", "enter") and self.focus == "To recipients" and self.boxes[self.focus]:
            self.people.append(self.boxes[self.focus])
            self.boxes[self.focus] = ""


class MailBase(Played):
    def setUp(self) -> None:
        with mock.patch("tests.test_v9.FakeScreen", MailScreen):
            super().setUp()
        self.mail: MailScreen = self.page  # type: ignore[assignment]


class Mail(MailBase):
    def test_a_person_is_added_and_the_others_stay(self) -> None:
        for said in ("in the two section, please write cedar tree", "in the To field write cedar tree"):
            self.mail.people = ["Old Friend <friend@example.com>"]
            result = self.do(said)
            self.assertTrue(result.success, result)
            self.assertEqual(self.mail.people, ["Old Friend <friend@example.com>", "Cedar Tree <cedar@example.com>"])
        self.assertFalse({"enter", "ctrl+a"} & set(self.mail.events))

    def test_initials_and_pieces(self) -> None:
        for said in ("maple l e a f", "maple le af", "maple leaf"):
            self.assertGreaterEqual(drafts.person_fit(said, MailScreen.BOOK[0]), 0.8, said)
        self.assertLess(drafts.person_fit("cedar", MailScreen.BOOK[0]), 0.8)

    def test_the_other_recogniser_may_know_the_name(self) -> None:
        self.agent.also_heard = ("Please write Cedar Tree.",)
        self.assertTrue(self.do("in the To field write shidatri").success)
        self.assertEqual(self.mail.people[-1], "Cedar Tree <cedar@example.com>")
        self.assertEqual(self.asked, [])

    def test_the_lines_are_known_by_their_short_names(self) -> None:
        meant = self.agent.heard(["In the two section, please write cedar tree."])
        self.assertTrue(meant.sure, meant)

    def test_two_that_fit_are_asked_about(self) -> None:
        self.assertTrue(self.do("in the To field write maple", "2").success)
        self.assertIn("Which one", self.asked[0])
        self.assertEqual(len(self.mail.people), 2)

    def test_an_unknown_person_is_never_made_up(self) -> None:
        result = self.do("in the To field write zebra", "cancel")
        self.assertFalse(result.success, result)
        self.assertEqual((self.mail.people, self.mail.boxes["To recipients"]), (["Old Friend <friend@example.com>"], ""))

    def test_only_mine_is_taken_out(self) -> None:
        self.do("in the To field write cedar tree")
        result = self.do("Delete everything that you have written in the two sections.")
        self.assertTrue(result.success, result)
        self.assertEqual(self.mail.people, ["Old Friend <friend@example.com>"])
        self.assertFalse(self.do("clear the To field").success)  # the rest is not mine
        self.assertEqual(self.mail.people, ["Old Friend <friend@example.com>"])

    def test_subject_without_words_is_asked(self) -> None:
        self.assertTrue(self.do("Okay in the subject please write it", "the new agent").success)
        self.assertIn("What shall I write", self.asked[0])
        self.assertEqual(self.mail.boxes["Subject"], "the new agent")

    def test_undo_takes_back_the_last_change(self) -> None:
        self.do("in the To field write cedar tree")
        self.do("in the subject write hello there")
        self.assertTrue(self.do("undo what you did").success)
        self.assertEqual((self.mail.boxes["Subject"], len(self.mail.people)), ("", 2))
        self.assertTrue(self.do("undo what you did").success)
        self.assertEqual(self.mail.people, ["Old Friend <friend@example.com>"])

    def test_cancel_asks_what_to_do(self) -> None:
        self.assertFalse(self.do("cancel the email", "never mind").success)
        self.assertEqual(self.mail.closed, "")
        self.assertTrue(self.do("cancel the email", "one").success)
        self.assertEqual(self.mail.closed, "kept")

    def test_discarding_needs_allow(self) -> None:
        self.host.approve = False
        self.assertFalse(self.do("discard the email").success)
        self.assertEqual(self.mail.closed, "")
        self.host.approve = True
        self.assertTrue(self.do("discard the email").success)
        self.assertEqual(self.mail.closed, "discarded")

    def test_sending_shows_everybody_and_needs_proof(self) -> None:
        self.mail.boxes["Subject"] = "hello"
        self.assertTrue(self.do("send").success)
        self.assertIn("friend@example.com", self.host.confirms[0][0])
        self.assertIn("hello", self.host.confirms[0][0])
        self.assertIn("From:", self.host.confirms[0][0])
        self.mail.closed, self.mail.confirms_sending = "", False
        self.assertFalse(self.do("send").success)

    def test_an_address_that_cannot_be_read_is_not_sent_to(self) -> None:
        self.mail.people = ["Somebody"]
        self.assertFalse(self.do("send the email").success)
        self.assertEqual((self.mail.closed, self.host.confirms), ("", []))


class Deleting(Played):
    def setUp(self) -> None:
        super().setUp()
        self.box = "Type a message to Maple Leaf"
        self.page.boxes[self.box], self.page.focus = "hello", self.box
        self.assertTrue(self.do("send this message").success)
        self.host.confirms.clear()

    def test_scope_is_kept(self) -> None:
        self.assertTrue(self.do("delete the message for everyone").success)
        self.assertIn("Delete for everyone", self.page.events)
        self.assertEqual(self.asked, [])

    def test_a_scope_that_is_missing_changes_nothing(self) -> None:
        original = self.page.click

        def click(x: int, y: int, *a: Any, **k: Any) -> None:
            original(x, y, *a, **k)
            self.page.menu = [e for e in self.page.menu if e.name != "Delete for everyone"]

        with mock.patch.object(agent_module.inputs, "click", side_effect=click):
            result = self.do("delete the message for everyone")
        self.assertFalse(result.success)
        self.assertEqual(self.page.sent, ["hello"])
        self.assertIn("not offered", result.summary)

    def test_two_of_the_same_are_asked_about(self) -> None:
        self.page.sent = ["hello", "how are you", "hello"]
        self.do("delete the message", "never mind")
        self.assertTrue(any("2 messages" in q for q in self.asked), self.asked)
        self.assertEqual(len(self.page.sent), 3)

    def test_another_chat_is_left_alone(self) -> None:
        other = "Type a message to Cedar Tree"
        self.page.boxes[other], self.page.places[other] = "", self.page.places[self.box]
        del self.page.boxes[self.box]
        self.assertFalse(self.do("delete the message").success)
        self.assertEqual((self.page.sent, self.host.confirms), (["hello"], []))

    def test_only_delete_is_asked_about(self) -> None:
        self.assertFalse(self.do("delete", "no").success)
        self.assertIn("What shall I delete", self.asked[0])
        self.assertEqual(self.page.sent, ["hello"])


class Proof(Played):
    def test_a_message_that_is_not_seen_is_not_called_sent(self) -> None:
        box = "Type a message to Maple Leaf"
        self.page.boxes[box], self.page.focus = "hello", box
        self.page.send = lambda: self.page.boxes.update({box: ""})  # type: ignore[method-assign]
        result = self.do("send this message")
        self.assertFalse(result.success)
        self.assertIsNone(self.agent._sent)

    def test_a_window_that_stays_is_not_called_closed(self) -> None:
        window = winapi.WindowInfo(5, "Paper - Editor", "X", "editor.exe", 1)
        for allowed, stays, blocked in ((False, True, False), (True, True, True), (True, True, False)):
            with mock.patch.object(winapi, "ask_to_close", return_value=allowed), mock.patch.object(winapi, "window_open", return_value=stays), mock.patch.object(winapi, "is_blocked", return_value=blocked), \
                    mock.patch.object(winapi, "window_text", return_value=window.title), mock.patch.object(agent_module.time, "monotonic", side_effect=iter(range(0, 1000, 2)).__next__), self.assertRaises(Unverified) as said:
                self.agent._close_window(window, drafts.inputs.Control())
            self.assertIn("still open", str(said.exception))

    def test_boxes_side_by_side_are_two(self) -> None:
        left = Element(1, "edit", "Message", Rect(0, 100, 400, 140), editable=True)
        self.assertFalse(fields.same_box(left, dataclasses.replace(left, id=2, rect=Rect(700, 100, 1100, 140))))
        self.assertTrue(fields.same_box(left, dataclasses.replace(left, id=2, rect=Rect(0, 110, 400, 160))))

    def test_attachments_and_drafts_side_by_side(self) -> None:
        two = observation("chrome.exe", [e for i, x in enumerate((0, 700)) for e in (
            element(10 * i + 1, "edit", "To recipients", rect=Rect(x, 200, x + 500, 230), editable=True, value=("a@example.com", "b@example.com")[i]), element(10 * i + 2, "edit", "Subject", rect=Rect(x, 240, x + 500, 270), editable=True))])
        self.assertEqual([skills.address_lines(two, two.elements[i])[0][1].value for i in (1, 3)], ["a@example.com", "b@example.com"])


class Icons(Played):
    def test_an_icon_on_the_desktop_is_opened(self) -> None:
        self.page.extra = [element(50, "listitem", "Holiday plan", rect=Rect(600, 300, 680, 380))]
        clicks: list[Any] = []
        with mock.patch.object(winapi, "is_desktop", return_value=True), mock.patch.object(agent_module.inputs, "click", side_effect=lambda *a, **k: clicks.append(k.get("count", 1))):
            self.do("click on Holiday plan")
        self.assertEqual(clicks, [2])

    def test_do_it_clicks_what_was_shown(self) -> None:
        self.page.extra = [element(50, "button", "Archive", rect=Rect(600, 300, 680, 330))]
        self.agent._show_where("where is Archive")
        self.assertTrue(self.do("do it").success)
        self.assertIn("click left", self.page.events)
        self.assertFalse(self.do("do it").success)  # only once


class Listening(unittest.TestCase):
    def test_an_error_never_ends_the_listening(self) -> None:
        def broken(*_: Any) -> str:
            raise RuntimeError("the screen cannot be read")

        self.assertEqual(voice._safely(broken, "go on", 1), "go on")

    def test_wishes_take_effect(self) -> None:
        settings = Settings()
        with mock.patch.object(names, "profiles", return_value=list(PEOPLE)), mock.patch.object(apps, "installed_browsers", return_value=["chrome"]):
            self.assertIn("Cedar", wishes.change("always open Chrome with the Cedar profile", settings) or "")
            self.assertEqual(settings.browser_profile, "Cedar")
            wishes.change("always ask which profile", settings)
        self.assertEqual(settings.browser_profile, "ask")
        wishes.change("use Outlook for email", settings)
        self.assertEqual(settings.mail_service, "outlook")
        for text in ("open Chrome", "always be kind", "use the second one"):
            self.assertIsNone(wishes.change(text, settings), text)

    def test_reasons_hold_no_words(self) -> None:
        for error in (Unverified("secret"), LookupError("secret"), Declined("secret", final=True), Instead("secret")):
            self.assertNotIn("secret", agent_module._reason(error))


