"""Tests for working without any online AI: the rules, the checked texts, the download, the engine and the plan check."""

from __future__ import annotations

import hashlib
import http.server
import tempfile
import threading
import time
import unittest
from array import array
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from skyagent import (
    account,
    brain,
    browse,
    ears,
    fetch,
    instant,
    offline,
    product,
    sense,
    ui,
)
from skyagent import agent as agent_module
from skyagent.config import Settings
from skyagent.groq import GroqError
from skyagent.inputs import Control

from . import test_offline as base

PAGE = ("Electric scooters became popular in 2017 when rental companies started. A typical scooter runs 25 kilometres on one charge. "
        "Refunds are paid within 14 days after the return. The weather was fine on that day in the whole country.")  # fmt: skip


def kinds(text: str, **more: Any) -> list[tuple[str, str]]:
    return [(s.kind, s.instruction) for s in offline.understand(text, **more).steps]


class RuleTests(unittest.TestCase):
    def test_everyday_requests(self) -> None:
        for text, expected in {
            "write a letter to my boss asking for two days leave and put it in Word": [("write", "a letter to my boss asking for two days leave|word")],
            "open notepad and write an essay on climate change": [("write", "an essay on climate change|notepad")],
            "write a poem about rain and open Chrome": [("write", "a poem about rain|"), ("desktop", "open Chrome")],
            "summarize this page and put it in notepad": [("read", "summarize this page"), ("put", "notepad")],
            "what does this article say about refunds": [("read", "what does this article say about refunds")],
            "research solar panels and then open Calculator": [("research", "solar panels"), ("desktop", "open Calculator")],
            "collect information about jaguar cars and save it in notepad": [("research", "jaguar cars")],
            "what is the price of gold today": [("lookup", "what is the price of gold today")],
            "find me cheap flights to Goa": [("lookup", "cheap flights to Goa")],
            "where is the settings button": [("guide", "where is the settings button")],
            "how do I take a screenshot": [("lookup", "how do I take a screenshot")],
            "what is the capital of Australia": [("groq", "what is the capital of Australia")],
            "open YouTube and play lofi music": [("desktop", "open YouTube and play lofi music")],
            "open Chrome and fill the form": [("desktop", "open Chrome and fill the form")],
        }.items():
            with self.subTest(text):
                self.assertEqual(kinds(text), expected)

    def test_what_it_refuses_ignores_or_does_not_know(self) -> None:
        for text in ("answer the questions in this online test", "solve this quiz"):
            self.assertEqual(kinds(text), [("desktop", text)])
        self.assertEqual(offline.understand("i was telling him that we should go there", spoken=True).kind, "ignore")
        self.assertEqual(kinds("fill this form with my details", spoken=True), [("unknown", "fill this form with my details")])
        self.assertEqual(kinds("write a short poem about the sea here"), [("write", "a short poem about the sea|here")])
        self.assertIsNotNone(instant.parse("send a test message to Ravi"))

    def test_nothing_ever_becomes_a_message_by_guessing(self) -> None:
        for text in ("open the thing with the blue button and do it", "handle my chats", "reply to everybody"):
            self.assertFalse([k for k in kinds(text) if k[0] == "desktop" and "message" in k[1]])

    def test_corrections(self) -> None:
        task = "message Hitesh on WhatsApp saying I am late"
        plan = offline.understand("no, say 7 pm", running=task)
        self.assertEqual(plan.kind, "change")
        self.assertEqual(offline.corrected(task, plan.steps[0].instruction + ' (the user said: "no, say 7 pm")'), "message Hitesh on whatsapp saying 7 pm")
        self.assertEqual(offline.corrected(task, "send it to Ravi instead"), "message Ravi on whatsapp saying I am late")
        self.assertEqual(offline.corrected("open Chrome", "say 7 pm"), "")

    def test_sums(self) -> None:
        for text, result in {"what is 15% of 240": "36", "calculate 12 times 7 plus 3": "87", "10 divided by 4": "2.5", "what is 1,000 plus 1": "1,001"}.items():
            self.assertEqual(offline.calculate(text), result)
        for text in ("what is 5", "2 ** 99", "1 / 0", "open Chrome", "call 98765-43210 now"):
            self.assertIsNone(offline.calculate(text))


class TextTests(unittest.TestCase):
    def brain(self, answer: str) -> Any:
        return mock.Mock(chat=mock.Mock(return_value=SimpleNamespace(content=answer)))

    def test_made_up_facts_are_dropped(self) -> None:
        said = "Scooters became popular in 2017. They run 90 kilometres. The company Segway was first. Refunds take 14 days."
        self.assertEqual(offline.read(self.brain(said), "summarize this page", "Scooters", PAGE, lambda: False), "Scooters became popular in 2017. Refunds take 14 days.")
        self.assertFalse(offline.faithful("You get two weeks.", "You get two days."))

    def test_questions_are_answered_word_for_word(self) -> None:
        model = self.brain("nonsense")
        self.assertEqual(offline.read(model, "what does this page say about refunds", "", PAGE, lambda: False), "It says:\n• Refunds are paid within 14 days after the return.")
        self.assertIn("Prices start", offline.read(model, "what is the price on this page", "", PAGE + " Prices start at 25,000 rupees in all our shops.", lambda: False))
        self.assertIn("nothing about that", offline.read(model, "what does this page say about football", "", PAGE, lambda: False))
        model.chat.assert_not_called()

    def test_notes_are_sentences_of_the_page(self) -> None:
        notes = offline.notes("electric scooters", "Scooters", PAGE)
        self.assertTrue(all(line.removeprefix("- ") in PAGE for line in notes.splitlines()))
        self.assertEqual(offline.notes("football world cup", "Scooters", PAGE), "")
        end = offline.conclude(self.brain("Scooters are popular since 2017. NASA built them."), "scooters", [SimpleNamespace(notes=notes)], lambda: False)
        self.assertIn("2017", end)
        self.assertNotIn("NASA", end)
        self.assertIn("[1]", end)

    def test_letters_keep_the_request(self) -> None:
        text = offline.write(self.brain("x"), "a letter to my boss asking for two days leave", "My name is Asha.", lambda: False)
        self.assertIn("ask for two days leave", text)
        self.assertTrue(text.endswith("Asha"))


class Files(http.server.BaseHTTPRequestHandler):
    data = bytes(range(256)) * 4000
    ranges: list[str] = []
    cut = True

    def do_GET(self) -> None:
        start = int(self.headers["Range"][6:-1]) if self.headers["Range"] else 0
        self.ranges.append(str(start))
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(self.data) - start))
        self.end_headers()
        self.wfile.write(self.data[start : 600_000 if not start and self.cut else None])  # the line breaks once

    def log_message(self, *_: Any) -> None:
        pass


class DownloadTests(unittest.TestCase):
    def setUp(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Files)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/x"
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / "file.bin"
        Files.ranges.clear()

    def test_goes_on_after_a_broken_line(self) -> None:
        with mock.patch.object(fetch.time, "sleep"):
            fetch.fetch(self.url, len(Files.data), hashlib.sha256(Files.data).hexdigest(), self.target)
        self.assertEqual(self.target.read_bytes(), Files.data)
        self.assertEqual(Files.ranges, ["0", "600000"])

    def test_a_changed_file_is_not_used(self) -> None:
        with mock.patch.object(fetch.time, "sleep"), self.assertRaisesRegex(ValueError, "damaged or was changed"):
            fetch.fetch(self.url, len(Files.data), "0" * 64, self.target)
        self.assertEqual(list(self.target.parent.iterdir()), [])

    def test_closing_keeps_what_is_there(self) -> None:
        calls = iter([False, True])
        with self.assertRaises(fetch.Stopped):
            fetch.fetch(self.url, len(Files.data), "", self.target, stopped=lambda: next(calls))
        self.assertGreater(self.target.with_name("file.bin.part").stat().st_size, 0)


class BrainTests(unittest.TestCase):
    def test_says_so_while_it_is_downloaded(self) -> None:
        with mock.patch.object(brain, "installed", return_value=False), self.assertRaisesRegex(GroqError, "still being downloaded"):
            brain.Brain().chat((), [{"role": "user", "content": "hi"}])

    def test_no_online_service_is_made(self) -> None:
        agent = agent_module.Agent(Settings(groq_api_key="k"), base.FakeHost())
        self.assertFalse(product.ONLINE_AI)
        self.assertIsInstance(agent.groq, brain.Brain)


class AgentTests(unittest.TestCase):
    """The whole way from the words to the action, with the screen and the model replaced."""

    def setUp(self) -> None:
        base.AgentLoopTests.setUp(self)  # type: ignore[arg-type]
        self.host = base.FakeHost()
        self.agent = agent_module.Agent(Settings(send_countdown_seconds=0), self.host)
        self.agent.brain = self.agent.groq = mock.Mock(chat=mock.Mock(return_value=SimpleNamespace(content="Rain falls on the green hills.")))
        self.done: list[tuple[str, dict[str, Any]]] = []
        network = mock.patch("skyagent.groq._OPENER.open", side_effect=AssertionError("an online AI was asked"))
        network.start()
        look = mock.patch.object(self.agent, "look", return_value=sense.World())
        look.start()
        self.addCleanup(look.stop)
        self.addCleanup(network.stop)

    def record(self, *names: str) -> None:
        for name in names:
            patch = mock.patch.object(self.agent, f"_do_{name}", side_effect=lambda args, *_, n=name: self.done.append((n, args)) or f"{n} done")
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_poem_goes_into_a_new_notepad(self) -> None:
        self.record("open_app", "type_text")
        result = self.agent.run("write a poem about rain", Control())
        self.assertTrue(result.success, result.summary)
        self.assertEqual(self.done, [("open_app", {"name": "Notepad", "new_window": True}), ("type_text", {"text": "Rain falls on the green hills."})])

    def test_look_ups_open_a_search(self) -> None:
        self.record("web_search")
        self.assertTrue(self.agent.run("what is the price of gold today", Control()).success)
        self.assertEqual(self.done, [("web_search", {"query": "what is the price of gold today"})])
        self.agent.brain.chat.assert_not_called()

    def test_a_page_is_summed_up_and_put_into_notepad(self) -> None:
        self.record("open_app", "type_text")
        page = SimpleNamespace(text=PAGE + "\n" + PAGE.replace("2017", "2018"), url="https://x.test")
        self.agent.brain.chat.return_value.content = "Refunds are paid within 14 days."
        with mock.patch.object(agent_module.screen, "web_page", return_value=page):
            result = self.agent.run("summarize this page and put it in notepad", Control())
        self.assertEqual(self.done[-1], ("type_text", {"text": "Refunds are paid within 14 days."}))
        self.assertNotIn("Refunds", result.summary)  # it is in Notepad, not twice

    def test_answers_carry_a_warning(self) -> None:
        self.assertIn("can be wrong", self.agent.run("what is the capital of Australia", Control()).summary)
        self.assertEqual(self.agent.run("what is 15% of 240", Control()).summary, "36")

    def test_what_it_cannot_do_is_no_success(self) -> None:
        result = self.agent.run("fill this form with my details", Control())
        self.assertFalse(result.success)
        self.assertIn("That takes several steps", result.summary)  # no AI for tasks here: it says so and guesses nothing

    def test_a_failed_command_says_why_and_guesses_nothing(self) -> None:
        self.host.ask = lambda _: "no"  # type: ignore[method-assign]
        with mock.patch.object(self.agent, "_do_open_app", side_effect=FileNotFoundError("I found no app called Blub.")):
            result = self.agent.run("open Blub", Control())
        self.assertFalse(result.success)
        self.assertIn("say the name once more", result.summary)
        self.agent.brain.chat.assert_not_called()

    def test_research_uses_the_rules_and_the_offline_ai(self) -> None:
        worker = browse.Researcher(self.agent.groq, Control(), lambda _: None, "chrome", ())
        self.assertEqual(worker._questions("solar panels", 2), ["solar panels", "solar panels explained"])
        self.assertEqual(worker._summarize("football", "Scooters", PAGE), "")

    def test_guide_points_at_what_is_named(self) -> None:
        result = self.agent.run("where is the Send button", Control(), mode="guide")
        self.assertTrue(result.success, result.summary)
        self.assertTrue(self.host.drawn)


class FirstStartTests(unittest.TestCase):
    def app(self) -> Any:
        app = mock.Mock(getting_brain=False, shown_percent=-1, closing=threading.Event())
        app.ui_queue.put = lambda job: job()
        return app

    def wait(self, app: Any) -> None:
        deadline = time.monotonic() + 3
        while app.getting_brain and time.monotonic() < deadline:
            time.sleep(0.01)

    def test_everything_is_downloaded_by_itself(self) -> None:
        app = self.app()
        with mock.patch.object(brain, "installed", return_value=False), mock.patch.object(ears, "missing", return_value=["large"]), \
             mock.patch.object(ears, "download") as speech, mock.patch.object(brain, "download") as ai:  # fmt: skip
            ui.App._prepare_offline(app)
            self.wait(app)
        speech.assert_called_once()
        ai.assert_called_once()
        self.assertIn("talking are ready", app.write.call_args[0][0])

    def test_without_internet_it_tries_again(self) -> None:
        app = self.app()
        app.closing = mock.Mock(is_set=lambda: False, wait=mock.Mock())
        with mock.patch.object(brain, "installed", return_value=False), mock.patch.object(ears, "missing", return_value=[]), \
             mock.patch.object(brain, "download", side_effect=[OSError("no internet"), OSError("no internet"), None]):  # fmt: skip
            ui.App._prepare_offline(app)
            self.wait(app)
        said = [c[0][0] for c in app.write.call_args_list]
        self.assertEqual(sum("keep trying" in s for s in said), 1)
        self.assertIn("talking are ready", said[-1])

    def test_speech_stays_here(self) -> None:
        app = mock.Mock(settings=Settings())
        app._local_speech.return_value = True
        app.ears.ready, app.ears.readings.return_value, app.pending = True, ["open Chrome"], None
        app._special.return_value = ""
        app.agent.heard.return_value.text = "open Chrome"
        app.agent.for_the_quick_look.return_value = False
        self.assertEqual(ui.App._understood(app, bytes(60), app.agent), "open Chrome")
        app.agent.groq.transcribe.assert_not_called()

    def test_long_speech_is_heard_in_parts(self) -> None:
        heard = ears.Ears()
        heard._recogniser = object()
        with mock.patch.object(heard, "_hear", side_effect=lambda samples: f"part{len(samples) // 16_000}") as hear:
            self.assertEqual(len(heard.hear_all(array("h", bytes(2 * 16_000 * 45))).split()), 4)
        self.assertTrue(all(len(c[0][0]) <= ears.MAX_SECONDS * 16_000 for c in hear.call_args_list))


class PlanTests(unittest.TestCase):
    def may(self, answer: Any, seen: float = 0) -> tuple[str, Settings]:
        settings = Settings(plan_seen=seen)
        with mock.patch.object(account, "status", side_effect=[answer]), mock.patch.object(Settings, "save"):
            return account.may_run(settings), settings

    def test_an_ended_plan_stops_and_a_lost_connection_does_not(self) -> None:
        text, settings = self.may({"plan": "trial", "days_left": 3})
        self.assertEqual(text, "")
        self.assertGreater(settings.plan_seen, time.time() - 5)
        self.assertIn("trial has ended", self.may({"plan": "trial", "days_left": 0})[0])
        self.assertEqual(self.may(account.Unreachable("away"), time.time() - 86400)[0], "")
        self.assertIn("7 days", self.may(account.Unreachable("away"), time.time() - 8 * 86400)[0])
        self.assertEqual(self.may(account.AccountError("This key is blocked."), time.time())[0], "This key is blocked.")


if __name__ == "__main__":
    unittest.main()
