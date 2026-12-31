"""The sound of a sentence for an online AI that hears: only after a yes, and only as one more hearing. No AI is asked here."""

from __future__ import annotations

import base64
import time
import unittest
from array import array
from types import SimpleNamespace
from typing import Any
from unittest import mock

import tests  # noqa: F401
from skyagent import hearsound, taskbrain, ui
from skyagent.config import Settings

SENTENCE = array("h", [900, -900] * 16_000)  # two seconds


def online(ears: str = "on", service: str = "nvidia") -> Settings:
    return Settings(task_ai="online", task_service=service, nvidia_api_key="made up", claude_api_key="made up", online_ears=ears)


class Sent(unittest.TestCase):
    def asked(self, settings: Settings, samples: array[int] = SENTENCE, times: int = 1, answer: Any = "Turn off Bluetooth.", resting: bool = False) -> tuple[hearsound.Sound, list[Any]]:
        it, questions = hearsound.Sound(), list[Any]()

        def say(_: Any, messages: Any, *__: Any) -> str:
            questions.append(messages)
            if isinstance(answer, Exception):
                raise answer
            return str(answer)

        with mock.patch.object(taskbrain.TaskBrain, "answer", say), mock.patch.object(hearsound.relay, "resting", return_value=resting):
            for _ in range(times):
                it.begin(settings, samples, 0.3, ["Bluetooth", "Sound"])
            if it._asked:
                it.hearing(samples, 2)
        return it, questions

    def test_nothing_is_sent_without_a_yes(self) -> None:
        self.assertEqual(Settings().online_ears, "ask")
        for settings in (Settings(), online("ask"), online("off"), online("on", "claude"), Settings(online_ears="on"), Settings(task_ai="laptop", nvidia_api_key="made up", online_ears="on")):
            it, questions = self.asked(settings)
            self.assertEqual((questions, it.hearing(SENTENCE, 0)), ([], ""))

    def test_sound_and_names_go_once_for_a_sentence(self) -> None:
        it, questions = self.asked(online(), times=3)
        self.assertEqual(len(questions), 1)
        self.assertIn("Bluetooth | Sound", questions[0][1]["content"])
        self.assertTrue(base64.b64decode(questions[0][1]["sound"]).startswith(b"RIFF"))
        self.assertEqual(it.hearing(SENTENCE, 1), "Turn off Bluetooth.")
        self.assertEqual(it.hearing(SENTENCE + array("h", [500] * 8000), 1), "Turn off Bluetooth.")  # and a pause in a noisy room
        self.assertEqual(it.hearing(SENTENCE * 3, 1), "")  # they went on speaking
        self.assertEqual(it.hearing(array("h", [700, -700] * 16_000), 1), "")  # another sentence

    def test_a_click_and_a_lecture_are_not_sent(self) -> None:
        for samples in (SENTENCE[:4000], SENTENCE * 20):
            self.assertEqual(self.asked(online(), samples)[1], [])

    def test_no_answer_changes_nothing(self) -> None:
        self.assertEqual(self.asked(online(), answer=OSError("no line"))[0].hearing(SENTENCE, 1), "")
        self.assertEqual(self.asked(online(), answer="-")[0].hearing(SENTENCE, 1), "")

    def test_it_is_left_alone_when_it_refused(self) -> None:
        self.assertEqual(self.asked(online(), resting=True)[1], [])

    def test_nobody_waits_long(self) -> None:
        it = hearsound.Sound()
        it._asked = SENTENCE, len(SENTENCE), hearsound.Future()
        began = time.monotonic()
        self.assertEqual(it.hearing(SENTENCE, 0.05), "")
        self.assertLess(time.monotonic() - began, 0.5)

    def test_how_the_service_wants_it(self) -> None:
        body = taskbrain._openly({"role": "user", "content": "Write it down.", "sound": "UklGRg=="})
        self.assertEqual(body["content"][1], {"type": "input_audio", "input_audio": {"data": "UklGRg==", "format": "wav"}})


class OneMoreHearing(unittest.TestCase):
    def test_which_one_counts(self) -> None:
        with_it = hearsound.with_it
        self.assertEqual(with_it(["Turn off the pills.", "turn of bluetooth"], "Turn off Bluetooth."), ["Turn off Bluetooth.", "Turn off the pills.", "turn of bluetooth"])
        self.assertEqual(with_it(["Turn off Bluetooth."], "turn off bluetooth"), ["turn off bluetooth"])
        self.assertEqual(with_it(["Show me the drafts please."], "Buy the red bicycle now"), ["Show me the drafts please.", "Buy the red bicycle now"])  # something quite different
        self.assertEqual(with_it(["Write to Ash that I come at seven."], "I come at seven."), ["Write to Ash that I come at seven.", "I come at seven."])  # only half of it
        self.assertEqual(with_it([], "Thank you."), [])  # noise
        self.assertEqual(with_it(["Scroll down."], ""), ["Scroll down."])


class Offered(unittest.TestCase):
    def app(self, ears: str = "ask", unclear: int = ui.UNCLEAR) -> Any:
        settings = online(ears)
        app: Any = SimpleNamespace(settings=settings, unclear=unclear, pending=None, open_jobs=[], panel=mock.Mock(), write=mock.Mock())
        return app

    def test_once_and_only_when_it_was_hard_to_hear(self) -> None:
        for app, offered in ((self.app(), True), (self.app(unclear=1), False), (self.app("off"), False), (self.app("on"), False)):
            ui.App._offer_online_ears(app)
            self.assertEqual(app.panel.say.called, offered)

    def test_the_answer_is_kept(self) -> None:
        for button, kept in ((0, "on"), (1, "off")):
            app = self.app()
            with mock.patch.object(Settings, "save") as saved:
                ui.App._offer_online_ears(app)
                self.assertIn("NVIDIA", app.panel.say.call_args.args[0])
                app.panel.say.call_args.kwargs["buttons"][button][1]()
            self.assertEqual((app.settings.online_ears, saved.called), (kept, True))

    def test_what_is_clear_does_not_wait_and_is_not_counted(self) -> None:
        agent = mock.Mock()
        agent.for_the_quick_look.return_value = True
        app = SimpleNamespace(settings=online(), unclear=0, hearsound=mock.Mock())
        app.hearsound.hearing.return_value = "Make it darker please"
        ui.App._with_the_sound(app, SENTENCE, ["Make it darker, please."], agent)
        app.hearsound.hearing.assert_called_with(SENTENCE, 0.0)
        ui.App._with_the_sound(app, SENTENCE, ["Make it darker, please.", "Make it dark her please"], agent)
        app.hearsound.hearing.assert_called_with(SENTENCE, hearsound.WAITS)


if __name__ == "__main__":
    unittest.main()
