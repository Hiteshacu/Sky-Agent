"""Listening never falls behind, a refused key is told at once, and orders are understood in the way people really say them."""

from __future__ import annotations

import threading
import time
import unittest
from array import array
from dataclasses import replace
from typing import Any
from unittest import mock

import tests  # noqa: F401
from skyagent import editing, instant, letters, onsite, sayings, sense, taskbrain, ui, voice
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.voice import BLOCK
from tests import test_v34_like_a_person as before


def one(level: int) -> array[int]:
    return array("h", [level] * BLOCK)


class Listening(unittest.TestCase):
    """The words are looked at beside the microphone."""

    def setUp(self) -> None:
        self.cutter = voice.Segmenter(lambda block: max(block) > 60)
        self.go, self.seen, self.takes = threading.Event(), [], False
        self.looks = voice.Looks(self.cutter, self.early)
        self.addCleanup(self.looks.close)
        self.addCleanup(self.go.set)
        self.given: list[int] = []

    def early(self, samples: array[int], quiet: float) -> float:
        self.seen.append(sum(1 for s in samples if s == 1500) // BLOCK)
        self.go.wait(5)
        return 0.0 if self.takes and self.looks.claim() else voice.END_SILENCE

    def hear(self, voiced: int, quiet: int) -> None:
        for level in [1500] * voiced + [5] * quiet:
            whole = self.cutter.feed(one(level), 0.0)
            ends = whole is not None
            if whole is not None:
                whole = self.looks.ended(whole)
            elif self.cutter.check_now:
                self.looks.look()
            self.looks.answered()
            if ends and whole is not None:
                self.given.append(sum(1 for s in whole if s == 1500) // BLOCK)

    def wait(self) -> None:
        self.go.set()
        end = time.monotonic() + 5
        while (self.looks._running or self.looks._next or self.looks._work.is_set()) and time.monotonic() < end:
            time.sleep(0.005)

    def test_the_microphone_does_not_wait_for_a_slow_look(self) -> None:
        began = time.monotonic()
        self.hear(12, 14)
        self.assertLess(time.monotonic() - began, 1.0)  # the look takes as long as this test likes
        self.assertEqual(len(self.seen), 1)

    def test_speaking_on_during_a_slow_look_makes_two_sentences(self) -> None:
        blocks = int(voice.END_SILENCE / voice.BLOCK_SECONDS) + 3
        self.hear(12, blocks)
        self.hear(9, 3)
        self.assertEqual(self.given, [12])
        self.assertTrue(self.cutter.active)  # and the second one is being heard

    def test_a_short_breath_does_not_cut(self) -> None:
        self.hear(12, 5)
        self.hear(9, 3)
        self.assertEqual(self.given, [])

    def test_words_that_are_carried_out_are_not_given_away_again(self) -> None:
        self.takes = True
        self.hear(12, 12)
        self.wait()
        self.hear(0, 60)
        self.assertEqual(self.given, [])

    def test_who_speaks_on_is_not_carried_out_yet(self) -> None:
        self.takes = True
        self.hear(12, 5)
        self.cutter.feed(one(1500), 0.0)  # one more word begins before the look is done
        self.wait()
        self.looks.answered()
        self.hear(6, 1)
        self.assertTrue(self.cutter.active)
        self.assertEqual(sum(1 for s in self.cutter.so_far() or [] if s == 1500) // BLOCK, 19)


class RefusedKey(unittest.TestCase):
    def setUp(self) -> None:
        taskbrain._refused.clear()
        self.addCleanup(taskbrain._refused.clear)
        self.settings = Settings(task_ai="online", task_service="nvidia", nvidia_api_key="made-up-key")

    def test_it_is_known_for_this_key_only_and_not_for_ever(self) -> None:
        mind = taskbrain.choose(self.settings)
        assert mind is not None
        self.assertFalse(taskbrain.refused(self.settings))
        self.assertIsNotNone(taskbrain.talker(self.settings))
        taskbrain._refused[mind._base] = (mind._key, time.monotonic())
        self.assertTrue(taskbrain.refused(self.settings))
        self.assertIsNone(taskbrain.talker(self.settings))  # as if there was no online AI: the ways of the PC are used
        taskbrain._refused[mind._base] = ("another key", time.monotonic())
        self.assertFalse(taskbrain.refused(self.settings))
        taskbrain._refused[mind._base] = (mind._key, time.monotonic() - taskbrain.ONCE_MORE - 1)
        self.assertFalse(taskbrain.refused(self.settings))

    def test_the_words_name_the_service_and_never_the_key(self) -> None:
        mind = taskbrain.choose(self.settings)
        assert mind is not None
        line = str(mind._no_key())
        self.assertIn("NVIDIA does not accept your API key", line)
        self.assertIn("build.nvidia.com", line)
        self.assertNotIn("made-up-key", line)


class AsPeopleSayIt(unittest.TestCase):
    def does(self, words: str) -> list[tuple[str, dict[str, Any]]]:
        return [(c.action, c.args) for c in instant.parse(words) or ()]

    def test_praise_and_stutter_before_an_order(self) -> None:
        for words in ("Okay good now go go to Maple Leaf", "Great, now go to Maple Leaf", "Very good. Now please go to Maple Leaf"):
            self.assertEqual(self.does(words), self.does("go to Maple Leaf"), words)

    def test_a_long_order_in_one_breath(self) -> None:
        self.assertEqual([(a, g.get("text")) for a, g in self.does("Okay good. Now go to Maple Leaf and just type hi, this is a test and then click enter")],
                         [("switch_window", None), ("type", "hi, this is a test"), ("press", None)])

    def test_the_thing_first_and_then_what_to_do(self) -> None:
        for words, plain in (("the blue button, click on it", "click on the blue button"), ("Go to the Inbox icon, just click that", "click the Inbox icon"), ("the first video, open that", "open the first video")):
            self.assertEqual(self.does(words)[0], self.does(plain)[0], words)

    def test_again_is_no_part_of_the_name(self) -> None:
        for words in ("Open Notepad again", "open Notepad once more", "please open Notepad one more time"):
            self.assertEqual(self.does(words), [("open_app", {"name": "Notepad"})], words)

    def test_any_one_of_them(self) -> None:
        self.assertEqual(self.does("close one of the tabs"), self.does("close this tab"))
        self.assertEqual(self.does("close one of these compose windows")[0][0], "cancel_draft")

    def test_words_for_others_stay_as_they_are(self) -> None:
        for text in ("bye bye", "good now go go go", "uh oh", "that that is is", "close one of the tabs"):
            self.assertEqual(self.does(f"type {text}"), [("type", {"text": text})], text)
        self.assertEqual(self.does("type um Birch"), [("type", {"text": "Birch"})])
        self.assertEqual(sayings.straight("what is a tree"), "what is a tree")
        self.assertEqual(self.does("the answer is maple, click it"), [])  # no name of a thing

    def test_copy_what_was_written_and_paste_it_elsewhere(self) -> None:
        for words in ("All the text that you have written, copy that, open a new tab and paste the same text", "copy what you wrote, open a new tab and paste it"):
            self.assertEqual([e.do for e in editing.understood(words, editing.Now()) or []], ["copy", "do", "paste"], words)

    def test_a_slip_is_taken_back(self) -> None:
        for words, plain in (("open Word, no wait, open Excel", "open Excel"), ("open YouTube, sorry, I mean Gmail", "open Gmail"), ("scroll down, no, up", "scroll up"), ("open the calendar, uh, calculator I mean", "open the calculator"),
                             ("go to the second no wait the third tab", "go to the third tab")):
            self.assertEqual((self.does(words), instant.in_order(words)), (self.does(plain), plain), words)
        self.assertEqual(instant.in_order("type Monday, no wait, open"), "type Monday, no wait, open")

    def test_a_remark_is_no_order(self) -> None:
        for words, plain in (("That's the wrong page, go back", "go back"), ("too far, scroll up a little", "scroll up a little"), ("please close Notepad, I am done with it", "close Notepad"), ("oops, I closed the wrong tab, bring it back", "reopen closed tab"),
                             ("I don't need this tab anymore, close it", "close this tab"), ("it's too quiet, can you make it louder", "make it louder"), ("Okay good, scroll down a bit", "scroll down a bit")):
            self.assertEqual(self.does(words), self.does(plain), words)
        for words in ("Hide that layer called Birch, it's in the way", "I don't want the captions, can you hide them?", "the answer is maple, click it"):
            self.assertEqual(self.does(words), [], words)  # what is meant stands in the remark, or is a thing of this page
        self.assertEqual(self.does("play Rain, it is falling")[0][1]["what"], "Rain, it is falling")

    def test_asked_politely(self) -> None:
        for words, plain in (("would you mind opening Notepad", "open Notepad"), ("give me a new tab", "open a new tab"), ("a bit louder please", "make it louder"), ("I need the Bluetooth settings", "open Bluetooth settings"), ("make it full size", "maximize the window"),
                             ("take me back to the page before", "go back"), ("type maple and hit enter", "type maple and press enter")):
            self.assertEqual([(a, {k: v for k, v in g.items() if k != "named"}) for a, g in self.does(words)], [(a, {k: v for k, v in g.items() if k != "named"}) for a, g in self.does(plain)], words)

    def test_a_word_is_put_right(self) -> None:
        for words in ("no I said seven, not eleven", "No, it's seven not eleven."):
            (edit,) = editing.understood(words, editing.Now("see you at eleven", True)) or [None]
            assert edit and edit.part
            self.assertEqual((edit.do, edit.part.words, edit.text), ("replace", "eleven", "seven"), words)
        self.assertIsNone(editing.understood("no I said seven, not eleven", editing.Now("something else", True)))
        self.assertEqual([e.text for e in editing.understood("delete the last line and write thank you instead", editing.Now()) or []], ["", "type thank you"])

    def test_a_name_that_is_spelled(self) -> None:
        for said, address in (("Maple leave m a p l e l e a f at gmail.com", "mapleleaf@gmail.com"), ("m for mango a for apple p l e at gmail.com", "maple@gmail.com"), ("double a b c at example.com", "aabc@example.com"),
                              ("maple leaf 21 at gmail.com", "mapleleaf21@gmail.com"), ("maple dot leaf at example dot com", "maple.leaf@example.com")):
            self.assertEqual(letters.dictated_address(said), address, said)

    def test_an_order_takes_the_place_of_a_question(self) -> None:
        for answer in ("Okay, close this tab", "uh close one of the things here on the left", "go to the other window"):
            self.assertTrue(instant.instead(answer, lambda _: False), answer)
        for answer in ("maple@example.com", "Maple Leaf", "the second one", "yes"):
            self.assertEqual(instant.instead(answer, lambda _: False), "", answer)


class Spoken(unittest.TestCase):
    """What the recognisers write has no commas where people make no pause, and small words are often misheard."""

    def test_without_commas(self) -> None:
        for words, order in (("Too far scroll up a little.", "scroll up a little"), ("That's the wrong page go back.", "go back"), ("Notepad close it.", "close Notepad"), ("Okay good scroll down a bit.", "scroll down a bit."),
                             ("Scroll down no up.", "Scroll up"), ("Click the second one, know the third one.", "Click the third one"), ("New tab Open a new tab.", "Open a new tab"),
                             ("I don't need this tab anymore. Close in.", "Close this tab"), ("Okay fine that's all for now, just minimize this window.", "just minimize this window"), ("Search for black tea. I mean green tea.", "Search for green tea")):
            self.assertEqual(instant.in_order(words), order, words)
        for words in ("this is how you open a file", "type Close The Door Open It", "right click on the picture", "open Notepad and Paint", "open a new tab and another tab", "I want to go back"):
            self.assertEqual(instant.in_order(words), words)

    def test_several_orders_in_one_breath(self) -> None:
        for words, keys in (("Copy this Open Notepad and paste it there.", ["ctrl+c", None, "ctrl+v"]), ("Select all copy it, open a new tab and paste it.", ["ctrl+a", "ctrl+c", "ctrl+t", "ctrl+v"]), ("Copy it switch window and paste it.", ["ctrl+c", "alt+tab", "ctrl+v"])):
            self.assertEqual([c.args.get("keys") for c in instant.parse(instant.in_order(words)) or ()], keys, words)

    def test_what_is_dictated_stays_whole(self) -> None:
        here = before.world(focus="address")
        self.assertEqual(sense.read(["type hello, how are you"], here).text, "type hello, how are you")
        self.assertEqual(sense.read(["type hello, then press enter"], here).text, "type hello then press enter")

    def test_other_words_for_the_same_order(self) -> None:
        for said, plain in {
            "take me to YouTube please": "open YouTube", "get me into the Windows settings": "open settings", "shut Excel down": "close Excel",
            "shut the PC down": "shut the PC down", "shut down windows": "shut down windows", "take me to the airport": "take me to the airport",
            "mark everything and copy it": "select everything and copy it", "mark everything as read": "mark everything as read", "no sound please": "mute the sound",
            "change blue to green in this text": "replace blue with green", "change the language to Hindi": "change the language to Hindi",
        }.items():  # fmt: skip
            self.assertEqual(sayings.plainer(said), plain)
        self.assertEqual((editing.understood("open Notepad and put in buy milk", editing.Now()) or [])[0].text, "buy milk")

    def test_a_pop_up_has_a_button_of_its_own(self) -> None:
        for said in ("close this pop up", "get rid of that popup", "close the dialog"):
            plain = sayings.plainer(said)
            order = onsite.read(plain)
            self.assertEqual(order and order.do, "popup", said)  # on a page
            self.assertEqual([(c.action, c.args) for c in instant.parse(plain) or []], [("press", {"keys": "escape"})], said)  # elsewhere

    def test_a_program_and_a_text_for_it(self) -> None:
        here = sense.World(things=[sense.Thing("Word", "app")])
        self.assertEqual(sense.read(["Open Word and type Meeting Notes."], here).text, "open Word then type Meeting Notes")

    def test_a_task_of_several_sentences_is_no_search(self) -> None:
        task = "Search for a bottle here. Tell me the price of each bottle. Do not add anything to the basket."
        self.assertIn(" then ", sense.read([task], sense.World()).text)

    def test_a_search_on_a_site_stays_on_the_site(self) -> None:
        commands = instant.parse(sense.read(["Go to YouTube and search for piano music."], before.world()).text) or []
        self.assertEqual([c.action for c in commands], ["open_url"])
        self.assertIn("piano", commands[0].args["url"])

    def test_what_all_heard_alike_was_said(self) -> None:
        self.assertEqual(sense.read(["Just click on Compose.", "just click on compose"], sense.World()).text, "Just click on Compose.")

    def test_two_videos_are_not_clicked_for_one(self) -> None:
        for words in ("the third video, play that one", "click the second one, no the third one"):
            self.assertEqual([c.args["n"] for c in instant.parse(words) or ()], [3], words)

    def test_a_reason_before_the_order(self) -> None:
        for words, order in (("the computer is slow open the task manager", "open the task manager"), ("it's too small make the window bigger", "make the window bigger"), ("okay I am done here close this tab", "close this tab"),
                             ("that is way too loud turn it down", "turn it down"), ("that was a mistake take it back", "take it back"), ("I feel like drawing open Paint", "open Paint"),
                             ("this page is stuck refresh it", "refresh this page"), ("I can't read this make the text bigger", "make the text bigger"), ("oops undo", "undo")):
            self.assertEqual(instant.parse(words), instant.parse(order), words)
        for words in ("there is one copy", "I told you to open the window", "the button is called open file", "I think we should open Notepad"):
            self.assertIsNone(instant.parse(words), words)

    def test_two_orders_without_a_pause(self) -> None:
        for words, actions in (("open Notepad, close this tab", ["open_app", "press"]), ("open the calculator close this tab", ["open_app", "press"]), ("open Word type meeting notes", ["open_app", "type"]), ("open a new tab go to Wikipedia", ["press", "switch_window"]),
                               ("open Google Play", ["open_app"]), ("type open Word close it", ["type"])):
            self.assertEqual([c.action for c in instant.parse(words) or ()], actions, words)

    def test_dictated_words_are_kept(self) -> None:
        for words, text in (("type Hi Maple, are you free tomorrow?", "Hi Maple, are you free tomorrow?"), ("just type yes, that works for me, thank you", "yes, that works for me, thank you"), ("type hello?", "hello"), ("type hello, how are you", "hello, how are you")):
            self.assertEqual([c.args["text"] for c in instant.parse(words) or ()], [text], words)
        reading = sense.read(["Type hi Maple, are you free tomorrow?"], sense.World())
        self.assertEqual(sense.with_its_mark(reading, ["Type hi Maple, are you free tomorrow?"]).text, "type hi Maple, are you free tomorrow?")
        reading = sense.read(["Type see you at five?"], sense.World())
        self.assertEqual(sense.with_its_mark(reading, ["Type see you at five?"]).text, "type see you at five")

    def test_a_button_is_no_folder(self) -> None:
        for words in ("press the download button", "click the documents link"):
            self.assertNotIn("folder", sense.read([words], sense.World(things=[sense.Thing("Downloads", "folder"), sense.Thing("Documents", "folder")])).text, words)

    def test_a_search_in_a_named_site(self) -> None:
        for words in ("search Amazon for a kettle", "go to Amazon and look for a kettle"):
            commands = instant.parse(words) or []
            self.assertEqual([c.action for c in commands], ["open_url"], words)
            self.assertIn("amazon", commands[0].args["url"])

    def test_keys(self) -> None:
        for words, wanted in (("press tab three times", [("tab", 3)]), ("press enter twice", [("enter", 2)]), ("press down, press enter", [("down", 1), ("enter", 1)]), ("press control c, press escape", [("ctrl+c", 1), ("escape", 1)]),
                              ("hit backspace 5 times", [("backspace", 5)]), ("press up and then hit enter", [("up", 1), ("enter", 1)])):
            self.assertEqual([(c.args["keys"], c.args.get("times", 1)) for c in instant.parse(words) or ()], wanted, words)
        self.assertEqual([c.action for c in instant.parse("click save twice") or ()], ["click_name"])


class EnterIsExpected(unittest.TestCase):
    def test_after_typing_an_address(self) -> None:
        here = replace(before.world(focus="address"), typed="Birch")
        for heard in ("We can do.", "Click and her", "quick enter"):
            self.assertEqual(sense.read([heard], here).text, "press enter", heard)
        for heard in ("scroll down", "close this tab", "thank you", "open Notepad"):
            self.assertNotEqual(sense.read([heard], here).text, "press enter", heard)
        self.assertNotEqual(sense.read(["We can do."], before.world(focus="address")).text, "press enter")


class SaidTwice(unittest.TestCase):
    def test_what_is_wanted_once(self) -> None:
        for was, now, once in (("Go to Maple Leaf", "go to Maple Leaf.", True), ("open Notepad", "please open Notepad", True), ("scroll down", "scroll down", False), ("press enter", "press enter", False), ("open Notepad", "open Notepad again", False),
                               ("open a new tab", "open a new tab", False), ("open Notepad", "open Word", False), ("type hello", "type hello", False), ("", "", False)):
            self.assertEqual(ui.once_is_enough(was, now), once, (was, now))

    def routed(self, words: str, newest: str, open_jobs: int) -> Any:
        control = Control()
        app = mock.Mock(era=0, control=control, open_jobs=open_jobs, running=newest, newest=newest, ui_queue=mock.Mock())
        app.incoming.get.side_effect = [(words, True, None, 0), KeyboardInterrupt]
        app._beside.return_value = False
        app.agent.teaching, app.agent.live_now, app.agent._changes = False, False, ["opened"]
        app.agent.about_text.return_value, app.agent.aside.return_value = False, "minimized it"
        with self.assertRaises(KeyboardInterrupt):
            ui.App._router(app)
        return app

    def test_not_opened_twice_while_it_is_being_opened(self) -> None:
        self.assertFalse(self.routed("open Notepad", "open Notepad", 1).add_job.called)

    def test_a_window_order_does_not_overtake_what_was_said_before(self) -> None:
        self.assertTrue(self.routed("minimize", "close this tab", 2).add_job.called)
        self.assertTrue(self.routed("minimize", "find me a long book", 1).agent.aside.called)


if __name__ == "__main__":
    unittest.main()
