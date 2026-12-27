"""Version 0.15: two hearings are weighed against the screen, and what is unclear is guessed or asked, never just done."""

from __future__ import annotations

import time
import unittest
from array import array
from typing import Any
from unittest import mock

from skyagent import agent as agent_module
from skyagent import ears, guess, jobs, sense, taskbrain
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.sense import SURE, Thing, World
from tests import test_offline as base

COMMON = frozenset("open close click the from to in box type choose answer skip your some is next page a an bus book on find of write play search for send time look back no pad cat different".split())


def world(*names: str, fields: tuple[str, ...] = (), browser: bool = True) -> World:
    things = [*(Thing(n, "control") for n in names), *(Thing(n, "field") for n in fields), Thing("Notepad", "app"), Thing("Spotify", "app"), Thing("Google Chrome", "window")]
    return World(things, "", browser, "", COMMON)


BUS = world("Search buses", "Udupi", "Bangalore", "Lower deck", "View seats", fields=("From", "To"))
QUIZ = world("Primary key", "Foreign key", "Unique index", "Previous", "Next question", "Clear answer", "Skip ad", fields=("Your answer",))


class TwoHearings(unittest.TestCase):
    def read(self, here: World, *heard: str) -> sense.Reading:
        with mock.patch.object(sense.spelling, "available", return_value=False):
            return sense.read(list(heard), here)

    def test_the_name_of_one_and_the_rest_of_the_other(self) -> None:
        for heard in (("Type UDP in the from box.", "Type Udupi in the From Barks."), ("Type Udubi in different box.", "Type Udupi in the from box.")):
            self.assertEqual(self.read(BUS, *heard).text, 'type "Udupi" in the "From" field', heard)

    def test_the_words_of_a_field_called_to(self) -> None:
        self.assertEqual(self.read(BUS, "Type Bangalore into box", "Type Bangalore into box.").text, 'type "Bangalore" in the "To" field')

    def test_nothing_in_common_is_asked(self) -> None:
        reading = self.read(world("Compose"), "Open no pad", "Open no cat.")
        self.assertFalse(reading.sure)
        self.assertIn("open Notepad", (reading.text, *reading.choices))

    def test_the_whole_name_was_said(self) -> None:
        for said, name in (("skip the ad", "Skip ad"), ("clear the answer", "Clear answer"), ("go to the previous question", "Previous"), ("the answer is unique index. Click it.", "Unique index"), ("the second one is right, choose foreign key", "Foreign key")):
            reading = self.read(QUIZ, said)
            self.assertEqual((reading.text, reading.sure), (f'click "{name}"', True), said)

    def test_and_what_is_not_an_instruction_for_that(self) -> None:
        for said in ("I don't think it is unique index, click it", "the answer is not foreign key", "go to the previous tab"):
            self.assertNotIn("click", self.read(QUIZ, said).text.split(" ")[0] if "click it" not in said else self.read(QUIZ, said).text.replace("click it", ""), said)

    def test_a_question_that_ends_in_an_instruction_is_a_job(self) -> None:
        self.assertTrue(jobs.is_job("which bus is the cheapest one after nine at night, open it"))
        self.assertFalse(jobs.is_job("which bus is the cheapest one"))
        self.assertFalse(jobs.is_job("what is the capital of India"))

    def test_odd_words_never_end_the_listening(self) -> None:
        """Every pair of these is put together; a mistake in there would stop the microphone."""
        some = ["", "Udupi", "Type Udupi", "the lower deck view seats", "Lower lower deck", "search buses in Udupi and Bangalore", "in the from box", "uh", "Type Type Type", "view"]
        for a in some:
            for b in some:
                self.read(BUS, a, b)


class TheFirstSoundIsLost(unittest.TestCase):
    def test_the_verb_it_was(self):
        here = World([Thing("YouTube Music", "app")], "", True, "", frozenset(["top", "the", "music", "roll", "down"]))
        with mock.patch.object(sense.spelling, "available", return_value=False):
            for heard, meant in (("Top the music", "stop the music"), ("ause the video", "pause the video"), ("Roll down", "scroll down")):
                got = sense.read([heard], here)
                self.assertEqual(got.text, meant)
                self.assertTrue(got.sure, heard)

    def test_nothing_is_typed_because_a_word_sounds_like_type(self):
        """Any words can be typed, so "type" always seems to fit: "Top the music" wrote "Youtube Music"."""
        here = World([Thing("YouTube Music", "app")], "text", True, "", frozenset(["top", "ten", "songs", "tope", "good", "morning"]))
        with mock.patch.object(sense.spelling, "available", return_value=False):
            for heard in ("top ten songs", "tope good morning"):
                got = sense.read([heard], here)
                self.assertFalse(got.sure and got.text.startswith("type"), got)
            self.assertTrue(sense.read(["tight good morning"], here).sure)  # known to be written for "type"


class NamesForTheRecogniser(unittest.TestCase):
    def test_short_names_whole_and_only_letters(self) -> None:
        told = ears.expected(["Udupi", "The Mango Song, funny comedy song", "42", "नमस्ते", "OK"]).split("/")
        self.assertEqual(told, ["Udupi", "udupi", "The Mango Song", "the mango song"])
        self.assertLessEqual(len(ears.expected(f"name {'abcdefghij'[i % 10]}{'klmnopqrst'[i // 10 % 10]}{'uvwxyzabcd'[i // 100]}" for i in range(900)).split("/")), 2 * ears.MOST_NAMES)

    def test_what_is_on_the_screen_comes_first_and_everyday_names_are_left_out(self) -> None:
        agent = agent_module.Agent(Settings(vocabulary="Mysore"), base.FakeHost(True))
        here = World([Thing("Notes Google", "app"), Thing("Google", "site"), Thing("WhatsApp", "app"), Thing("View seats", "control")], common=frozenset(["google"]))
        agent._common, agent._seen = here.common, (time.monotonic(), 1, "", here)
        self.assertEqual(agent.names_here(), ["Mysore", "View seats", "Notes Google", "WhatsApp"])


class Guessing(unittest.TestCase):
    @staticmethod
    def answer(meant: str, sure: bool = True, kind: str = "instruction") -> dict[str, Any]:
        return {"sounds_like": "", "meant": meant, "kind": kind, "sure": sure}

    def test_what_may_be_done_without_a_question(self) -> None:
        self.assertEqual(guess.check(["Open no pad", "Open no cat"], self.answer("open Notepad")), guess.Guess("open Notepad", True))
        for heard, meant, sure in ((["Open no pad"], "open Notepad", False), (["Closed the note bad"], "close Notepad", True)):
            found = guess.check(heard, self.answer(meant, sure))
            self.assertIsNotNone(found, meant)
            self.assertFalse(found.sure, meant)  # type: ignore[union-attr]

    def test_only_the_name_was_said(self) -> None:
        self.assertEqual(guess.check(["Dear Sita", "View santa"], self.answer("click View seats")), guess.Guess("click View seats", True))  # a button that buys or sends still asks by itself

    def test_a_short_guess_from_a_long_sentence_is_asked(self) -> None:
        self.assertEqual(guess.check(["This second one is right. Choose foreign means.", "The second one is what choose foreign key."], self.answer("Select the 'Foreign key' button.")), guess.Guess("Select the 'Foreign key' button", False))

    def test_made_up_or_no_instruction(self) -> None:
        self.assertIsNone(guess.check(["we should eat something"], self.answer("delete all emails")))
        self.assertIsNone(guess.check(["Open no pad"], self.answer("open Notepad", kind="talk")))
        self.assertIsNone(guess.check(["Open no pad"], self.answer("")))

    def ask(self, guessed: dict[str, Any] | Exception, answer: str) -> tuple[Any, list[str], list[str]]:
        """Something unclear is said; (the result, the questions to the user, what was opened)."""
        host = base.FakeHost(True)
        asked: list[str] = []
        opened: list[str] = []
        host.ask = lambda q: asked.append(q) or answer  # type: ignore[method-assign,func-returns-value]
        agent = agent_module.Agent(Settings(), host)
        here = world("Compose")
        mind = mock.Mock(online=False, title="made up")
        mind.decide.side_effect = [guessed]
        see = mock.Mock(texts=[], elements=[])
        with mock.patch.object(agent, "look", return_value=here), mock.patch.object(taskbrain, "choose", return_value=mind), mock.patch.object(agent, "_observe", return_value=see), \
                mock.patch.object(agent, "_words", return_value=[]), mock.patch.object(agent_module.aware.tasker, "view", return_value=mock.Mock(text=lambda: "screen")), \
                mock.patch.object(agent, "_do_open_app", side_effect=lambda args, *_: opened.append(args["name"]) or "opened it"), mock.patch.object(agent, "_focus_target"):  # type: ignore[func-returns-value]
            heard = agent.heard(["Open no pad", "Open no cat."])
            self.assertLess(heard.score, SURE)
            result = agent.run(heard.text, Control(), spoken=True)
        return result, asked, opened

    def test_a_clear_guess_is_done(self) -> None:
        _, asked, opened = self.ask(self.answer("open Notepad"), "no")
        self.assertEqual((asked, opened), ([], ["Notepad"]))

    def test_an_unsure_guess_is_the_first_in_the_question(self) -> None:
        _, asked, opened = self.ask(self.answer("open Notepad", sure=False), "1")
        self.assertIn("1. open Notepad", asked[0])
        self.assertEqual(opened, ["Notepad"])

    def test_without_an_answer_of_the_ai_the_user_is_asked_as_before(self) -> None:
        result, asked, opened = self.ask(taskbrain.GroqError("too slow"), "no")
        self.assertEqual((len(asked), opened, result.success), (1, [], False))


class Quickly(unittest.TestCase):
    """As soon as it is clear that a sentence is over, nobody waits any longer."""

    def test_a_whole_name_on_the_screen(self) -> None:
        agent = agent_module.Agent(Settings(), base.FakeHost(True))
        agent._seen = (time.monotonic(), 1, "", world("Home", "Next", "Next question"))
        self.assertTrue(agent.whole_name('click "Home"'))
        for more_may_come in ('click "Next"', 'click "Offers"', "open Spotify", "search for rain"):
            self.assertFalse(agent.whole_name(more_may_come), more_may_come)

    def test_some_quiet_behind_the_last_word(self) -> None:
        quiet, voice = array("h", [20, -20] * 2400), array("h", [4000, -4000] * 10_000)
        word = voice[:8000]
        for samples, longer in ((voice + quiet, 9600), (quiet + voice, 0), (word + quiet, 19_200)):  # a sound that was cut off is not repeated; one word gets quiet on both sides
            recogniser = mock.Mock()
            recogniser.create_stream.return_value.result.text = "Go back"
            self.assertEqual(ears.Ears._read(recogniser, samples), "Go back")
            self.assertEqual(len(recogniser.create_stream.return_value.accept_waveform.call_args[0][1]), len(samples) + longer)

    def test_the_same_recording_is_not_read_twice(self) -> None:
        quiet, voice = array("h", [20, -20] * 2400), array("h", [4000, -4000] * 4000)
        first = voice + quiet
        self.assertTrue(ears._only_quiet_since(first, first))
        self.assertTrue(ears._only_quiet_since(first, first + quiet))
        for other in (first + voice[:1600] + quiet, voice, quiet + first, first + quiet * 3):  # new words, shorter, another one, a long time after
            self.assertFalse(ears._only_quiet_since(first, other))


class AModelThatFalls(unittest.TestCase):
    def test_a_model_that_does_not_fit_on_the_graphics_card_is_told(self) -> None:
        mind = taskbrain.TaskBrain("qwen3.5:9b", False)
        for part, words in ((1.0, ""), (0.91, ""), (None, ""), (0.62, "Only 62%"), (0.0, "on the processor")):
            with mock.patch.object(taskbrain, "on_the_card", return_value=part):
                self.assertIn(words, taskbrain._speed(mind))
                self.assertEqual(bool(taskbrain._speed(mind)), bool(words))

    def test_one_more_try(self) -> None:
        mind = taskbrain.TaskBrain("qwen3.5:9b", False)
        with mock.patch.object(mind, "_laptop", side_effect=[taskbrain.Fell("EOF"), '{"answer": "yes"}']):
            self.assertEqual(mind.decide([{"role": "system", "content": "x"}], {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}, lambda: False), {"answer": "yes"})
        with mock.patch.object(mind, "_laptop", side_effect=[taskbrain.Fell("EOF"), taskbrain.Fell("EOF")]), self.assertRaises(taskbrain.GroqError):
            mind.decide([{"role": "system", "content": "x"}], {"type": "object", "properties": {}, "required": []}, lambda: False)


if __name__ == "__main__":
    unittest.main()
