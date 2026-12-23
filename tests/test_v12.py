"""0.13: seeing where things are, instructions said as "I'll just ...", and the best guess."""

from __future__ import annotations

import unittest
from typing import Any
from unittest import mock

from PIL import Image

import tests.test_offline as base
from skyagent import agent as agent_module
from skyagent import apps, instant, offline, product, safety, sense, sight, talk
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.screen import Element
from skyagent.sense import Thing, World
from skyagent.sight import Spotted
from skyagent.winapi import Rect, WindowInfo

APPS = ["Notepad", "Calculator", "Excel", "Settings", "Visual Studio Code", "WhatsApp"]
WORLD = World(
    [*(Thing(n, "control") for n in ("Compose", "Inbox", "Settings", "Send")), Thing("Subject", "field"),
     *(Thing(n, "window") for n in ("chrome", "Google Chrome", "code", "Visual Studio Code", "notepad", "Notepad", "Untitled")), *sense.on_this_pc(APPS, ["chrome", "edge"], [], [])],
    "text", True, front=("chrome", "Google Chrome"))  # fmt: skip


def read(text: str, world: World = WORLD) -> sense.Reading:
    return sense.read([text], world)


def spot(name: str, kind: str, x: int, y: int, width: int = 80, height: int = 30, near: str = "") -> Spotted:
    return Spotted(name, kind, Rect(x, y, x + width, y + height), near, kind == "edit")


ROOM = [
    spot("Lake room", "text", 20, 100), spot("Edit", "button", 220, 100), spot("Details", "button", 320, 100), spot("Garden room", "text", 20, 150), spot("Edit", "button", 220, 150), spot("Details", "button", 320, 150),
    spot("Name", "text", 20, 300), spot("", "edit", 120, 300, 200, near="Name"), spot("City", "text", 400, 300), spot("", "edit", 480, 300, 200, near="City"), spot("Remarks", "text", 20, 360), spot("", "edit", 20, 395, 300, near="Remarks"),
    spot("Back", "button", 20, 700), spot("Cancel", "button", 120, 700), spot("Next", "button", 220, 700), spot("", "button", 940, 20, 36, 36),
]  # fmt: skip
AREA = Rect(0, 0, 1000, 800)
SEEN = World([Thing(s.name, "control") for s in ROOM if s.name] + [Thing(s.near, "field") for s in ROOM if s.near], "", False, spots=tuple(ROOM), area=AREA)


def at(said: str) -> list[int]:
    where = sight.described(said)
    return [ROOM.index(s) for s in sight.choose(where, ROOM, AREA, sense.fits)] if where else []


class SaidAboutOneself(unittest.TestCase):
    def test_it_is_done_if_it_is_about_something_here(self) -> None:
        for text, meant in (("I'll just minimize the browser", "minimize the browser"), ("I'll just open the calculator", "open Calculator"), ("I'm going to scroll down", "scroll down"), ("I will type good morning", "type good morning"),
                            ("I am just minimizing the browser", "minimize the browser"), ("we can open Excel", "open Excel"), ("I'll click compose", 'click "Compose"')):  # fmt: skip
            with self.subTest(text):
                self.assertEqual(read(text).text, meant)
                self.assertTrue(read(text).sure)

    def test_plans_for_life_stay_talk(self) -> None:
        for text in ("I'll just take a break", "I'll close the deal tomorrow", "I will open my own restaurant one day", "I'll open a shop", "I'll send him the money", "I will search for a new job next month", "I should open a savings account", "I'll be back in five minutes",
                     "we'll go home soon", "I'll put the kids to bed"):  # fmt: skip
            with self.subTest(text):
                self.assertIsNone(instant.parse(read(text).text))
                self.assertTrue(talk.is_talk(text))

    def test_a_missing_you(self) -> None:
        self.assertEqual(read("could just maximize Chrome").text, 'maximize "chrome"')
        self.assertTrue(offline.only_talk("can just anybody join the army"))

    def test_removing_a_program_closes_it_after_a_question(self) -> None:
        for text in ("Can just remove the VS code", "get rid of VS Code", "I don't need VS Code any more", "I'll just close VS Code", "I am done with VS Code"):
            with self.subTest(text):
                self.assertIn(read(text).text, ('close "Visual Studio Code"', 'close "code"'))
                self.assertFalse(read(text).sure)  # asked first
                self.assertGreaterEqual(read(text).score, sense.MAYBE)

    def test_a_program_that_is_not_open(self) -> None:
        self.assertEqual(read("remove Excel").text, 'close "Excel"')  # the answer is that it is not open

    def test_removing_anything_else_does_not_close(self) -> None:
        for text in ("remove the last line", "remove this file", "remove the files", "remove the word hello", "remove my account", "get rid of the comma", "remove the untitled"):
            with self.subTest(text):
                self.assertNotIn("close", read(text).text)

    def test_other_words_for_windows(self) -> None:
        for text, meant in (("bring the notepad to the front", "switch to"), ("pull up notepad", "switch to"), ("I want to see Notepad", "switch to"), ("put notepad away", "minimize"), ("send Chrome down to the taskbar", "minimize"), ("I'm finished with this tab, close it", "close this tab")):
            with self.subTest(text):
                self.assertTrue(read(text).text.startswith(meant), read(text).text)


class Places(unittest.TestCase):
    def test_what_is_meant(self) -> None:
        for said, wanted in (("the button next to cancel on the right", [14]), ("the button to the left of cancel", [12]), ("the edit button next to garden room", [4]), ("the details button in the same row as lake room", [2]), ("the box under remarks", [11]),
                             ("the box next to city", [9]), ("the second box", [9]), ("the last box", [11]), ("the button at the top right", [15]), ("the bottom left button", [12]), ("the button next to cancel", [12, 14])):  # fmt: skip
            with self.subTest(said):
                self.assertEqual(sorted(at(said)), wanted)

    def test_only_the_best_fitting_landmark_counts(self) -> None:
        page = [spot("Lowest price", "text", 20, 100), spot("", "edit", 20, 125, near="Lowest price"), spot("Highest price", "text", 20, 170), spot("", "edit", 20, 195, near="Highest price"),
                spot("Tea kettle", "text", 300, 100), spot("Wall clock", "text", 300, 140), spot("Add", "button", 1400, 100), spot("Add", "button", 1400, 140)]  # fmt: skip
        for said, wanted in (("the box below highest price", 3), ("add next to tea kettle", 6), ("the add button in the row of wall clock", 7)):
            where = sight.described(said)
            assert where is not None
            self.assertEqual([page.index(s) for s in sight.choose(where, page, AREA, sense.fits)], [wanted], said)

    def test_words_read_off_the_picture_count_too(self) -> None:
        page = [spot("Lake room", "text", 20, 100), spot("Edit", "text", 220, 100), spot("Garden room", "text", 20, 150), spot("Edit", "text", 220, 150)]
        where = sight.described("the edit button next to garden room")
        assert where is not None
        self.assertEqual([page.index(s) for s in sight.choose(where, page, AREA, sense.fits)], [3])

    def test_what_is_not_here_is_not_replaced_by_something_that_sounds_a_little_like_it(self) -> None:
        things = [Thing("Facebook", "site"), Thing("WhatsApp", "site"), Thing("Add this page to favorites (Ctrl+D)", "control"), Thing("Back", "control")]
        common = frozenset("this week next month last year page my go to open face book".split())
        for loading in (False, True):
            world = World(things, "", True, common=common, loading=loading)
            for said in ("go to this week", "open this week", "go to next month"):
                self.assertFalse(read(said, world).sure, said)
            self.assertNotIn("favorites", read("go to my page", world).text)
            self.assertEqual(read("go to face book", world).text, "open Facebook")

    def test_two_steps_with_a_place(self) -> None:
        self.assertEqual(read("go to the last box and type thank you", SEEN).text, 'click "Remarks" then type thank you')
        done = instant.parse('type "hello" in the "City" field then press enter') or []
        self.assertEqual([(c.action, c.args.get("text")) for c in done], [("type_in", "hello"), ("press", None)])

    def test_another_one_instead(self) -> None:
        world = World(SEEN.things, "", True, typed="maple", spots=SEEN.spots, area=AREA)
        self.assertEqual(read("no the last box", world).text, 'click "Remarks"')

    def test_names_are_no_places(self) -> None:
        for said in ("Save", "the Save button", "Top stories", "Next", "the first video", "Sign in with Google", "Log in", "All about birds"):
            self.assertIsNone(sight.described(said), said)

    def test_an_instruction_with_a_place(self) -> None:
        for text, meant in (("type mysore in the second box", 'type "mysore" in the "City" field'), ("write hello in the box under remarks", 'type "hello" in the "Remarks" field'), ("in the box next to name type maple", 'type "maple" in the "Name" field'),
                            ("click the button to the right of cancel", 'click "Next"'), ("click the edit button next to garden room", 'click "edit button next to garden room"'), ("where is the button left of cancel", 'where is "Back"')):  # fmt: skip
            with self.subTest(text):
                self.assertEqual(read(text, SEEN).text, meant)
                self.assertIsNotNone(instant.parse(meant))

    def test_a_place_that_is_not_there_is_no_name_that_sounds_like_it(self) -> None:
        self.assertLess(read("click the button next to the banana", SEEN).score, sense.MAYBE)
        self.assertEqual(at("the button next to the banana"), [])

    def test_words_about_boxes_are_still_typed(self) -> None:
        self.assertIsNone(sight.words_and_place("I put the keys in the box"))
        self.assertEqual(read("type I put the keys in the box", SEEN).text, "type I put the keys in the box")

    def test_colours(self) -> None:
        image = Image.new("RGB", (300, 60), "white")
        for i, colour in enumerate(("#1a7f37", "#c62828", "#1a56c4", "#ffd700", "#dddddd")):
            image.paste(colour, (i * 60, 0, i * 60 + 50, 40))
        self.assertEqual([sight.colour_of(image, Rect(100, 100, 400, 160), Rect(100 + i * 60, 100, 150 + i * 60, 140)) for i in range(5)], ["green", "red", "blue", "yellow", "grey"])


class Boxes(unittest.TestCase):
    def boxes(self) -> list[Element]:
        return [Element(1, "edit", "", Rect(120, 100, 320, 126), editable=True), Element(2, "edit", "", Rect(480, 100, 680, 126), editable=True), Element(3, "edit", "", Rect(20, 180, 320, 206), editable=True), Element(4, "checkbox", "", Rect(20, 240, 36, 256))]

    def test_the_words_beside_a_box_name_it(self) -> None:
        found = self.boxes()
        sight.label_boxes(found, [(Rect(20, 103, 90, 123), "Guest name:"), (Rect(400, 103, 470, 123), "City *"), (Rect(20, 155, 120, 175), "Remarks"), (Rect(42, 240, 160, 256), "Breakfast"), (Rect(20, 20, 200, 50), "New guest")])
        self.assertEqual([e.near for e in found], ["Guest name", "City", "Remarks", "Breakfast"])

    def test_the_words_of_another_box_do_not_count(self) -> None:
        found = self.boxes()[:2]
        sight.label_boxes(found, [(Rect(20, 103, 90, 123), "Guest name")])
        self.assertEqual([e.near for e in found], ["Guest name", ""])

    def test_secrets_stay_refused(self) -> None:
        box = Element(1, "edit", "", Rect(120, 100, 320, 126), editable=True, near="Card number")
        self.assertEqual(safety.for_typing(box, "1234").level, safety.Level.REFUSE)

    def test_words_that_are_made_for_a_box(self) -> None:
        name, mail, phone = (Element(i, "edit", n, Rect(0, 0, 9, 9), editable=True) for i, n in enumerate(("Name", "Email address", "Mobile number")))
        self.assertIs(sight.suits("maple@example.com", [name, mail, phone]), mail)
        self.assertIs(sight.suits("+91 98765 43210", [name, mail, phone]), phone)
        self.assertIsNone(sight.suits("Maple", [name, mail, phone]))


class Questions(unittest.TestCase):
    def test_what_is_asked(self) -> None:
        for text, about in (("What do you see?", "whole"), ("what's on my screen", "whole"), ("which app is this", "whole"), ("which windows are open", "windows"), ("what tabs are open", "tabs"), ("which buttons are here", "buttons"), ("what boxes can I fill", "boxes"),
                            ("Can you see the browser?", "thing"), ("is Chrome open", "thing"), ("is there a save button", "thing")):  # fmt: skip
            with self.subTest(text):
                self.assertEqual(getattr(sight.question(text), "about", None), about)

    def test_other_questions_are_left_to_the_conversation(self) -> None:
        for text in ("how are you", "what do you think", "what is the capital of France", "can you hear me", "who are you"):
            self.assertIsNone(sight.question(text), text)
        for text in ("can you see the future", "is there a god", "is there life on mars"):
            asked = sight.question(text)
            self.assertFalse(asked and (asked.certain or asked.opened), text)


class Guessing(unittest.TestCase):
    def test_what_one_does_with_such_a_thing(self) -> None:
        for text, meant, sure in (("could we maybe go over to the compose thing", 'click "Compose"', True), ("let us work with notepad again", 'switch to "Notepad"', True), ("the subject of all this", 'click "Subject"', False)):
            with self.subTest(text):
                found = sense.guess(text, WORLD)
                assert found is not None
                self.assertEqual((found[0].text.lower(), found[1]), (meant.lower(), sure))

    def test_closing_is_never_a_sure_guess(self) -> None:
        found = sense.guess("notepad has to be shut finally", WORLD)
        assert found is not None
        self.assertFalse(found[1])

    def test_a_no_and_unknown_things_are_not_guessed(self) -> None:
        self.assertIsNone(sense.guess("do not open notepad", WORLD))
        self.assertIsNone(sense.guess("the weather is lovely in the hills", WORLD))


def window(hwnd: int, title: str, process: str) -> WindowInfo:
    return WindowInfo(hwnd, title, "Window", process, hwnd)


class InTheAgent(unittest.TestCase):
    def setUp(self) -> None:
        self.host = base.FakeHost()
        self.asked: list[str] = []
        self.answer: str | None = None
        self.host.ask = lambda question: (self.asked.append(question), self.answer)[1]  # type: ignore[method-assign]
        self.host.target_window = lambda: 1  # type: ignore[method-assign]
        self.agent = agent_module.Agent(Settings(), self.host)
        self.did: list[tuple[str, Any]] = []
        self.windows = [window(1, "Inbox - Maple mail - Google Chrome", "chrome.exe"), window(2, "main.py - Visual Studio Code", "code.exe")]
        self.seen = base.observation(elements=[Element(1, "button", "Compose", Rect(20, 80, 120, 110)), Element(2, "edit", "", Rect(500, 80, 700, 110), editable=True, near="Subject"), Element(3, "button", "Minimize", Rect(1800, 0, 1840, 30)), Element(4, "document", "Maple mail", Rect(0, 60, 1900, 1000)), Element(5, "link", "Drafts", Rect(20, 200, 120, 230))])
        for name, value in (("_execute", lambda action, args, *_: self.did.append((action, args)) or f"did {action}"), ("look", lambda fresh=False: WORLD), ("_locked", lambda _: ""), ("_focus_target", lambda: None),
                            ("_windows", lambda: self.windows), ("_try_to_see", lambda *_, **__: self.seen), ("_observe", lambda: self.seen)):  # fmt: skip
            setattr(self.agent, name, value)
        for patch in (mock.patch.object(agent_module.brain, "installed", return_value=False), mock.patch.object(agent_module, "write_log"), mock.patch.object(product, "ONLINE_AI", False)):
            patch.start()
            self.addCleanup(patch.stop)

    def say(self, text: str) -> str:
        self.did.clear()
        self.asked.clear()
        return self.agent.run(self.agent.heard([text]).text, Control(), spoken=True).summary

    @mock.patch("skyagent.ocr.lines", return_value=[])  # not what is really on this screen
    def test_it_tells_what_it_sees(self, _: object) -> None:
        whole = self.say("What do you see?")
        for part in ("Chrome", "Inbox", "Compose", "Subject", "Visual Studio Code"):
            self.assertIn(part, whole)
        self.assertNotIn("Minimize", whole)
        self.assertEqual(self.say("Can you see the browser?"), "Yes, Chrome is open, in front: “Inbox - Maple mail”.")
        self.assertIn("Yes, I see “Compose” at the top left", self.say("is there a compose button"))
        self.assertIn("No, I do not see “save”", self.say("can you see the save button"))
        self.assertIn("No, I do not see “calculator”", self.say("is calculator open")) if self.agent.app_index.find("calculator") else None
        self.assertEqual(self.did, [])

    def test_the_two_sentences(self) -> None:
        self.say("I'll just minimize the browser")
        self.assertEqual((self.asked, self.did), ([], [("window", {"do": "minimize", "name": "the browser"})]))
        self.answer = "no"
        self.say("Can just remove the VS code")
        self.assertEqual((len(self.asked), self.did), (1, []))
        self.answer = "yes"
        self.say("Can just remove the VS code")
        self.assertEqual((len(self.asked), [a for a, _ in self.did]), (1, ["close_app"]))

    def test_do_it_by_yourself_repeats_the_wish(self) -> None:
        self.say("minimize Chrome")
        self.say("Please do it by yourself right")
        self.assertEqual([a for a, _ in self.did], ["window"])

    def test_a_guess_is_done_or_asked(self) -> None:
        self.say("could we maybe go over to the compose thing")
        self.assertEqual((self.asked, [a for a, _ in self.did]), ([], ["click_name"]))
        self.answer = "no"
        self.say("notepad has to be shut finally")
        self.assertEqual((len(self.asked), self.did), (1, []))

    def test_the_browser_is_a_window(self) -> None:
        found = apps.find_window("the browser", self.windows)
        self.assertEqual(found and found.hwnd, 1)

    def test_the_likeliest_box(self) -> None:
        boxes = [Element(1, "edit", "Name", Rect(0, 0, 200, 30), "Maple", editable=True), Element(2, "edit", "City", Rect(0, 50, 200, 80), "Pune", editable=True), Element(3, "edit", "Remarks", Rect(0, 100, 200, 130), editable=True)]
        with mock.patch("skyagent.writing.winapi.cursor_pos", return_value=(900, 900)):
            self.assertIs(self.agent._likeliest(boxes, "hello", self.seen), boxes[2])  # the only one that is still empty
            boxes[1].value = None
            self.assertIsNone(self.agent._likeliest(boxes, "hello", self.seen))  # two: the user is asked
        with mock.patch("skyagent.writing.winapi.cursor_pos", return_value=(50, 60)):
            self.assertIs(self.agent._likeliest(boxes, "hello", self.seen), boxes[1])  # the pointer is on it

    def test_a_page_that_is_still_loading(self) -> None:
        world = World([Thing("Maple Leaf", "profile"), Thing("New tab", "control")], "", True, loading=True)
        self.assertFalse(read("click maple lief", world).sure)  # it may be on the page: asked, not opened elsewhere
        self.seen.elements[:] = self.seen.elements[2:3]
        with mock.patch("skyagent.inputs.Control.sleep"), self.assertRaises(LookupError):
            self.agent._do_click_nth({"what": "link", "n": 1}, agent_module.TurnContext(self.seen), Control())

    def test_a_typed_instruction_keeps_its_words(self) -> None:
        setattr(self.agent, "look", lambda fresh=False: SEEN)
        self.assertEqual(self.agent._typed_task("type whatsup in the box under remarks"), 'type "whatsup" in the "Remarks" field')
        self.assertEqual(self.agent._typed_task("type sit in the garden"), "type sit in the garden")


if __name__ == "__main__":
    unittest.main()
