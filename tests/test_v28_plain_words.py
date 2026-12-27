"""Plain orders are done at once: no AI for "please" and "this", no question for harmless things, and new words take the place of old ones."""

from __future__ import annotations

import threading
import unittest
from typing import Any
from unittest import mock

import tests  # noqa: F401
from skyagent import agent as am
from skyagent import aware, browsers, ears, instant, meant, names, safety, screen, ui
from skyagent.config import Settings
from skyagent.inputs import Control
from tests.test_offline import FakeHost


def parsed(text: str) -> list[tuple[str, dict[str, object]]] | None:
    commands = instant.parse(text)
    return [(c.action, c.args) for c in commands] if commands else None


class Reading(unittest.TestCase):
    def test_the_browser_of_somebody(self) -> None:
        for text, new in (("open the browser of Maple", False), ("Now open browser of Maple", False), ("open one more browser of Maple", True), ("open another browser with Maple", True), ("open a new browser window for Maple", True)):
            self.assertEqual(parsed(text), [("open_profile", {"name": "Maple", "browser": "", **({"new_window": True} if new else {})})], text)
        self.assertEqual(parsed("No, no, minimize this and open one more browser of Maple."), [("window", {"do": "minimize", "name": ""}), ("open_profile", {"name": "Maple", "browser": "", "new_window": True})])
        for text in ("open the browser", "open the browser for me", "open one more browser window"):
            self.assertEqual((parsed(text) or [("", {})])[0][0], "open_app", text)

    def test_small_words_around_an_order(self) -> None:
        for text in ("The scroll up", "to scroll up", "Uh, scroll up."):
            self.assertEqual(parsed(text), [("scroll", {"direction": "up"})], text)
        self.assertEqual(parsed("Okay, in the search bar, uh, please type lemon rice"), [("type_in", {"text": "lemon rice", "field": "search"})])
        self.assertEqual(parsed("type uh oh"), [("type", {"text": "uh oh"})])  # dictated words stay as they are

    def test_what_is_described_and_then_counted(self) -> None:
        for text in ("Okay, now click over the Maple Leaf YouTube video, first YouTube video.", "click over the first youtube video"):
            self.assertEqual(parsed(text), [("click_nth", {"n": 1, "what": "video"})], text)
        for text in ("click the button next to the first video", "tell me about the history of the first video"):
            self.assertNotEqual((parsed(text) or [("", {})])[0], ("click_nth", {"n": 1, "what": "video"}), text)

    def test_an_answer_or_something_new(self) -> None:
        for text, new in (("No, no, scroll down", "scroll down"), ("scroll down", "scroll down"), ("go back", "go back"), ("no, open Notepad", "open Notepad")):
            self.assertEqual(instant.instead(text), new, text)
        for text in ("no", "yes", "yes please", "Maple", "the first one", "two", "enter", "no the red one", "no, Maple Leaf"):
            self.assertEqual(instant.instead(text), "", text)
        self.assertEqual(instant.instead("no, open the second one", of_these=True), "")  # one of those that were listed


class Whole(unittest.TestCase):
    def setUp(self) -> None:
        self.a: Any = meant.Meant.__new__(meant.Meant)

    def test_no_ai_for_what_is_complete(self) -> None:
        for text in ("Please search it", "Yeah, down", "minimize this", "Okay, scroll down please", "Okay, in the search bar please type lemon rice", "now go back", "Close this browser", "open one more browser of Maple", "Okay, now click over the Maple Leaf video, first YouTube video."):
            self.assertTrue(self.a._plainly_said(text), text)

    def test_the_ai_still_reads_what_is_not(self) -> None:
        for text in ("I would like to see the cheaper ones first", "that one looks nice, get me it", "close this", "it is too dark for me"):
            self.assertFalse(self.a._plainly_said(text), text)


class Hearing(unittest.TestCase):
    def agent(self) -> Any:
        a: Any = am.Agent(Settings(), FakeHost(True))
        world = aware.World()
        a.look = lambda fresh=False: world
        a._said_in_passing = lambda text, certain=False: not a._plainly_said(text)  # a page is open, and an online AI is there
        self.addCleanup(a.close) if hasattr(a, "close") else None
        return a

    def test_the_recogniser_that_heard_a_command_is_believed(self) -> None:
        a = self.agent()
        for texts, command in ((["Oh no scroller", "Now scroll down."], "scroll"), (["It is corona.", "Scroll down."], "scroll"), (["Yeah, don't.", "Yeah, down."], "scroll"), (["Crawled on", "Crawl down"], "scroll")):
            found = parsed(a.heard(texts).text)
            self.assertEqual(found, [(command, {"direction": "down"})], texts)

    def test_a_long_sentence_is_taken_whole(self) -> None:
        good = "Okay, now click over the Maple Leaf YouTube video, first YouTube video."
        self.assertEqual(parsed(self.agent().heard(["Okay now click over the maple leaf a youtube video for shooter video", good]).text), [("click_nth", {"n": 1, "what": "video"})])

    def test_what_nobody_heard_as_a_command_goes_on(self) -> None:
        self.assertEqual(self.agent().heard(["which of them is the good one", "which of them is the good won"]).text, "which of them is the good one")

    def test_the_better_ears_on_a_laptop_with_eight_gigabytes(self) -> None:
        with mock.patch.object(ears, "memory_gb", return_value=7.7):
            self.assertEqual(ears.wanted(), ["large", ears.SECOND])


class Asking(unittest.TestCase):
    def test_nothing_is_asked_about_scrolling(self) -> None:
        for text, free in (("scroll down", True), ("volume up", True), ("close this tab", False), ("press enter", False), ("open Notepad", False)):
            self.assertEqual(am._costs_nothing(instant.parse(text)), free, text)
        self.assertFalse(am._costs_nothing(None))

    def test_a_new_order_takes_the_place_of_the_question(self) -> None:
        a: Any = am.Agent(Settings(), mock.Mock(ask=lambda q: "No, no, minimize this and open Notepad"))
        with self.assertRaises(safety.Instead) as new:
            a._ask_back("Shall I search the web for it?")
        self.assertIn("minimize this and open Notepad", str(vars(new.exception)) + str(new.exception))

    def test_an_unknown_name_is_asked_with_the_real_ones(self) -> None:
        places = [names.Place(n, "profile", f"Profile {i}", "chrome", (n,)) for i, n in enumerate(("Maple", "Birch"), 1)]
        asked: list[str] = []
        host = mock.Mock(ask=lambda q: asked.append(q) or "the second one")
        a: Any = am.Agent(Settings(), host)
        a._open_place = lambda place, new, control: f"{place.title} {new}"
        with mock.patch.object(names, "profiles", return_value=places), mock.patch.object(browsers, "exact_profiles", return_value=[]), mock.patch.object(a, "_browser_here", return_value=None), \
             mock.patch.object(browsers.apps, "preferred_browser", return_value="chrome"), mock.patch.object(browsers.apps.places, "find", return_value=None), mock.patch.object(a, "_windows", return_value=[]):
            self.assertEqual(a._do_open_profile({"name": "forty day", "new_window": True}, None, Control()), "Chrome profile “Birch” True")
            self.assertIn("Maple", asked[0])
            self.assertIn("forty day", asked[0])
            asked.clear()
            a.also_heard = ("open one more browser of forty day", "open one more browser of Maple")  # the other recogniser had the name
            self.assertEqual(a._do_open_profile({"name": "forty day"}, None, Control()), "Chrome profile “Maple” False")
            self.assertEqual(asked, [])


class Looking(unittest.TestCase):
    def test_a_lively_page_is_not_waited_for(self) -> None:
        for count, before, steady in ((412, 405, True), (412, 412, True), (3, 3, True), (412, 120, False), (30, 28, False), (2, 2, False), (50, -1, False)):
            self.assertEqual(screen._steady(count, before), steady, (count, before))
        self.assertEqual(screen._page_name("(12) Clip Tube"), screen._page_name("(9+) Clip Tube"))
        self.assertEqual(screen._page_name("Maple (3) Leaf"), "Maple (3) Leaf")


class InPlace(unittest.TestCase):
    def test_only_thinking_is_given_up(self) -> None:
        c = Control()
        self.assertFalse(c.replace())
        self.assertFalse(c.stopped)
        with c.wondering():
            self.assertTrue(c.replace())
        self.assertTrue(c.stopped and c.replaced)

    def routed(self, words: str, thinking: bool, changes: tuple[str, ...] = ()) -> tuple[Any, Control]:
        control = Control()
        app = mock.Mock(era=0, control=control, open_jobs=1, running="old words", ui_queue=mock.Mock())
        app.incoming.get.side_effect = [(words, True, None, 0), KeyboardInterrupt]
        app._beside.return_value = False
        app.agent.teaching, app.agent._changes, app.agent.aside.return_value = False, list(changes), None
        app.agent.about_text.return_value = False
        with control.wondering() if thinking else threading.Lock(), self.assertRaises(KeyboardInterrupt):
            ui.App._router(app)
        return app, control

    def test_new_words_do_not_wait_for_a_guess(self) -> None:
        for words, thinking, changes, given_up in (("scroll down", True, (), True), ("scroll down", False, (), False), ("and then scroll down", True, (), False), ("scroll down", True, ("typed",), False)):
            app, control = self.routed(words, thinking, changes)
            self.assertEqual(control.replaced, given_up, (words, thinking, changes))
            self.assertEqual(app.add_job.call_args[0][0].text, words)

    def test_a_breath_is_no_order(self) -> None:
        for text in ("oh", "uh", "huh", "hmm", "oh uh"):
            self.assertTrue(ui._A_BREATH.fullmatch(text), text)
        for text in ("ok", "no", "up", "one", "enter"):
            self.assertIsNone(ui._A_BREATH.fullmatch(text), text)


if __name__ == "__main__":
    unittest.main()
