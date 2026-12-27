"""Version 5: names, instant window commands, quick listening, racing AI services. No network, no microphone."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from array import array
from pathlib import Path
from typing import Any
from unittest import mock

from skyagent import apps, ears, instant, names, planner, product, ui, voice, winapi
from skyagent.groq import Groq, GroqError


def setUpModule() -> None:
    """These tests also cover the online services, which are switched off in the product for now."""
    switch = mock.patch.object(product, "ONLINE_AI", True)
    switch.start()
    unittest.addModuleCleanup(switch.stop)

def window(hwnd: int, title: str, process: str) -> winapi.WindowInfo:
    return winapi.WindowInfo(hwnd=hwnd, title=title, class_name="", process=process, pid=0)


CLAUDE, CHROME, NOTES = window(1, "Claude", "claude.exe"), window(2, "Inbox (4) - Mail - Google Chrome", "chrome.exe"), window(3, "todo.txt - Notepad", "notepad.exe")
WINDOWS = [CHROME, CLAUDE, NOTES]


def parsed(text: str) -> list[tuple[str, dict[str, Any]]] | None:
    commands = instant.parse(text)
    return [(c.action, dict(c.args)) for c in commands] if commands else None


class NameTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for browser, cache in {
            "chrome": {"Default": {"name": "bolu", "active_time": 9}, "Profile 1": {"name": "asha", "gaia_name": "Asha K", "user_name": "ashakrao@example.com", "active_time": 5},
                       "Profile 2": {"name": "Your Chrome", "gaia_name": "ASHA K", "shortcut_name": "ASHA"}, "Profile 3": {"name": "usha"}},
            "comet": {"Default": {"name": "Bolluer"}, "Profile 2": {"name": "College"}},
        }.items():  # fmt: skip
            (root / browser).mkdir()
            (root / browser / "Local State").write_text(json.dumps({"profile": {"info_cache": cache}}), encoding="utf-8")
        for patcher in (mock.patch.object(names, "user_data", lambda b: root / b), mock.patch.object(names, "_desktop", lambda: [
            names.Place("Bolluer - Comet", "shortcut", "x.lnk", "", ("Bolluer",)), names.Place("Private stuff", "folder", "p")])):  # fmt: skip
            patcher.start()
            self.addCleanup(patcher.stop)
        self.places = names.Places(lambda: ["chrome", "comet"])

    def found(self, said: str, **more: Any) -> tuple[str, str] | None:
        place = self.places.find(said, **more)
        return (place[0].browser, place[0].target) if place else None

    def test_misheard_profiles(self) -> None:
        self.assertEqual(self.found("Bowler"), ("comet", "Default"))
        self.assertEqual(self.found("boil your"), ("comet", "Default"))
        self.assertEqual(self.found("Bolu"), ("chrome", "Default"))
        self.assertEqual(self.found("Asha"), ("chrome", "Profile 1"))
        self.assertEqual(self.found("Asha K Rao"), ("chrome", "Profile 1"))  # the account's name
        self.assertEqual(self.found("the usha profile".removeprefix("the ")), ("chrome", "Profile 3"))

    def test_unknown_names_are_not_guessed(self) -> None:
        for said in ("YouTube", "calculator", "volume", "settings", "x", ""):
            self.assertIsNone(self.found(said), said)

    def test_hints_hold_no_accounts_or_folders(self) -> None:
        hints = " ".join(self.places.hints())
        self.assertIn("Bolluer", hints)
        for secret in ("ashakrao", "Private", "Your Chrome"):
            self.assertNotIn(secret, hints)

    def test_windows_by_sound(self) -> None:
        for said in ("clod", "the cloud window", "Claude", "cloth"):
            self.assertIs(apps.find_window(said, WINDOWS), CLAUDE, said)
        self.assertIs(apps.find_window("chrome", WINDOWS), CHROME)
        self.assertIs(apps.find_window("note pad", WINDOWS), NOTES)
        self.assertIsNone(apps.find_window("calculator", WINDOWS))
        self.assertIs(apps.find_window("claws", WINDOWS, 0.6), CLAUDE)  # minimizing may guess a little more
        for said in ("calculator", "paint", "spotify", "word", "settings"):
            self.assertIsNone(apps.find_window(said, WINDOWS, 0.6), said)

    def test_spelled_names(self) -> None:
        self.assertEqual(names.unspell("minimize the plot C-L-A-U-D-E."), "minimize the Claude")
        self.assertEqual(names.unspell("type A-B-C"), "type A-B-C")
        self.assertEqual(names.unspell("I want plan B"), "I want plan B")

    def test_profile_of_a_window(self) -> None:
        self.assertTrue(apps._is_profile("Chrome", "Default"))
        self.assertFalse(apps._is_profile("Chrome.UserData.Profile1", "Default"))
        self.assertTrue(apps._is_profile("Chrome.UserData.Profile1", "Profile 1"))
        self.assertFalse(apps._is_profile("Chrome.UserData.Profile11", "Profile 1"))
        self.assertFalse(apps._is_profile(None, "Default"))


class CommandTests(unittest.TestCase):
    def test_what_the_log_showed(self) -> None:
        self.assertEqual(parsed("Please minimize the clod"), [("window", {"do": "minimize", "name": "the clod"})])
        self.assertEqual(parsed("please minimize the plot C-L-A-U-D-E."), [("window", {"do": "minimize", "name": "the Claude"})])
        self.assertEqual(parsed("click on Google Chrome and open Bowler"), [("click_name", {"name": "Google Chrome", "kind": ""}), ("open_app", {"name": "Bowler"})])

    def test_profiles(self) -> None:
        for text in ("open Hitesh in Chrome", "open Chrome with Hitesh", "open Google Chrome and select the Hitesh account", "switch to the Hitesh profile in Chrome"):
            self.assertEqual(parsed(text), [("open_profile", {"name": "Hitesh", "browser": "chrome"})], text)
        for text in ("open a new tab in chrome", "open settings in Chrome", "go to my account", "open the video in chrome", "use Chrome for this"):
            self.assertNotEqual((parsed(text) or [("",)])[0][0], "open_profile", text)

    def test_windows_sound_and_clock(self) -> None:
        for text, expected in {
            "minimize this": ("window", {"do": "minimize", "name": ""}), "minimise everything": ("press", {"keys": "win+d"}),
            "maximize Chrome": ("window", {"do": "maximize", "name": "Chrome"}), "set the volume to 40 percent": ("volume", {"percent": 40}),
            "volume up": ("press", {"keys": "volumeup", "times": 5}), "turn the volume down a lot": ("press", {"keys": "volumedown", "times": 10}),
            "what time is it?": ("tell", {"what": "time"}), "open the downloads folder": ("open_folder", {"name": "downloads folder"}),
            "open bluetooth settings": ("open_folder", {"name": "bluetooth settings"}),
        }.items():  # fmt: skip
            self.assertEqual(parsed(text), [expected], text)
        self.assertIsNone(parsed("minimize the font size"))

    def test_only_harmless_commands_are_taken_early(self) -> None:
        def known(c: instant.Command) -> bool:
            return str(c.args.get("name")).lower() in ("claude", "chrome")

        self.assertEqual(instant.certain("Scroll down.", known), "now")
        self.assertEqual(instant.certain("Please minimize Claude.", known), "now")
        self.assertEqual(instant.certain("open Chrome", known), "soon")
        self.assertEqual(instant.certain("press enter", known), "soon")  # what would be sent by it is still asked or counted down
        for text in ("Please minimize chlorine", "open volume", "close Chrome", "type hello", "search for cats", "send it", "click OK",
                     "delete", "paste", "I went back home", "do a research on cars", "save", ""):  # fmt: skip
            self.assertEqual(instant.certain(text, known), "", text)


def tone(level: int, blocks: int) -> list[array[int]]:
    return [array("h", [level, -level] * (voice.BLOCK // 2)) for _ in range(blocks)]


class ListeningTests(unittest.TestCase):
    def listen(self, blocks: list[array[int]], early: Any) -> tuple[list[bytes], float]:
        """Runs the real listener on made-up sound; returns recordings and the seconds of sound used."""
        got: list[bytes] = []
        used = 0

        class Stream:
            def __init__(self, callback: Any, **_: Any) -> None:
                self.callback = callback

            def __enter__(self) -> None:
                for block in blocks:
                    self.callback(block.tobytes(), 0, None, None)

            def __exit__(self, *_: object) -> None: ...

        real = voice.Segmenter.feed

        def feed(segmenter: voice.Segmenter, block: array[int], out: float = 0.0, itself: bool = False, played: Any = None) -> Any:
            nonlocal used
            used += 1
            return real(segmenter, block)

        with mock.patch.dict("sys.modules", sounddevice=mock.Mock(RawInputStream=Stream)), mock.patch.object(voice.Segmenter, "feed", feed):
            listener = voice.Listener(got.append, lambda _: None, hands_free=False, early=early)
            listener._listen()
        return got, used * voice.BLOCK_SECONDS

    def test_command_is_taken_at_the_first_pause(self) -> None:
        sound = tone(20, 10) + tone(3000, 20) + tone(20, 40)
        got, used = self.listen(sound, lambda *_: 0.0)
        self.assertEqual(got, [])  # already taken
        self.assertAlmostEqual(used, 1.5 + 0.35, delta=0.06)

    def test_unfinished_sentence_gets_more_time(self) -> None:
        sound = tone(20, 10) + tone(3000, 20) + tone(20, 24) + tone(3000, 20) + tone(20, 60)  # a pause of 1.2 s
        self.assertEqual(len(self.listen(sound, lambda *_: 1.6)[0]), 1)
        whole = len(self.listen(sound, lambda *_: 1.6)[0][0])
        self.assertGreater(whole, len(self.listen(sound, None)[0][0]))

    def app(self, here: str, online: Any, **settings: Any) -> Any:
        agent = mock.Mock()
        agent.groq.transcribe.side_effect = online
        agent.hints.return_value, agent.doubts.return_value, agent.about_text.return_value, agent.whole_name.return_value = "", False, False, False
        agent.knows.side_effect = lambda c: "claude" in str(c.args.get("name")).lower()
        app = mock.Mock(agent=agent, busy=False, pending=None)
        app.settings = mock.Mock(local_speech=True, voice_language="", wake_word=False, **settings)
        app.ears.ready, app.ears.hear.return_value, app.ears.hear_all.return_value = True, here, here
        app._local_speech.return_value = True
        return app

    def test_early_decisions(self) -> None:
        for text, quiet, expected in (("Scroll down.", 0.35, 0.0), ("Open Claude", 0.35, 0.65), ("Open Claude", 0.6, 0.0), ("Please open the", 0.35, 1.6), ("tell me a story", 0.6, voice.END_SILENCE)):
            app = self.app(text, None)
            self.assertEqual(ui.App._early(app, array("h"), quiet), expected, text)
            self.assertEqual(app._take_in.called, expected == 0.0, text)

    def test_early_words_never_answer_a_question(self) -> None:
        app = self.app("Yes.", None)
        app.pending = object()
        self.assertGreater(ui.App._early(app, array("h"), 0.6), 0)
        app._take_in.assert_not_called()

    def test_slow_or_busy_whisper_does_not_hold_the_user_up(self) -> None:
        def slow(*_: Any, **__: Any) -> str:
            time.sleep(4)
            return "late"

        app = self.app("Open Chrome.", slow)
        started = time.monotonic()
        self.assertEqual(ui.App._understood(app, b"\0" * 60, app.agent), "Open Chrome.")
        self.assertLess(time.monotonic() - started, 2.6)
        app = self.app("Something long.", GroqError("busy"))
        self.assertEqual(ui.App._understood(app, b"\0" * 60, app.agent), "Something long.")
        app = self.app("Please minimize chlorine", lambda *_, **__: "Please minimize Claude")
        self.assertEqual(ui.App._understood(app, b"\0" * 60, app.agent), "Please minimize Claude")
        app = self.app("", GroqError("no network"))
        with self.assertRaises(GroqError):
            ui.App._understood(app, b"\0" * 60, app.agent)

    def test_damaged_model_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(ears, "DATA_DIR", Path(folder)):
            response = mock.MagicMock()
            response.__enter__.return_value.read.side_effect = [b"not a model", b""]
            small = {**ears.MODELS, "small": (ears.MODELS["small"][0], len(b"not a model"), *ears.MODELS["small"][2:])}
            with mock.patch("urllib.request.urlopen", return_value=response), mock.patch.object(ears, "MODELS", small), self.assertRaises(ValueError):
                ears.download("small")
            self.assertFalse(ears.installed("small"))
            self.assertEqual(list((Path(folder) / "speech").iterdir()), [])


class QuestionTests(unittest.TestCase):
    def test_general_questions_need_no_plan(self) -> None:
        for text in ("What is the capital of Karnataka?", "who was Kuvempu", "how far is the moon from the earth", "Please tell me why is the sky blue"):
            self.assertTrue(planner.is_question(text), text)
        for text in ("what is this button", "how do I turn on dark mode here", "what is the price of gold", "who is he", "what is the weather in Udupi",
                     "what is the answer to question 5", "how are you", "what is photosynthesis and write it in notepad", "open Chrome"):  # fmt: skip
            self.assertFalse(planner.is_question(text), text)


class RaceTests(unittest.TestCase):
    def ask(self, delays: dict[str, float], hedge: float = 0.2, fail: tuple[str, ...] = ()) -> tuple[str, float, list[str]]:
        groq, asked = Groq("k", others={"nvidia": "n"}), []

        def request(_path: str, _body: bytes, _type: str, model: str, _quick: bool = False) -> Any:
            asked.append(model)
            time.sleep(delays[model])
            if model in fail:
                raise OSError("broken")
            return {"choices": [{"message": {"content": model}}]}, {}

        with mock.patch.object(groq, "_request", request):
            started = time.monotonic()
            reply = groq.chat(["nvidia:a", "b"], [], quick=True, hedge=hedge)
        return reply.content, time.monotonic() - started, asked

    def test_quick_first_service_is_asked_alone(self) -> None:
        self.assertEqual(self.ask({"nvidia:a": 0.02, "b": 0})[::2], ("nvidia:a", ["nvidia:a"]))

    def test_slow_first_service_is_overtaken(self) -> None:
        content, seconds, _ = self.ask({"nvidia:a": 2.0, "b": 0.05})
        self.assertEqual(content, "b")
        self.assertLess(seconds, 0.6)

    def test_failed_first_service_is_replaced_at_once(self) -> None:
        content, seconds, _ = self.ask({"nvidia:a": 0.0, "b": 0.0}, hedge=5, fail=("nvidia:a",))
        self.assertEqual(content, "b")
        self.assertLess(seconds, 0.5)


if __name__ == "__main__":
    unittest.main()
