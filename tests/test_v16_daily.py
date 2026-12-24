"""Everyday words, and the sound told exactly."""

from __future__ import annotations

import itertools
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock

import tests  # noqa: F401
from skyagent import agent as agent_module
from skyagent import daily, editing, files, instant, letters, sayings, sense, sound
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.safety import Unverified
from skyagent.sound import Playing
from tests.test_offline import FakeHost


def meant(text: str) -> list[tuple[str, Any]] | None:
    commands = instant.parse(text)
    return None if commands is None else [(c.action, next(iter(c.args.values()), "")) for c in commands]


class Sayings(unittest.TestCase):
    def test_sound(self) -> None:
        for text, want in (("mute", ("mute", True)), ("unmute the laptop", ("mute", False)), ("turn the sound back on", ("mute", False)), ("pause the music", ("media", "pause")), ("stop the music", ("media", "pause")),
                           ("continue the music", ("media", "play")), ("skip this song", ("media", "next")), ("play the previous song", ("media", "previous")), ("what song is this", ("media", "name")), ("it is too loud", ("press", "volumedown"))):  # fmt: skip
            self.assertEqual(meant(text), [want], text)

    def test_other_things_are_not_taken_for_it(self) -> None:
        for text in ("continue", "resume", "play again", "skip this question", "change this", "stop the download", "turn the page back on its side", "the video that I made is too long", "next video call with Maple"):
            self.assertIsNone(sayings.meant(text), text)

    def test_one_verb_for_several_names(self) -> None:
        self.assertEqual(meant("open Notepad and Calculator"), [("open_app", "Notepad"), ("open_app", "Calculator")])
        self.assertEqual(meant("open Gmail and after that the calculator"), [("open_app", "Gmail"), ("open_app", "calculator")])
        for one in ("open Salt and Pepper", "open Notepad, what's my name?", "close it and go home", "open Gmail and read the first mail"):
            self.assertEqual(sayings.spread(one), "", one)

    def test_the_reason_is_no_instruction(self) -> None:
        self.assertEqual(sayings.wish_behind("the computer is slow, show me the task manager"), "show me the task manager")
        self.assertEqual(sayings.wish_behind("I want to change my wifi, open that setting"), "open wifi settings")
        self.assertEqual(sayings.wish_behind("I have a file on the desktop, open it"), "")

    def test_a_calendar_counts(self) -> None:
        self.assertEqual(sayings._days_until("how many days until New Year", date(2026, 12, 24)), "8 days until Friday, 1 January 2027")
        self.assertEqual(sayings._days_until("how many days are left till Christmas", date(2026, 12, 24)), "1 day until Friday, 25 December 2026")
        self.assertEqual(sayings._days_until("how many days until my exam", date(2026, 12, 24)), "")

    def test_a_clear_sentence_is_not_asked_about(self) -> None:
        world = sense.World([])
        for text in ("unmute", "open the Wikipedia website", "it is too loud"):
            self.assertEqual(sense.read([text], world), sense.Reading(text, 1.0))

    def test_side_by_side(self) -> None:
        self.assertEqual(sayings.beside("open YouTube and Gmail side by side"), ("YouTube", "Gmail"))
        self.assertIsNone(sayings.beside("open YouTube and Gmail"))

    def test_an_app_between_the_person_and_the_message(self) -> None:
        note = letters.message("send Maple a WhatsApp message that I am on my way")
        assert note is not None
        self.assertEqual((note.person, note.text, note.app.lower()), ("Maple", "I am on my way", "whatsapp"))

    def test_text_that_is_there_already(self) -> None:
        for text in ("fix the spelling mistakes", "make this shorter", "correct the grammar"):
            edits = editing.understood(text, editing.Now())
            assert edits is not None and edits[0].part is not None
            self.assertEqual((edits[0].do, edits[0].part.what, edits[0].part.how), ("reword", "all", "here"), text)
        for text in ("make this better", "make it bigger", "fix it"):
            self.assertIsNone(editing.understood(text, editing.Now()), text)
        edits = editing.understood("open Notepad and write milk, eggs and bread", editing.Now())
        assert edits is not None
        self.assertEqual((edits[0].do, edits[0].text, edits[0].place), ("write", "milk, eggs and bread", "notepad"))


class Files(unittest.TestCase):
    def test_which_file(self) -> None:
        for text, do, what, new in (("rename the file notes.txt to old notes.txt", "rename_one", "notes.txt", "old notes.txt"), ("find my resume", "find", "", "resume"), ("where did I save the budget file", "find", "", "budget file")):
            wish = files.wish(text)
            assert wish is not None, text
            self.assertEqual((wish.do, wish.what, wish.pattern), (do, what, new), text)
        for text in ("find the file", "where did I put my keys", "rename the channel to Maple"):
            self.assertIsNone(files.wish(text), text)

    def test_by_name(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "in").mkdir()
            for name in ("notes.txt", "in/plan.docx", "my notes.txt"):
                (root / name).write_text("x")
            self.assertEqual([p.name for p in files.by_name("notes", [root])], ["notes.txt"])
            self.assertEqual([p.name for p in files.by_name("Plan.docx", [root])], ["plan.docx"])


class Player(daily.Daily):
    """The agent, with a player that answers like Windows."""

    def __init__(self, *states: list[Playing] | None) -> None:
        self.states, self.asked, self._played = list(states), [], ("", "", [])

    def __call__(self) -> Any:
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def tell(self, do: str) -> tuple[str, list[str], list[str]]:
        told: list[str] = []
        control = mock.Mock(spec=Control)
        with mock.patch.object(sound, "players", self), mock.patch.object(sound, "media", lambda d: told.append(d) or True), mock.patch.object(daily.inputs, "press") as press:
            said = self._do_media({"do": do}, None, control)
        return said, told, [c.args[0] for c in press.call_args_list]


ONE, TWO = Playing("Mango Song", "Maple Leaf", "spotify", True), Playing("Goat Song", "Maple Leaf", "spotify", True)
HELD = Playing("Mango Song", "Maple Leaf", "spotify", False)


class Sound(unittest.TestCase):
    def test_pause_never_starts_the_music(self) -> None:
        self.assertEqual(Player([HELD]).tell("pause"), ("nothing is playing now", [], []))
        self.assertEqual(Player([ONE], [HELD]).tell("pause"), ("paused", ["pause"], []))

    def test_play_never_pauses_it(self) -> None:
        self.assertEqual(Player([ONE]).tell("play"), ("“Mango Song” by Maple Leaf is playing already", [], []))
        self.assertEqual(Player([HELD], [ONE]).tell("play")[1:], (["play"], []))

    def test_next_says_what_plays_now(self) -> None:
        self.assertEqual(Player([ONE], [ONE], [TWO]).tell("next")[0], "now playing “Goat Song” by Maple Leaf")

    def test_what_did_not_happen_is_not_said(self) -> None:
        with mock.patch.object(daily.time, "monotonic", side_effect=[0.0, 1.0, 9.0]), self.assertRaises(Unverified):
            Player([ONE]).tell("pause")

    def test_nothing_is_open(self) -> None:
        with self.assertRaisesRegex(LookupError, "no music or video is open"):
            Player([]).tell("play")

    def test_a_windows_that_cannot_tell_gets_the_key(self) -> None:
        self.assertEqual(Player(None).tell("next")[2], ["nexttrack"])

    def test_mute_is_not_turned_round(self) -> None:
        with mock.patch.object(sound, "mute", return_value=False) as mute, mock.patch.object(daily.inputs, "press") as press:
            self.assertEqual(Player([])._do_mute({"on": False}, None, mock.Mock()), "the sound is on")
        mute.assert_called_once_with(False)
        press.assert_not_called()

    def test_quiet_while_the_user_speaks_and_then_as_before(self) -> None:
        class Loud:
            def __init__(self, at: float) -> None:
                self.at = at

            def GetMasterVolume(self) -> float:
                return self.at

            def SetMasterVolume(self, at: float, _: None) -> int:
                self.at = at
                return 0

        music, moved = Loud(0.8), Loud(0.5)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(sound, "_programs", lambda: iter([("a", 1, music), ("b", 2, moved)])):
            note = Path(folder) / "quiet.json"
            hush = sound.Hush(note)
            hush.quiet()
            hush.quiet()  # twice is not twice as quiet
            self.assertAlmostEqual(music.at, 0.8 * sound.LOW)
            self.assertEqual(json.loads(note.read_text()), {"a": 0.8, "b": 0.5})
            moved.at = 0.9  # the user did that
            hush.back()
            self.assertEqual((music.at, moved.at, note.exists(), hush.on), (0.8, 0.9, False, False))
            note.write_text('{"a": 0.8}')
            music.at = 0.8 * sound.LOW
            sound.Hush(note).after_a_crash()
            self.assertEqual((music.at, note.exists()), (0.8, False))


class SecondList(unittest.TestCase):
    def test_more_everyday_wordings(self) -> None:
        for words, action, details in (
            ("full volume please", "volume", {"percent": 100}), ("put the volume at half", "volume", {"percent": 50}), ("lower the volume a little bit", "press", {"keys": "volumedown", "times": 5}),
            ("make the text on this page bigger", "press", {"keys": "ctrl+plus", "times": 3}), ("search this page for the word refund", "find_on_page", {"text": "refund"}), ("I closed a tab by mistake, bring it back", "press", {"keys": "ctrl+shift+t"}),
            ("find a petrol pump near me", "open_url", {"url": "https://www.google.com/maps/search/petrol+pump+near+me", "browser": None}), ("how do I cook pasta, search it online", "web_search", {"query": "how do I cook pasta", "browser": None}),
            ("take a screenshot", "screenshot", {}), ("capture the screen", "screenshot", {}), ("take a screenshot of a part of the screen", "press", {"keys": "win+shift+s"}), ("how much battery do I have left", "tell", {"what": "battery"}), ("I need Excel", "open_app", {"name": "Excel"}),
        ):  # fmt: skip
            found = instant.parse(words)
            self.assertEqual([(c.action, c.args) for c in found or []], [(action, details)], words)
        self.assertIsNone(sayings.meant("make the photo bigger"))
        self.assertEqual(sayings.spread("I need help"), "")
        self.assertEqual(sayings.wish_behind("I can't hear anything, turn it up"), "turn it up")

    def test_a_screenshot_is_only_said_to_be_there_when_it_is(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            shots = Path(folder) / "Screenshots"
            shots.mkdir()
            agent = agent_module.Agent(Settings(), FakeHost(True))
            with mock.patch.object(daily.files, "place", return_value=Path(folder)), mock.patch.object(daily.inputs, "press", side_effect=lambda *_: (shots / "Screenshot (1).png").write_bytes(b"x")) as press:
                (shots / "desktop.ini").write_text("x")  # Windows puts it there the first time
                self.assertIn("Screenshot (1).png", agent._do_screenshot({}, None, Control()))
                press.side_effect = lambda *_: (shots / "other.ini").write_text("x")
                with mock.patch.object(daily.time, "monotonic", side_effect=itertools.count(0.0, 3.0)), self.assertRaises(Unverified):
                    agent._do_screenshot({}, None, Control())

if __name__ == "__main__":
    unittest.main()
