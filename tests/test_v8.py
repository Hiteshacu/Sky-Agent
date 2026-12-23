"""Hearing through the screen: names by their sound, general actions, asking when two things fit."""

from __future__ import annotations

import time
import unittest
from array import array
from types import SimpleNamespace
from typing import Any
from unittest import mock

from skyagent import agent as agent_module
from skyagent import aware, ears, instant, ocr, safety, screen, sense, spelling
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.sense import Thing, World
from skyagent.sounds import alike
from skyagent.winapi import Rect
from tests import test_offline as base


def element(i: int, kind: str, name: str, **more: Any) -> screen.Element:
    row = 40 * i
    return screen.Element(i, kind, name, more.pop("rect", Rect(100, 100 + row, 300, 130 + row)), **more)


ALWAYS = sense.on_this_pc(["WhatsApp", "Sticky Notes", "Notepad", "Calculator", "license.txt"], ["chrome", "edge"], [], ["Hitesh"])


def world(*names: str, fields: tuple[str, ...] = (), **more: Any) -> World:
    return World([Thing(n, "control") for n in names] + [Thing(n, "field") for n in fields] + ALWAYS, **more)


class SoundTests(unittest.TestCase):
    def test_what_sounds_alike(self) -> None:
        for said, name in (("WartsApp", "WhatsApp"), ("what's up", "WhatsApp"), ("clod", "Claude"), ("new in voice", "New Invoice"), ("contract us", "Contact us")):
            self.assertGreater(alike(said, name), 0.72, said)
        for said, name in (("settings", "WhatsApp"), ("send", "Delete"), ("yes", "no")):
            self.assertLess(alike(said, name), 0.6, said)


class SenseTests(unittest.TestCase):
    def read(self, said: str | list[str], here: World, expected: str) -> None:
        reading = sense.read([said] if isinstance(said, str) else said, here)
        self.assertEqual(reading.text.casefold(), expected.casefold(), reading)
        self.assertGreaterEqual(reading.score, sense.SURE)

    def test_the_sentence_that_failed(self) -> None:
        bar = world(browser=True, focus="address")
        self.read("Open new browser and type WartsApp", bar, "open new browser then type WhatsApp")
        self.read("Type What's up?", bar, "type WhatsApp")
        self.assertIn("up", sense.read(["Type what's up"], world(focus="chat")).text)  # in a chat it is a greeting

    def test_names_come_from_the_screen(self) -> None:
        here = world("My orders", "Contact us", "Invoice March", "Invoice April", "Vegetarian only", fields=("Full name", "City", "Search dishes"))
        self.read("click my odors", here, 'click "My orders"')
        self.read("press contract us", here, 'click "Contact us"')
        self.read("show the invoice for March", here, 'click "Invoice March"')
        self.read("Take vegetarian only", here, 'click "Vegetarian only"')
        self.read("type Mysore in the sitty field", here, 'type "Mysore" in the "City" field')
        self.read("enter Asha in full name", here, 'type "Asha" in the "Full name" field')

    def test_the_better_of_two_recognisers(self) -> None:
        here = world("Show answers", fields=("Company name",))
        self.read(["Click show and sis", "Click show answers."], here, 'click "Show answers"')
        if spelling.available():
            self.read(["Type Neilate Traders in company name", "Type Nile traders in company name."], here, 'type "Nile traders" in the "Company name" field')

    def test_a_guess_is_not_carried_out(self) -> None:
        here = world("Chrome settings", "Save", "Cancel")
        self.assertEqual(sense.read(["I was talking to my mother"], here).text, "I was talking to my mother")
        for said in ("purple monkey dishwasher", "the song killer"):
            self.assertLess(sense.read([said], here).score, sense.SURE, said)
        self.assertNotIn("here", sense.read(["click after this one"], here).text.replace("click after this one", ""))

    def test_only_programs_are_programs(self) -> None:
        self.assertFalse([t for t in ALWAYS if t.name == "license.txt"])

    def test_a_word_said_again_corrects_the_first(self) -> None:
        self.read("no, WhatsApp", world(browser=True, typed="What's up"), "replace that with WhatsApp")

    def test_ordinary_words_are_left_alone(self) -> None:
        if spelling.available():
            self.assertEqual(sense.mend("Maple Leaf", World([Thing("Maps", "site")], "text")), "Maple Leaf")


class GrammarTests(unittest.TestCase):
    def test_general_actions(self) -> None:
        for text, action, args in (
            ("click the third dish", "click_nth", {"n": 3}), ("click the last video", "click_nth", {"n": -1, "what": "video"}), ("turn off dark mode", "turn", {"name": "dark mode", "on": False}),
            ("double click on Resume", "click_name", {"button": "double"}), ("rename it to Budget", "rename", {"text": "Budget"}), ("show numbers", "numbers", {}), ("click number seven", "click_number", {"n": 7}),
            ("click show phone number", "click_name", {"name": "show phone number"}), ("open new browser", "open_app", {"name": "browser", "new_window": True}),
        ):  # fmt: skip
            commands = instant.parse(text)
            assert commands, text
            self.assertEqual(commands[0].action, action, text)
            self.assertLessEqual(args.items(), commands[0].args.items(), text)

    def test_typing_after_a_browser_opened_gets_its_own_tab(self) -> None:
        commands = instant.parse("open Chrome and type cricket score")
        assert commands
        self.assertTrue(commands[0].args.get("new_tab"))


class ActingTests(unittest.TestCase):
    """From the words to the click, with the screen replaced."""

    def setUp(self) -> None:
        base.AgentLoopTests.setUp(self)  # type: ignore[arg-type]
        self.host = base.FakeHost()
        self.agent = agent_module.Agent(Settings(send_countdown_seconds=0), self.host)
        self.screen.elements[:] = [
            element(1, "button", "Add to basket"), element(2, "button", "Add to basket", rect=Rect(500, 100, 700, 130)), element(3, "button", "My orders"),
            element(4, "edit", "City", editable=True), element(5, "checkbox", "Dark mode", selected=False), *(element(i, "listitem", f"Dish {i}") for i in range(6, 10)), element(10, "document", "A shop", rect=Rect(0, 0, 1900, 1000)),
        ]  # fmt: skip
        for target, value in (("out_of_view", []),):
            patch = mock.patch.object(aware.screen, target, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)
        words = mock.patch.object(self.agent, "_words", return_value=[])
        words.start()
        self.addCleanup(words.stop)
        self.agent._fixed = (time.monotonic(), ALWAYS)
        no_ai = mock.patch.object(agent_module.brain, "installed", return_value=False)
        no_ai.start()
        self.addCleanup(no_ai.stop)
        self.agent._windows = list  # type: ignore[method-assign]
        self.clicked: list[int] = []
        click = mock.patch.object(self.agent, "_do_click", side_effect=lambda args, *_: self.clicked.append(args["id"]) or "clicked")
        click.start()
        self.addCleanup(click.stop)

    def say(self, text: str, *answers: str) -> Any:
        replies = list(answers)
        self.asked: list[str] = []
        self.host.ask = lambda q: self.asked.append(q) or (replies.pop(0) if replies else None)  # type: ignore[method-assign, func-returns-value]
        return self.agent.run(self.agent.heard([text]).text, Control(), spoken=True)

    def test_misheard_name_is_clicked(self) -> None:
        self.assertTrue(self.say("click my odors").success)
        self.assertEqual(self.clicked, [3])

    def test_two_that_fit_are_numbered(self) -> None:
        drawn: list[Any] = []
        self.host.draw = lambda shapes, _: drawn.extend(shapes)  # type: ignore[method-assign]
        result = self.say("click add to basket", "number two")
        self.assertTrue(result.success, result)
        self.assertEqual(self.clicked, [2])
        self.assertEqual([s.kind for s in drawn], ["number", "number"])

    def test_no_answer_does_nothing(self) -> None:
        self.assertFalse(self.say("click add to basket").success)
        self.assertEqual(self.clicked, [])

    def test_switches_and_counting(self) -> None:
        self.assertIn("still off", self.say("turn on dark mode").summary)  # clicked, but nothing changed: not called a success
        self.assertTrue(self.say("click the third dish").success)
        self.assertEqual(self.clicked, [5, 8])
        self.screen.elements[4].selected = True
        self.assertIn("already", self.say("turn on dark mode").summary)
        self.assertEqual(self.clicked, [5, 8])

    def test_doubt_is_asked_about(self) -> None:
        self.agent._doubts["open Calculator"] = sense.Reading("open Calculator", 0.65, ('click "My orders"',))
        with self.assertRaises(safety.Declined):
            self.agent._settled("open Calculator")
        self.agent._doubts["open Calculator"] = sense.Reading("open Calculator", 0.65, ('click "My orders"',))
        self.host.ask = lambda _: "the second one"  # type: ignore[method-assign]
        self.assertEqual(self.agent._settled("open Calculator"), 'click "My orders"')

    def test_nonsense_is_said_back(self) -> None:
        result = self.say("purple monkey dishwasher")
        self.assertFalse(result.success)
        self.assertIn("I heard", result.summary)
        self.assertEqual(self.clicked, [])


class PartsTests(unittest.TestCase):
    def test_two_recognisers_are_both_heard(self) -> None:
        heard = ears.Ears()
        heard._recogniser, heard._other = "a", "b"
        with mock.patch.object(ears.Ears, "_read", side_effect=lambda which, _: {"a": 'Type "Nile"', "b": "Type Nile."}[which]):
            self.assertEqual(heard.readings(array("h", bytes(32_000))), ["Type Nile", "Type Nile."])

    def test_small_pcs_get_one_recogniser(self) -> None:
        with mock.patch.object(ears, "memory_gb", return_value=4.0):
            self.assertEqual(len(ears.wanted()), 1)
        with mock.patch.object(ears, "memory_gb", return_value=16.0):
            self.assertIn(ears.SECOND, ears.wanted())

    def test_words_are_read_from_a_picture(self) -> None:
        from PIL import Image, ImageDraw, ImageFont

        picture = Image.new("RGB", (640, 200), "white")
        ImageDraw.Draw(picture).text((40, 60), "Customer List", fill="black", font=ImageFont.truetype("segoeui.ttf", 40))
        if ocr._worker.submit(ocr._reader).result() is None:
            self.skipTest("no text recognition on this Windows")
        found = ocr.lines(picture, 1000, 500)
        self.assertEqual([t for _, t in found], ["Customer List"])
        self.assertTrue(1030 < found[0][0].left < 1060 and 550 < found[0][0].top < 600, found)

    def test_what_still_needs_a_yes(self) -> None:
        for name, level in (("Stock Report", "NONE"), ("Report user", "ALLOW"), ("Report", "ALLOW"), ("Send", "COUNTDOWN"), ("Delete all", "ALLOW"), ("Pay now", "ALLOW")):
            self.assertEqual(safety.for_click(element(1, "button", name)).level.name, level, name)
        self.assertEqual(safety.for_click(element(1, "checkbox", "Send receipt")).level.name, "NONE")
        self.assertEqual(safety.for_click(element(1, "checkbox", "Delete my data")).level.name, "ALLOW")

    def test_items_are_counted_in_reading_order(self) -> None:
        page = [element(1, "document", "Page", rect=Rect(0, 0, 900, 900)), *(element(i, "link", f"Clip {i} video", rect=Rect(10 + 210 * (i % 3), 100 + 150 * (i // 3), 200 + 210 * (i % 3), 220 + 150 * (i // 3))) for i in range(6))]
        observation: Any = SimpleNamespace(elements=page)
        self.assertEqual([e.name for e in aware.items(observation, "video")][:4], [f"Clip {i} video" for i in range(4)])


if __name__ == "__main__":
    unittest.main()
