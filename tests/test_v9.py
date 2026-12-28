"""What the review of the first real recording asked for: typing that only types, approvals that hold for exactly
what was shown, a stop that stops everything, a private log, one entry for one thing, and a memory of the last tab."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import tests.test_offline as base
from server.pay import Razorpay
from server.store import Store
from skyagent import agent as agent_module
from skyagent import (
    aware,
    browse,
    config,
    fields,
    instant,
    modes,
    offline,
    safety,
    sense,
    skills,
    ui,
)
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.safety import Level
from skyagent.screen import Element, WebPage
from skyagent.sense import Thing, World
from skyagent.winapi import Rect
from tests.test_offline import observation

PAGE = Rect(0, 80, 1400, 900)


def element(id_: int, kind: str, name: str, *, rect: Rect | None = None, **more: Any) -> Element:
    return Element(id_, kind, name, rect or Rect(100, 100, 300, 130), **more)


class FakeScreen:
    """A small chat page that reacts to clicks and keys, so that whole jobs can be played through."""

    def __init__(self) -> None:
        self.events: list[str] = []
        self.focus, self.address = "", "web.example"
        self.boxes = {"Search or start a new chat": "", "Type a message to Maple Leaf": ""}
        self.sent: list[str] = []
        self.title = "(3) WhatsApp - Google Chrome"
        self.extra: list[Any] = []
        self.menu: list[Any] = []
        self.clears = True  # does Send empty the box?
        self.places = {"Search or start a new chat": Rect(20, 100, 380, 130), "Type a message to Maple Leaf": Rect(500, 840, 1200, 880)}

    def see(self, *_: Any, **__: Any) -> Any:
        elements = [element(100, "document", "WhatsApp", rect=PAGE), element(101, "edit", "Address and search bar", rect=Rect(200, 40, 900, 70), editable=True, focused=self.focus == "address", value=self.address)]
        for i, (name, text) in enumerate(self.boxes.items(), 1):
            elements.append(element(i, "edit", name, rect=self.places[name], editable=True, focused=self.focus == name, value=text or None))
        if self.boxes.get("Type a message to Maple Leaf"):
            elements.append(element(20, "button", "Send", rect=Rect(1210, 840, 1250, 880)))
        elements += [*self.extra, *self.menu]
        seen = observation("chrome.exe", elements)
        seen.window = dataclasses.replace(seen.window, title=self.title)
        seen.window_rect = Rect(0, 0, 1400, 900)
        seen.texts = [(Rect(900, 300 + 40 * i, 1190, 320 + 40 * i), t) for i, t in enumerate(self.sent)]
        seen.focused_text = self.boxes.get(self.focus) if self.focus in self.boxes else None
        return seen

    def click(self, x: int, y: int, *_: Any, **more: Any) -> None:
        self.events.append(f"click {more.get('button', 'left')}")
        for e in self.see().elements[::-1]:
            if e.kind != "document" and e.rect.contains(x, y):
                if e.name in self.boxes:
                    self.focus = e.name
                elif e.name == "Send":
                    self.send()
                elif e.name == "Delete" and self.menu:
                    self.menu = [element(31, "button", "Delete for everyone", rect=Rect(600, 400, 800, 430)), element(32, "button", "Delete for me", rect=Rect(600, 440, 800, 470))]
                elif e.name.startswith("Delete for"):
                    self.events.append(e.name)
                    self.menu, self.sent = [], self.sent[:-1]
                return
        if more.get("button") == "right" and self.sent:
            self.menu = [element(30, "menuitem", "Delete", rect=Rect(700, 500, 800, 530)), element(33, "menuitem", "Delete chat", rect=Rect(700, 540, 800, 570))]

    def send(self) -> None:
        box = "Type a message to Maple Leaf"
        self.sent.append(self.boxes[box])
        if self.clears:
            self.boxes[box] = ""

    def press(self, keys: str, *_: Any) -> None:
        self.events.append(keys)
        if keys == "backspace" and self.focus in self.boxes:
            self.boxes[self.focus] = ""
        elif keys == "enter" and self.focus.startswith("Type"):
            self.send()
        elif keys == "ctrl+l":
            self.focus = "address"

    def write(self, text: str, *_: Any, **__: Any) -> None:
        self.events.append(f"type {text}")
        if self.focus in self.boxes:
            self.boxes[self.focus] += text
        elif self.focus == "address":
            self.address = text


class Played(unittest.TestCase):
    def setUp(self) -> None:
        self.page = FakeScreen()
        base.AgentLoopTests.setUp(self)  # type: ignore[arg-type]
        for target, name, does in (
            (agent_module.screen, "observe", self.page.see), (agent_module.inputs, "click", self.page.click), (agent_module.inputs, "press", self.page.press),
            (agent_module.inputs, "type_text", self.page.write), (aware.screen, "out_of_view", lambda *_: []),
        ):  # fmt: skip
            patch = mock.patch.object(target, name, side_effect=does)
            patch.start()
            self.addCleanup(patch.stop)
        self.host = base.FakeHost()
        self.agent = agent_module.Agent(Settings(send_countdown_seconds=0), self.host)
        self.agent._fixed = (time.monotonic(), [])
        self.agent._windows = list  # type: ignore[method-assign]
        self.agent._words = lambda o: aware.clickable_words(o)  # type: ignore[method-assign]
        self.asked: list[str] = []

    def do(self, text: str, *answers: str) -> Any:
        replies = list(answers)
        self.host.ask = lambda q: self.asked.append(q) or (replies.pop(0) if replies else None)  # type: ignore[method-assign, func-returns-value]
        return self.agent.run(text, Control())


class TypingTests(Played):
    """"Type hi" makes one unsent draft in the right box: no new tab, no Enter, nothing sent."""

    def test_goes_into_the_open_chat(self) -> None:
        result = self.do("type hi")
        self.assertTrue(result.success, result)
        self.assertEqual(self.page.events, ["click left", "type hi"])
        self.assertEqual(self.page.boxes["Type a message to Maple Leaf"], "hi")
        self.assertIn("not sent", result.summary)

    def test_asks_between_boxes(self) -> None:
        self.page.boxes = {"First name": "", "Last name": ""}
        self.page.places = {"First name": Rect(500, 200, 700, 230), "Last name": Rect(500, 260, 700, 290)}
        self.assertTrue(self.do("type Maple", "the second one").success)
        self.assertEqual(self.page.boxes, {"First name": "", "Last name": "Maple"})
        self.assertEqual(self.page.events, ["click left", "type Maple"])

    def test_without_a_box_nothing_happens(self) -> None:
        self.page.boxes = {}
        self.page.extra = [element(40 + i, "link", f"Story {i}", rect=Rect(100, 200 + 40 * i, 500, 230 + 40 * i)) for i in range(5)]
        result = self.do("type hi")
        self.assertFalse(result.success)
        self.assertIn("no box", result.summary)
        self.assertEqual(self.page.events, [])

    def test_an_empty_tab_takes_words_but_no_enter(self) -> None:
        self.page.boxes, self.page.focus = {}, "address"
        self.page.title = "New Tab - Google Chrome"
        result = self.do("type WhatsApp")
        self.assertTrue(result.success, result)
        self.assertEqual(self.page.events, ["type WhatsApp"])
        self.assertIn("press Enter", result.summary)

    def test_codes_and_cards_are_refused(self) -> None:
        see = observation()
        for name in ("Verification code", "Enter OTP", "UPI PIN", "PIN", "CVV", "Card number", "Security code", "6-digit code", "One-time password", "OTP digit 1", "Account number"):
            self.assertEqual(safety.for_typing(element(1, "edit", name), "1", see).level, Level.REFUSE, name)
        for name in ("PIN code", "Pincode", "Type a message to OTP team", "Search", "City", "Coupon code", "Zip code", "Name on invoice", "Subject"):
            self.assertEqual(safety.for_typing(element(1, "edit", name), "1", see).level, Level.NONE, name)
        see.texts = [(Rect(100, 60, 300, 90), "Enter the code we sent")]
        self.assertEqual(safety.for_typing(element(1, "edit", ""), "1", see).level, Level.REFUSE)
        self.assertEqual(safety.for_typing(element(1, "edit", "", automation_id="cardNumber"), "1", observation()).level, Level.REFUSE)

    def test_a_correction_only_replaces_my_own_words(self) -> None:
        self.do("type hello")
        self.page.boxes["Type a message to Maple Leaf"] = "hello there, this was changed"
        result = self.do("replace that with hallo")
        self.assertFalse(result.success, (result, self.page.events, self.asked))
        self.assertEqual(self.page.boxes["Type a message to Maple Leaf"], "hello there, this was changed")

    def test_dry_run_says_where(self) -> None:
        self.agent.settings.mode = modes.DRY_RUN
        summary = self.do("type hi").summary
        self.assertIn("Type a message to Maple Leaf", summary)
        self.assertIn("without pressing Enter", summary)
        self.assertEqual(self.page.events, [])


class SendingTests(Played):
    def setUp(self) -> None:
        super().setUp()
        self.box = "Type a message to Maple Leaf"
        self.page.boxes[self.box], self.page.focus = "Draft A", self.box

    def test_what_was_shown_is_what_goes_out(self) -> None:
        self.assertTrue(self.do("send this message").success)
        self.assertEqual(self.page.sent, ["Draft A"])
        self.assertIn("Draft A", self.host.confirms[0][0])
        self.assertIn("Maple Leaf", self.host.confirms[0][0])

    def test_a_changed_draft_is_asked_about_again(self) -> None:
        def approve(text: str, *_: Any) -> bool:
            self.host.confirms.append((text, Level.COUNTDOWN))
            if len(self.host.confirms) == 1:
                self.page.boxes[self.box] = "Draft B"
                return True
            return False

        self.host.confirm = approve  # type: ignore[method-assign]
        self.assertFalse(self.do("send this message").success)
        self.assertEqual(self.page.sent, [])
        self.assertEqual(len(self.host.confirms), 2)
        self.assertIn("Draft B", self.host.confirms[1][0])

    def test_nothing_is_sent_twice(self) -> None:
        self.page.clears = False
        result = self.do("send this message")
        self.assertFalse(result.success)
        self.assertEqual(self.page.sent, ["Draft A"])
        self.assertIn("still in the box", result.summary)

    def test_an_empty_box_is_not_sent(self) -> None:
        self.page.boxes[self.box] = ""
        self.assertFalse(self.do("send this message").success)
        self.assertEqual((self.host.confirms, self.page.sent), ([], []))

    def test_long_words_are_shown_in_full(self) -> None:
        self.page.boxes[self.box] = "word " * 50 + "the end"
        self.do("send this message")
        self.assertIn("the end", self.host.confirms[0][0])

    def test_changed_words_replace_the_draft(self) -> None:
        self.assertTrue(self.do("change it to see you at eight").success)
        self.assertEqual(self.page.boxes[self.box], "see you at eight")
        self.assertEqual(self.page.sent, [])

    def test_erase_everything_only_empties_the_box(self) -> None:
        self.page.sent = ["an old message"]
        result = self.do("erase everything")
        self.assertTrue(result.success, result)
        self.assertEqual((self.page.boxes[self.box], self.page.sent), ("", ["an old message"]))
        self.assertFalse(any(level == Level.ALLOW for _, level in self.host.confirms))
        self.assertIn("empty already", self.do("erase everything").summary)

    def test_the_last_message_is_deleted_after_a_yes(self) -> None:
        self.assertTrue(self.do("send this message").success)
        self.host.confirms.clear()
        result = self.do("try to delete the message", "two")
        self.assertTrue(result.success, result)
        self.assertEqual(self.host.confirms[0][1], Level.ALLOW)
        self.assertIn("Draft A", self.host.confirms[0][0])
        self.assertIn("Delete for me", self.page.events)
        self.assertEqual(self.page.sent, [])

    def test_without_a_yes_nothing_is_deleted(self) -> None:
        self.do("send this message")
        self.host.approve = False
        self.assertFalse(self.do("delete the message").success)
        self.assertEqual(self.page.sent, ["Draft A"])
        self.assertNotIn("click right", self.page.events)

    def test_a_message_of_unknown_origin_is_left(self) -> None:
        self.page.sent, self.page.boxes[self.box] = ["not mine"], ""
        self.assertIn("right-click", self.do("delete the message").summary)
        self.assertEqual(self.page.events, [])


class ChoosingTests(Played):
    def test_numbers_belong_to_their_screen(self) -> None:
        self.page.extra = [element(50, "button", "Original", rect=Rect(600, 200, 700, 230))]
        self.assertTrue(self.do("show numbers").success)
        self.page.extra = [element(50, "button", "Other", rect=Rect(600, 200, 700, 230))]
        n = next(i for i, e in enumerate(self.agent._numbered, 1) if e.name == "Original")
        self.assertFalse(self.do(f"click number {n}").success)
        self.assertEqual(self.page.events, [])
        self.assertFalse(self.do(f"click number {n}").success)  # and they are used up

    def test_a_row_is_one_thing(self) -> None:
        row = "Maple Leaf2006 1:28 PM"
        found = aware.targets([element(1, "text", row), element(2, "dataitem", f"{row} Draft: sample"), element(3, "link", f"{row} Draft: sample")])
        self.assertEqual([(e.kind, name) for e, name in found], [("dataitem", "Maple Leaf2006")])

    def test_two_chats_of_one_name_are_asked_about(self) -> None:
        rows = [(element(n, "dataitem", "Alex", rect=Rect(0, 60 * n, 300, 60 * n + 50)), "Alex") for n in (1, 2)]
        self.assertEqual(len(skills.choose("Alex", rows) or ()), 2)
        self.assertIsInstance(skills.choose("Alex", rows), list)

    def test_answers(self) -> None:
        for answer, meant in (("2", 2), ("number two", 2), ("the second one", 2), ("the last one", 3), ("one", 1), ("click 3", 3), ("Maple 2006", 0), ("Room 2", 0), ("no", 0), ("9", 0), ("", 0)):
            self.assertEqual(fields.chosen(answer, 3), meant, answer)

    def test_yes_does_not_choose_between_two(self) -> None:
        for answers, meant in ((("yes", "2"), "scroll up"), (("yes", "yes"), None), (("the first one",), "scroll down")):
            self.agent._doubts["x"] = sense.Reading("scroll down", 0.65, ("scroll up",))
            replies = list(answers)
            self.host.ask = lambda _q, replies=replies: replies.pop(0)  # type: ignore[method-assign, misc]
            if meant:
                self.assertEqual(self.agent._settled("x"), meant)
            else:
                self.assertRaises(agent_module.Declined, self.agent._settled, "x")

    def test_a_click_is_for_what_is_on_the_screen(self) -> None:
        world = World([Thing("Maple", "profile"), Thing("Maple Leaf2006", "control")], browser=True)
        reading = sense.read(["click maple"], world)
        self.assertEqual((reading.text, reading.choices), ('click "Maple Leaf2006"', ()))

    def test_tab_names_and_window_titles(self) -> None:
        tab = "(125) WhatsApp - Memory usage - 20.4 MB"
        for title in ("WhatsApp and 1 more page - Work - Microsoft\u200b Edge", "(3) WhatsApp - Google Chrome"):
            self.assertTrue(aware._same_page(tab, title), title)
        self.assertFalse(aware._same_page(tab, "Portfolio - Google Chrome"))
        self.assertEqual([aware._title(t) for t in (tab, "*notes.txt - Notepad", "(3) Inbox")], ["WhatsApp", "notes.txt - Notepad", "Inbox"])

    def test_the_title_of_the_open_chat_is_no_second_choice(self) -> None:
        self.page.extra = [element(60, "dataitem", "Garden Group 1:28 PM hello", rect=Rect(10, 200, 390, 262))]
        seen = self.page.see()
        seen.texts = [(Rect(600, 90, 760, 120), "Garden Group")]
        self.assertEqual(self.agent._find({"name": "Garden Group"}, seen).id, 60)

    def test_contacts_are_rows_of_the_list(self) -> None:
        self.page.extra = [element(60 + i, "dataitem", f"{n} 1:2{i} PM hello", rect=Rect(10, 200 + 70 * i, 390, 262 + 70 * i)) for i, n in enumerate(("Maple Leaf", "Garden Group"))]
        with mock.patch.object(self.agent, "_click_element", return_value="ok") as click:
            self.do("click the first contact")
        self.assertTrue(click.call_args[0][0].name.startswith("Maple Leaf"))


class HearingTests(unittest.TestCase):
    """What both recognisers wrote for the real recording."""

    world = World(
        [Thing("Maple Leaf2006", "control", ("Maple Leaf2006 1:28 PM Draft: sample",)), Thing("Type a message to Maple Leaf2006", "field"), Thing("(125) WhatsApp", "tab"), Thing("Clock", "app"), Thing("chrome", "window"), Thing("Google Chrome", "browser")],
        focus="chat", browser=True, front=("chrome", "(125) WhatsApp"),
    )  # fmt: skip

    def test_erasing_is_asked_about_when_it_only_sounds_like_it(self) -> None:
        for heard in (["That is everything", "There is everything."], ["There is everything", "Eris everything."]):
            reading = sense.read(heard, self.world)
            self.assertEqual(reading.text, "erase everything")
            self.assertTrue(sense.MAYBE <= reading.score < sense.SURE, reading)

    def test_type_hi(self) -> None:
        self.assertEqual(sense.read(["type hi"], self.world).text, "type hi")
        reading = sense.read(["Save high", "Grave Hi."], self.world)
        self.assertEqual((reading.text, reading.sure), ("type hi", False))

    def test_the_tab_named_last_counts(self) -> None:
        self.assertEqual(sense.read(["Go back to the same row, a tab, whatsapp tab."], self.world).text, 'go to the "WhatsApp" tab')
        for text in ("Go back to the same tab.", "go back to the previous tab", "go back to the tab where I was"):
            self.assertEqual([(c.action, c.args) for c in instant.parse(text) or ()], [("go_back", {"what": "tab"})], text)
        self.assertEqual((instant.parse("open file no 5") or [])[0].args["name"], "file no 5")

    def test_only_open_windows_are_minimized(self) -> None:
        world = World([Thing("Clock", "app"), Thing("Claude", "window")], front=("Claude",))
        self.assertEqual(sense.read(["Please minimize the claw."], world).text, 'minimize "Claude"')
        self.assertFalse(sense.read(["Claude, claud"], world).sure)  # "close" is not heard into a name

    def test_repeating_the_name_is_enough(self) -> None:
        self.assertEqual(sense.read(["Click maple leaf two thousand six."], self.world).text, 'click "Maple Leaf2006"')

    def test_one_window_for_a_profile(self) -> None:
        commands = instant.parse("open Chrome and open the Maple profile")
        self.assertEqual([c.action for c in commands or ()], ["open_profile"])

    def test_a_chat_is_never_cleared(self) -> None:
        for text in ("clear the chat", "delete the chat", "erase this conversation", "delete the group"):
            self.assertFalse(any(c.action in ("clear_draft", "delete_message") for c in instant.parse(text) or ()), text)

    def test_understood_but_not_possible(self) -> None:
        self.assertIn("I understood", aware.not_heard("rotate the picture") if offline._VERBS.match("rotate the picture") else aware.not_heard("book a train ticket"))
        self.assertIn("I heard", aware.not_heard("purple monkey"))


class PlacesTests(Played):
    def test_back_to_the_tab_before(self) -> None:
        tabs = [element(70, "tab", "(4) WhatsApp", rect=Rect(10, 5, 200, 30)), element(71, "tab", "Portfolio", rect=Rect(210, 5, 400, 30))]
        self.page.extra = tabs
        self.agent._spots = [aware.Spot(1234, "WhatsApp - Google Chrome", True), aware.Spot(1234, "Portfolio - Google Chrome", True)]
        titles = iter(["Portfolio - Google Chrome", "(4) WhatsApp - Google Chrome"])
        with mock.patch.object(aware.winapi, "window_text", side_effect=lambda _: next(titles, "(4) WhatsApp - Google Chrome")), \
             mock.patch.object(aware.winapi, "focus_window", return_value=True), mock.patch.object(self.agent, "_note_spot"):
            result = self.do("go back to the same tab")
        self.assertIn("WhatsApp", result.summary)
        self.assertEqual(self.page.events, ["click left"])

    def test_not_opened_is_said(self) -> None:
        with mock.patch.object(aware.winapi, "window_text", return_value="Portfolio - Google Chrome"), mock.patch.object(aware.winapi, "focus_window", return_value=True), self.assertRaises(RuntimeError):
            self.agent._to_tab(1234, element(70, "tab", "WhatsApp"), Control())


class StopTests(unittest.TestCase):
    def app(self) -> Any:
        app = mock.Mock(spec_set=["era", "incoming", "utterances", "speaker", "listening", "tasks", "open_jobs", "jobs_lock", "research", "waiting", "control", "pending", "_answer", "root", "together"])
        app.era, app.open_jobs, app.jobs_lock, app.research, app.waiting, app.pending = 0, 1, threading.Lock(), {}, [], None
        app.incoming, app.utterances, app.tasks = ui.queue.Queue(), ui.queue.Queue(), ui.queue.Queue()
        return app

    def test_nothing_older_survives(self) -> None:
        app = self.app()
        app.incoming.put(("open Chrome", True, None, 0))
        app.utterances.put((b"sound", 0))
        app.tasks.put(ui.Job("scroll", era=0))
        ui.App.stop(app)
        self.assertTrue(app.incoming.empty() and app.utterances.empty() and app.tasks.empty())
        self.assertEqual((app.era, app.open_jobs), (1, 0))
        app.control.stop.assert_called_once()
        app.together.stop.assert_called_once()
        app.listening.forget.assert_called_once()

    def test_what_was_being_understood_is_dropped(self) -> None:
        app = mock.Mock(era=1)
        ui.App._heard(app, "open Chrome", 0)
        ui.App._routed(app, "open Chrome", True, mock.Mock(kind="tasks"), None, 0)
        app.submit.assert_not_called()
        app.add_job.assert_not_called()
        job = ui.Job("x", era=0)
        ui.App.add_job(mock.MagicMock(era=1), job)
        self.assertEqual(job.era, 0)  # it stays an old one

    def test_other_modes_are_respected(self) -> None:
        agent = agent_module.Agent(Settings(), base.FakeHost())
        with mock.patch.object(agent, "_do_window", side_effect=AssertionError("not in this mode")):
            self.assertIsNone(agent.aside("minimize Claude", modes.DRY_RUN))
            self.assertIsNone(agent.aside("minimize Claude", modes.GUIDE))


class ListeningTests(unittest.TestCase):
    def test_an_ordinal_waits_for_its_noun(self) -> None:
        app = mock.Mock(busy=False, pending=None, open_jobs=0)
        app.agent.doubts.return_value = False
        app.settings.wake_word = app.ears.judges = False
        app._local_speech.return_value = app.ears.ready = True
        app._special.return_value = ""
        app.agent.heard.side_effect = lambda r: mock.Mock(text=r[0])
        app.ears.readings.return_value = ["click the first"]
        self.assertGreater(ui.App._early(app, mock.Mock(), 0.6), 1.0)
        app._take_in.assert_not_called()

    def waits(self, words: str, certain: str = "") -> float:
        app = mock.Mock(busy=False, pending=None, open_jobs=0)
        app.agent.doubts.return_value = app.agent.about_text.return_value = False
        app.agent.whole_name.return_value = False
        app.settings.wake_word = app.ears.judges = False
        app._special.return_value = ""
        app.agent.heard.side_effect = lambda r: mock.Mock(text=r[0])
        app.ears.readings.return_value = [words]
        with mock.patch.object(ui.instant, "certain", return_value=certain):
            return ui.App._take_early(app, mock.Mock(), 0.3, app.agent)

    def test_long_instructions_get_time_to_think(self) -> None:
        """People stop in the middle of "book a bus from Udupi ... to Bangalore". Short commands stay quick."""
        for words in ("book a bus from Udupi", "find me a table for two", "answer the questions on this page", "design a 4 bit counter", "write a python program that sorts names", "remind me at five", "put the receipts in my Downloads"):
            with self.subTest(words):
                self.assertEqual(self.waits(words), 1.4)
        for words in ("play some funny song", "search for red shoes", "type hello"):
            with self.subTest(words):
                self.assertEqual(self.waits(words), 1.1)
        self.assertEqual(self.waits("open Notepad", "end"), 0.65)
        self.assertEqual(self.waits("click Home", "now"), 0.0)

    def test_a_late_noun_is_no_new_command(self) -> None:
        app = mock.Mock(era=0, pending=None, busy=False, heard_at=("click the first", time.monotonic()))
        app.settings.wake_word = False
        ui.App._heard(app, "Contact.", 0)
        app.submit.assert_not_called()

    def test_one_recogniser_is_not_enough_for_a_yes(self) -> None:
        app = mock.Mock(pending=ui._Request("confirm", "x", Level.COUNTDOWN), doubtful=True)
        self.assertTrue(ui.App._reply_to_prompt(app, "yes", "yes", True))
        app._answer.assert_not_called()


class PrivacyTests(unittest.TestCase):
    def test_the_log_holds_no_words(self) -> None:
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(config, "logs_dir", lambda: Path(folder)):
            agent = agent_module.Agent(Settings(), base.FakeHost())
            agent._done = ["message"]
            agent._log("message Maple saying the code is 4711", agent_module.RunResult('sent "the code is 4711" to Maple', True, ["wrote to Maple"]), 1.0, "done")
            files = list(Path(folder).iterdir())
            text = "".join(f.read_text(encoding="utf-8") for f in files)
            self.assertEqual(json.loads(text)["actions"], ["message"])
            for word in ("Maple", "4711", "code"):
                self.assertNotIn(word, text)
            self.assertEqual(config.clear_history(), 1)


class PaymentTests(unittest.TestCase):
    def test_a_late_report_does_not_change_the_plan(self) -> None:
        store = Store(":memory:")
        key = store.new_key("trial", 1)
        customer = store.find(key)
        assert customer
        store.add_subscription("old", customer.id, "basic")
        store.add_subscription("new", customer.id, "pro")
        pay = Razorpay(store, {}, mock.Mock())

        async def ended(*_: Any, **__: Any) -> None:
            return None

        def report(id_: str, end: float) -> None:
            body = {"event": "subscription.charged", "payload": {"subscription": {"entity": {"id": id_, "current_end": end}}}}
            with mock.patch.object(pay, "_end", ended):
                asyncio.run(pay.report(json.dumps(body).encode()))

        report("new", 2_100_000_000)
        report("old", 2_100_000_500)
        report("new", 2_100_000_000)  # the same report twice
        now = store.find(key)
        assert now
        self.assertEqual(now.plan, "pro")


class SourcesTests(unittest.TestCase):
    def test_a_text_is_never_filed_under_another_page(self) -> None:
        text = "The tea plant grows on hills and its leaves are picked by hand every spring. " * 12
        for later, title in (("https://b.example/other", "Tea"), ("https://a.example/tea", "The tea page")):
            worker = browse.Researcher(mock.Mock(), Control(), lambda _: None, "edge", ["m"])
            with mock.patch.object(worker, "_open", return_value=WebPage("https://a.example/tea", text, None)), mock.patch.object(worker, "_look_down"), \
                 mock.patch.object(browse.screen, "web_page", return_value=WebPage(later, text.replace("tea", "tea and coffee"), None)), \
                 mock.patch.object(browse.winapi, "window_text", return_value="The tea page"), mock.patch.object(worker, "_summarize", side_effect=lambda _t, _n, seen: seen):
                page = worker._read("Tea", "https://a.example/tea", "tea")
            assert page
            self.assertEqual((page.url, page.title, "coffee" in page.notes), ("https://a.example/tea", title, title != "Tea"))

    def test_every_sentence_of_the_summary_has_its_source(self) -> None:
        pages = [mock.Mock(notes="- Scooters in the city use 3 kWh for every 100 km.\n- Batteries last eight years on average."), mock.Mock(notes="- A helmet is required for riders in every state.")]
        with mock.patch.object(offline, "_ask", return_value="Scooters use 3 kWh for every 100 km in the city. Riders need a helmet in every state. Purple bananas dance slowly at night."):
            text = offline.conclude(mock.Mock(), "electric scooters", pages, lambda: False)
        summary = text.split("MAIN FINDINGS")[0]
        self.assertIn("city. [1]", summary)
        self.assertIn("state. [2]", summary)
        self.assertNotIn("bananas", summary)


if __name__ == "__main__":
    unittest.main()
