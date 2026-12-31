"""Plain orders are done at once and as they were said: small words, names that only share a word, a second try of the hearing."""

from __future__ import annotations

import time
import unittest
from array import array
from types import SimpleNamespace
from unittest import mock

from skyagent import agent as agent_module
from skyagent import instant, screen, sense, sight, taskbrain, ui, winapi
from skyagent.config import Settings
from skyagent.sense import Thing, World
from skyagent.winapi import Rect
from tests.test_offline import FakeHost

APPS = ["Word", "Excel", "Microsoft To Do", "Microsoft Teams", "Notepad", "WhatsApp"]
CHATS = ["New chat", "Chats", "Settings", "Maple Leaf", "Birch Tree", "@Cedar (You)"]


def world(tabs: tuple[str, ...] = ("(12) WhatsApp", "New Tab"), focus: str = "") -> World:
    things = [Thing(n, "control") for n in CHATS] + [Thing(t, "tab") for t in tabs] + [Thing("Google Chrome", "window")]
    spots = tuple(sight.Spotted(n, "button", Rect(100, 100 + 40 * i, 300, 130 + 40 * i)) for i, n in enumerate(CHATS))
    return World(things + sense.on_this_pc(APPS, ["chrome"], [], []), focus, True, "", frozenset(), ("(12) WhatsApp", "Google Chrome"), (), spots, Rect(0, 0, 1900, 1000))


class Understood(unittest.TestCase):
    def says(self, *heard: str, here: World | None = None) -> str:
        reading = sense.read(heard, here or world())
        self.assertTrue(reading.sure, (heard, reading))
        return reading.text

    def test_a_shared_word_is_no_likeness(self) -> None:
        for said, other in (("new tab", "New chat"), ("Microsoft Word", "Microsoft To Do"), ("Microsoft Excel", "Microsoft Teams")):
            self.assertLess(sense.fit(said, Thing(other, "app")), sense.MAYBE, said)
        self.assertGreater(sense.fit("new tap", Thing("New tab", "tab")), sense.SURE)
        self.assertEqual(self.says("Please open Microsoft Word."), "open Word")
        self.assertEqual(self.says("open Microsoft Excel"), "open Excel")

    def test_the_new_tab(self) -> None:
        for words in ("Okay, go to the new tab.", "Please go to the new tab of the Chrome."):
            self.assertEqual(instant.parse(self.says(words))[0].args, {"name": "New Tab"}, words)
        self.assertEqual(self.says("go to the new tab", here=world(("(12) WhatsApp",))), "open a new tab")
        self.assertEqual(self.says("Go to WhatsApp?"), 'go to the "WhatsApp" tab')

    def test_plain_orders(self) -> None:
        for words, action in (("Okay, close the window.", "press"), ("Please remove and everything.", "clear_draft"), ("open the fifth chat", "click_nth"),
                              ("In the fifth chat, click on fifth chat.", "click_nth"), ("You can just type hello there", "type")):
            commands = instant.parse(words)
            self.assertEqual([c.action for c in commands or ()], [action], words)
        self.assertEqual(instant.parse("open the fifth chat")[0].args["n"], 5)

    def test_words_half_heard(self) -> None:
        self.assertEqual(sense.bare_order("So good type for green tea"), "type green tea")
        self.assertEqual(sense.bare_order("I remove that"), "remove that")
        for talk in ("What type of tea is this", "I think it rains", "so what is a tree"):
            self.assertEqual(sense.bare_order(talk), "", talk)
        self.assertEqual(self.says("Just take Birch", here=world(focus="address")), "type Birch")
        self.assertEqual(self.says("Just a birch.", "Just take birch", "just take Birch.", here=world(focus="address")).lower(), "type birch")
        self.assertNotEqual(sense.read(["take a screenshot"], world(focus="address")).text, "type a screenshot")

    def test_a_new_order_is_no_answer(self) -> None:
        self.assertEqual(instant.instead("Go to WhatsApp"), "Go to WhatsApp")
        self.assertEqual(instant.instead("the second one"), "")
        self.assertEqual(instant.instead("click the second one", of_these=True), "")

    def test_the_title_of_a_tab(self) -> None:
        for shown, name in (("Inbox - High memory usage - 814 MB", "Inbox"), ("Lofi – Audio playing", "Lofi"), ("Memory usage in Python", "Memory usage in Python")):
            self.assertEqual(screen._TAB_NOTE.sub("", shown), name)


class InTheAgent(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = agent_module.Agent(Settings(), FakeHost(True))
        self.agent.look = lambda fresh=False: world()  # type: ignore[method-assign,misc]
        self.agent._seen = (time.monotonic(), 0, "", world())

    def test_a_name_on_the_screen_needs_no_ai(self) -> None:
        with mock.patch.object(taskbrain, "choose", return_value=object()), mock.patch.object(taskbrain, "talker", return_value=object()):
            for words in ('click "@Cedar (You)"', "Just type hi, this is a test, and I am here", "Okay, uh, minimize this browser."):
                self.assertTrue(self.agent._plainly_said(words), words)
            self.assertFalse(self.agent._plainly_said("I would like something for my kitchen"))

    def test_when_both_heard_the_same_nobody_else_is_asked(self) -> None:
        self.assertTrue(self.agent.agreed(["Open a new tab.", "please open a new tab"]))
        self.assertTrue(self.agent.agreed(["Open a new tab."], alike=True))
        self.assertFalse(self.agent.agreed(["Open a new tab."]))
        self.assertFalse(self.agent.agreed(["type tea", "type pea"]))
        self.assertFalse(self.agent.agreed(["click green river", "click green river"]))  # nothing here is called that

    def weigh(self, quick: list[str], judged: str) -> list[str]:
        ears = SimpleNamespace(alike=False, judge=mock.Mock(return_value=judged))
        app = SimpleNamespace(ears=ears, settings=Settings(), behind=False)
        return ui.App._weighed(app, array("h", [1] * 10), quick, self.agent)  # type: ignore[arg-type]

    def test_the_large_one_decides(self) -> None:
        self.assertEqual(self.weigh(["A breeze upon a soft excel", "please open Microsoft Excel"], "Please open Microsoft Excel."), ["Please open Microsoft Excel."])
        self.assertEqual(self.weigh(["the first ling", "click the first link"], "Click on the voice sink."), ["Click on the voice sink.", "the first ling", "click the first link"])
        self.assertEqual(self.weigh(["open Word", "Open word."], ""), ["open Word", "Open word."])

    def test_the_end_of_an_order_that_is_done(self) -> None:
        for last, words, taken in (("go to Maple Leaf", "In the water?", False), ("go to Maple Leaf", "in the first chat type hello", True), ("so it goes", "in the kitchen", True)):
            app = mock.Mock(era=1, busy=False, pending=None, heard_at=(last, time.monotonic()), settings=Settings())
            ui.App._heard(app, words, 1)
            self.assertEqual(app.submit.called, taken, words)

    def test_a_recorder_in_front_stops_nothing(self) -> None:
        self.agent._windows = lambda: []  # type: ignore[method-assign]
        with mock.patch.object(winapi, "recording_toolbar", return_value=True), mock.patch.object(winapi, "focus_window") as focus:
            self.agent._focus_target()
            focus.assert_not_called()

    def test_an_old_search_makes_room(self) -> None:
        def box(name: str, words: str) -> screen.Element:
            return screen.Element(1, "combobox", name, Rect(0, 0, 200, 30), value=words, editable=True)

        page = SimpleNamespace(window=SimpleNamespace(title="green tea - Google Search - Google Chrome"), page_text="", texts=(), elements=[])
        for element, old in ((box("Search", "green tea"), True), (box("Search", "green"), True), (box("Search", "red tea"), False), (box("Name", "green tea"), False), (box("Search", ""), False)):
            with mock.patch.object(agent_module, "words_in", return_value=element.value):
                self.assertEqual(self.agent._old_search(element, page), old, element.value)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
