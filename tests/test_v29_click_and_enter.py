""""Click" and "enter", however they are said, and a click that looks first and tells afterwards whether anything happened."""

from __future__ import annotations

import time
import unittest
from typing import Any
from unittest import mock

import tests  # noqa: F401
from PIL import Image

from skyagent import agent as am
from skyagent import aware, instant, meant, modes, sense, touch
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.winapi import Rect
from tests import test_offline
from tests.test_offline import FakeHost, element, observation


def parsed(text: str) -> list[tuple[str, dict[str, object]]] | None:
    commands = instant.parse(text)
    return [(c.action, c.args) for c in commands] if commands else None


class Words(unittest.TestCase):
    def test_a_key_whatever_verb_it_is_said_with(self) -> None:
        for text in ("enter", "press enter", "enter it", "hit the enter", "press on enter", "do enter", "press enter key", "now press enter", "press return"):
            self.assertEqual(parsed(text), [("press", {"keys": "enter"})], text)
        for text in ("click enter", "click on enter", "tap enter", "press the enter button", "click the enter button", "enter button"):
            self.assertEqual(parsed(text), [("press", {"keys": "enter", "named": "enter"})], text)  # if there is a button "Enter", it is that one
        for text, keys in (("arrow down", "down"), ("press down arrow", "down"), ("escape", "escape"), ("control c", "ctrl+c"), ("press space bar", "space")):
            self.assertEqual(parsed(text), [("press", {"keys": keys})], text)

    def test_okay_can_be_a_button(self) -> None:
        for text in ("click ok", "click okay", "Click on okay.", "press the OK button"):
            self.assertEqual(parsed(text), [("click_name", {"name": "OK", "kind": ""})], text)
        self.assertEqual(parsed("scroll down okay"), [("scroll", {"direction": "down"})])

    def test_a_click_where_the_mouse_is(self) -> None:
        for text, button in (("click", "left"), ("left click", "left"), ("click again", "left"), ("click twice", "double"), ("double click on it", "double"), ("right click on this", "right"), ("click the picture", "left")):
            self.assertEqual(parsed(text), [("click_here", {"button": button})], text)
        for text in ("click it", "click on this", "click that"):
            self.assertTrue(meant.Meant.__new__(meant.Meant)._plainly_said(text), text)
        for text in ("click home", "click on Maple Leaf", "click the first link"):
            self.assertNotEqual((parsed(text) or [("", {})])[0][0], "click_here", text)

    def test_the_ends_of_forms(self) -> None:
        self.assertEqual(parsed("submit it"), [("click_name", {"name": "submit", "kind": ""})])
        self.assertEqual(parsed("click next"), [("click_name", {"name": "next", "kind": ""})])
        self.assertEqual(parsed("type hello and enter"), [("type", {"text": "hello"}), ("press", {"keys": "enter"})])
        self.assertEqual(parsed("type enter the hall"), [("type", {"text": "enter the hall"})])


class Sound(unittest.TestCase):
    def test_a_short_order_that_was_misheard(self) -> None:
        here = aware.World()
        for heard, meaning in ((["Press and die.", "Press and day."], "press enter"), (["Click and go", "Click and done."], "press enter"), (["Grass escape", "Brass Escape."], "press escape"), (["Press Enday."], "press enter")):
            reading = sense.read(heard, here)
            self.assertEqual((reading.text, reading.sure), (meaning, True), heard)

    def test_other_words_stay_what_they_are(self) -> None:
        here = aware.World()
        for text in ("Great", "Thanks.", "Hello.", "Okay.", "Either.", "Stop.", "Play.", "Correct", "Never mind", "Perfect"):
            self.assertEqual(sense._lone([text], here), None, text)
        self.assertEqual(sense.read(["Click okay."], here).text, "Click okay.")


def picture(change: tuple[int, int, int, int] | None = None) -> Image.Image:
    shot = Image.new("RGB", (200, 100), "white")
    if change:
        shot.paste((0, 0, 0), change)
    return shot


class Touch(unittest.TestCase):
    def watch(self, after: Image.Image, title: str = "Shop") -> bool:
        w = touch.Watch(5)
        with mock.patch.object(touch.winapi, "window_text", side_effect=["Shop", *[title] * 99]), mock.patch.object(touch.winapi, "window_rect", return_value=Rect(0, 0, 200, 100)), \
             mock.patch.object(touch.winapi, "root_window", side_effect=lambda h: h), mock.patch.object(touch.winapi, "foreground_window", return_value=5), \
             mock.patch.object(touch.screen, "grab", side_effect=[picture(), *[after] * 99]), mock.patch.object(touch, "own_places", return_value=[]):
            w.look()
            return w.changed(Control(), 0.1)

    def test_what_counts_as_an_answer(self) -> None:
        self.assertFalse(self.watch(picture()))
        self.assertFalse(self.watch(picture((50, 20, 52, 40))))  # the cursor blinks
        self.assertTrue(self.watch(picture((50, 20, 90, 40))))
        self.assertTrue(self.watch(picture(), "Shop - cart"))

    def test_it_goes_on_as_soon_as_something_changes(self) -> None:
        began = time.monotonic()
        with mock.patch.object(touch, "SEEN_SOON", 5):
            self.assertTrue(self.watch(picture((0, 0, 100, 100))))
        self.assertLess(time.monotonic() - began, 0.5)

    def test_what_lies_over_the_place(self) -> None:
        pids = {1: 10, 2: 20, 3: 10, 4: 99}
        for top, real, found in ((1, True, ""), (2, True, "Notes"), (2, False, ""), (3, True, ""), (4, True, "")):  # itself, another program, an unseen window, a menu of the same program, Sky
            with mock.patch.object(touch, "root_at", return_value=top), mock.patch.object(touch.winapi, "window_pid", side_effect=pids.get), mock.patch.object(touch.winapi, "own_process_id", return_value=99), \
                 mock.patch.object(touch.winapi.user32, "GetAncestor", return_value=0, create=True), mock.patch.object(touch.winapi.user32, "IsWindow", return_value=True, create=True), mock.patch.object(touch.winapi, "window_text", return_value="Notes"), mock.patch.object(touch.winapi, "is_app_window", return_value=real):
                self.assertEqual(touch.covered(5, 5, 1), found, (top, real))

    def test_my_own_window_steps_aside_and_comes_back(self) -> None:
        shown = {7: True}
        moves: list[tuple[int, int]] = []

        def show(hwnd: int, how: int) -> None:
            moves.append((hwnd, how))
            shown[hwnd] = how != 0

        with mock.patch.object(touch, "root_at", side_effect=lambda x, y: 7 if shown[7] else 1), mock.patch.object(touch, "_ours", side_effect=lambda h: h == 7), mock.patch.object(touch.winapi.user32, "ShowWindowAsync", side_effect=show, create=True):
            with touch.way_free(5, 5):
                self.assertFalse(shown[7])
        self.assertEqual(moves, [(7, 0), (7, 4)])


class InTheAgent(unittest.TestCase):
    screen: Any
    setUp = test_offline.AgentLoopTests.setUp  # its screen and its mouse that does nothing
    make: Any = test_offline.AgentLoopTests.make

    def run_it(self, text: str, changed: bool = True, over: str = "") -> tuple[str, Any]:
        a, host, _ = self.make([])
        a.look = lambda fresh=False: aware.World()
        with mock.patch.object(touch.screen, "grab", return_value=picture()), mock.patch.object(touch.Watch, "changed", return_value=changed), mock.patch.object(touch, "covered", return_value=over):
            try:
                return a.run(text, Control()).summary, host
            except LookupError as error:
                return str(error), host

    def clicks(self) -> int:
        return am.inputs.click.call_count  # type: ignore[attr-defined]

    def test_it_says_when_nothing_happened(self) -> None:
        self.screen.elements.append(element(9, "button", "Refresh"))
        self.assertNotIn("no change", self.run_it("click refresh")[0])
        self.assertIn("I see no change", self.run_it("click refresh", changed=False)[0])
        self.assertEqual(self.clicks(), 2)  # a button is not pressed twice by itself

    def test_one_look_is_enough_to_understand(self) -> None:
        self.screen.elements.append(element(9, "button", "Refresh"))
        with mock.patch.object(am.screen, "observe", side_effect=am.screen.observe) as looks, mock.patch.object(aware.winapi, "window_text", return_value=self.screen.window.title):
            self.run_it("click refresh")
        self.assertEqual(self.clicks(), 1)
        self.assertLessEqual(looks.call_count, 2)  # to understand it, and once more just before the click

    def test_an_old_look_is_not_used(self) -> None:
        a, _, _ = self.make([])
        a._remember_look(self.screen)
        window = self.screen.window.hwnd
        with mock.patch.object(aware.winapi, "window_text", return_value=self.screen.window.title):
            self.assertIs(a._just_seen(window), self.screen)
            self.assertIsNone(a._just_seen(window + 1))
            am.inputs.sent[0] += 1  # something was pressed since
            self.assertIsNone(a._just_seen(window))
            a._remember_look(self.screen)
            a._last_look = (time.monotonic() - 5, *a._last_look[1:])
            self.assertIsNone(a._just_seen(window))
            a._remember_look(self.screen)
        with mock.patch.object(aware.winapi, "window_text", return_value="Another page"):
            self.assertIsNone(a._just_seen(window))

    def test_a_button_with_exactly_this_name(self) -> None:
        self.screen.elements += [element(9, "button", "Refresh"), element(10, "link", "Notes"), element(11, "link", "Notes")]
        a, _, _ = self.make([])
        a._look_once = lambda: self.screen
        self.assertEqual(getattr(a._stands_there(["Click refresh.", "Click a fresh."]), "text", ""), 'click "refresh"')
        self.screen.elements += [element(12, "button", "Count 3"), element(13, "button", "Lamp one"), element(14, "button", "Lamp two")]
        self.assertEqual(getattr(a._stands_there(["Click count."]), "text", ""), 'click "Count 3"')
        self.assertIsNone(a._stands_there(["Click lamp"]))  # which of them?
        for text in ("click notes", "click refreshments", "right click refresh", "refresh"):  # two of them, another name, another button of the mouse, no click
            self.assertIsNone(a._stands_there([text]), text)

    def test_a_window_in_the_way_is_named(self) -> None:
        self.screen.elements.append(element(9, "button", "Refresh"))
        with mock.patch.object(am.background, "click", side_effect=am.background.NotPossible("no")):
            self.assertIn("“Notes” lies over it", self.run_it("click refresh", over="Notes")[0])
        with mock.patch.object(am.background, "click") as by_name:
            self.run_it("click refresh", over="Notes")
            by_name.assert_called_once()
        self.assertEqual(self.clicks(), 0)

    def test_enter_as_a_button_if_there_is_one(self) -> None:
        self.run_it("click enter")
        self.assertEqual((self.clicks(), am.inputs.press.call_args[0][0]), (0, "enter"))  # type: ignore[attr-defined]
        self.screen.elements.append(element(9, "button", "Enter"))
        self.run_it("click enter")
        self.assertEqual(self.clicks(), 1)

    def test_enter_goes_to_the_search_box_that_was_typed_in(self) -> None:
        box = element(1, "edit", "Search", editable=True)
        box.value = "lemon rice"
        a, _, _ = self.make([])
        seen = observation("chrome.exe", [box])
        a._typed_at = (box, seen.window.hwnd, time.monotonic())
        self.assertIs(a._left_box(seen), box)
        box.focused = True
        self.assertIsNone(a._left_box(seen))  # the cursor is there: only the key
        box.focused, a._typed_at = False, (box, seen.window.hwnd, time.monotonic() - 500)
        self.assertIsNone(a._left_box(seen))

    def test_a_click_at_the_mouse(self) -> None:
        with mock.patch.object(touch, "root_at", return_value=1234):
            self.run_it("click")
        self.assertEqual(self.clicks(), 1)
        a = am.Agent(Settings(), FakeHost(True))
        a.mode = modes.BACKGROUND
        with self.assertRaises(LookupError):
            a._do_click_here({}, None, Control())


if __name__ == "__main__":
    unittest.main()
