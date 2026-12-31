"""Keys for Claude, ChatGPT, Grok and Nemotron, the open source model on this PC, and going on after faults."""

import http.server
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from skyagent import brain, config, guard, hooks, localai, lock, providers, relay, taskbrain, voice
from skyagent.config import Settings
from skyagent.groq import GroqError
from tests import REAL_ONLINE, REAL_WAKE

FORM = {"type": "object", "properties": {"answer": {"type": "string", "enum": ["Seat L5", "Seat U2", "none"]}}, "required": ["answer"]}
ASKED = [{"role": "system", "content": "Choose."}, {"role": "user", "content": "Which seat?"}]
WORDS = 'I take this one: {"answer": "Seat L5"}'


class Service(http.server.BaseHTTPRequestHandler):
    """Answers like Anthropic, and like the services that speak OpenAI's protocol. ``plan``: what to do before that."""

    plan: list[Any] = []
    got: list[tuple[str, dict[str, str], dict[str, Any]]] = []
    models: list[dict[str, Any]] = []

    def log_message(self, *_: Any) -> None:
        pass

    def _send(self, status: int, body: Any, **headers: str) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        for name, value in {"Content-Length": str(len(raw)), **headers}.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        self._send(200, {"data": self.models})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.got.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        if self.plan and (next_one := self.plan.pop(0)) is not None:
            status, answer, *headers = next_one
            return self._send(status, answer, **(headers[0] if headers else {}))
        if self.path.endswith("/messages"):
            return self._send(200, {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": '{"answer": "Seat U2"}'}, {"type": "text", "text": WORDS}]})
        return self._send(200, {"choices": [{"finish_reason": "stop", "message": {"content": WORDS}}]})


class WithService(unittest.TestCase):
    def setUp(self) -> None:
        taskbrain._says_no.clear()
        taskbrain._no_form.clear()
        taskbrain._refused.clear()
        relay.clear()
        Service.plan, Service.got, Service.models = [], [], []
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Service)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.address = f"http://127.0.0.1:{server.server_port}/v1"
        patch = mock.patch.object(taskbrain.TaskBrain, "_online", REAL_ONLINE)
        patch.start()
        self.addCleanup(patch.stop)

    def mind(self, service: str) -> taskbrain.TaskBrain:
        return taskbrain.TaskBrain(providers.PROVIDERS[service].models[0], True, "test-key", service, self.address)

    def ask(self, service: str, **more: Any) -> dict[str, Any]:
        return self.mind(service).decide(ASKED, FORM, lambda: False, **more)


class Services(WithService):
    def test_all_of_them_give_the_same_answer(self) -> None:
        for service in ("claude", "openai", "grok", "nvidia"):
            with self.subTest(service):
                self.assertEqual(self.ask(service), {"answer": "Seat L5"})

    def test_what_claude_gets(self) -> None:
        self.ask("claude", deep=True)
        path, who, body = Service.got[0]
        self.assertEqual((path, who["x-api-key"], who["anthropic-version"]), ("/v1/messages", "test-key", "2026-10-21"))
        self.assertNotIn("authorization", who)
        self.assertEqual((body["model"], body["output_config"]["effort"], body["fallbacks"]), ("claude-opus-5-6", "medium", "default"))
        self.assertIn("Choose.", body["system"][0]["text"])
        self.assertEqual([m["role"] for m in body["messages"]], ["user"])
        self.assertFalse({"temperature", "thinking", "tool_choice"} & set(body))

    def test_what_chatgpt_and_grok_get(self) -> None:
        for service in ("openai", "grok"):
            Service.got.clear()
            self.ask(service)
            path, who, body = Service.got[0]
            self.assertEqual((path, who["authorization"], body["reasoning_effort"]), ("/v1/chat/completions", "Bearer test-key", "low"))
            self.assertFalse({"temperature", "max_tokens", "chat_template_kwargs"} & set(body))

    def test_a_switch_it_does_not_know(self) -> None:
        for service in ("claude", "openai"):
            Service.plan, Service.got = [(400, {"error": "unknown parameter"})] * 3, []
            self.assertEqual(self.ask(service), {"answer": "Seat L5"})
            self.assertFalse({"output_config", "response_format", "fallbacks", "reasoning_effort"} & set(Service.got[-1][2]))

    def test_reasons_in_plain_words(self) -> None:
        for service, status, body, words in (
            ("claude", 401, {}, "Claude does not accept your API key"), ("openai", 429, {"error": {"code": "insufficient_quota"}}, "no credit left at ChatGPT"),
            ("claude", 400, {"error": {"message": "Your credit balance is too low"}}, "no credit left at Claude"), ("grok", 403, {}, "Grok does not accept your API key"),
        ):  # fmt: skip
            with self.subTest(service=service, status=status):
                Service.plan, Service.got = [(status, body)], []
                taskbrain._refused.clear()
                with self.assertRaisesRegex(GroqError, words):
                    self.ask(service)
                self.assertEqual(len(Service.got), 1)

    def test_a_refusal_is_not_asked_again(self) -> None:
        Service.plan = [(200, {"stop_reason": "refusal", "content": []})]
        with self.assertRaisesRegex(GroqError, "Claude declined"):
            self.ask("claude")
        self.assertEqual(len(Service.got), 1)

    def test_busy_for_a_moment(self) -> None:
        for service in ("claude", "openai"):
            Service.plan = [(529, {}, {"Retry_After": "0.1"}), (429, {}, {"Retry_After": "0.1"})]
            self.assertEqual(self.ask(service), {"answer": "Seat L5"})

    def test_names_of_models_that_are_gone(self) -> None:
        Service.plan = [(404, {})] * len(providers.PROVIDERS["claude"].models)
        Service.models = [{"id": "claude-old-1", "created_at": "2024-01-01"}, {"id": "claude-new-9", "created_at": "2028-01-01"}]
        self.assertEqual(self.ask("claude"), {"answer": "Seat L5"})
        self.assertEqual(Service.got[-1][2]["model"], "claude-new-9")

    def test_free_words_too(self) -> None:
        shown: list[str] = []
        for service in ("claude", "openai"):
            self.assertIn("I take this one", self.mind(service).chat((), ASKED, max_tokens=50, on_text=shown.append).content)
        self.assertEqual(len(shown), 2)

    def test_the_small_ai_helps_out(self) -> None:
        small = brain.Brain()
        small.online = lambda: self.mind("claude")
        self.assertIn("I take this one", small.chat((), ASKED).content)
        Service.plan = [(401, {})]
        with mock.patch.object(brain, "installed", return_value=False), self.assertRaisesRegex(GroqError, "does not accept"):
            small.chat((), ASKED)


class Choice(unittest.TestCase):
    def test_each_key_goes_to_its_own_service(self) -> None:
        keys: Any = {f"{n}_api_key": f"{n}-key" for n in ("claude", "openai", "grok", "nvidia")}
        for name in ("claude", "openai", "grok", "nvidia"):
            mind = taskbrain.choose(Settings(task_ai="online", task_service=name, **keys))
            assert mind
            self.assertEqual((mind._key, mind._base, mind.model), (f"{name}-key", providers.PROVIDERS[name].base, providers.PROVIDERS[name].models[0]))

    def test_nothing_goes_out_by_itself(self) -> None:
        settings = Settings(claude_api_key="k", openai_api_key="k")
        self.assertIsNone(taskbrain.choose(settings))
        self.assertIsNone(taskbrain.talker(settings))
        self.assertFalse([m for m in providers.models(settings.other_keys()) if m.startswith(("claude", "openai", "grok"))])

    def test_nemotron_is_the_one_the_owner_named(self) -> None:
        self.assertEqual(providers.PROVIDERS["nvidia"].models[0], "nvidia/nemotron-3.5-lightning-30b-a3b")


class SavedSettings(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "settings.json"
        for name, value in (("SETTINGS_FILE", self.file), ("DATA_DIR", self.file.parent)):
            patch = mock.patch.object(config, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_broken_file(self) -> None:
        Settings(claude_api_key="test-key", chosen=True).save()
        self.file.write_text('{"chosen": tr', encoding="utf-8")
        again = Settings.load()
        self.assertEqual((again.claude_api_key, again.chosen), ("test-key", True))

    def test_wrong_values_are_left_out(self) -> None:
        self.file.write_text(json.dumps({"max_steps": "many", "hands_free": None, "task_model": 5, "browser_profile": "last", "unknown": 1}), encoding="utf-8")
        plain, again = Settings(), Settings.load()
        self.assertEqual((again.max_steps, again.hands_free, again.task_model, again.browser_profile), (plain.max_steps, plain.hands_free, plain.task_model, "last"))

    def test_a_removed_key_is_nowhere(self) -> None:
        settings = Settings(openai_api_key="test-key")
        settings.save()
        settings.openai_api_key = ""
        settings.save()
        self.assertFalse([f.name for f in self.file.parent.iterdir() if "test-key" in f.read_text(encoding="utf-8") or lock.MARK in f.read_text(encoding="utf-8")])

    def test_locked(self) -> None:
        with mock.patch.object(lock, "_call", side_effect=lambda name, data: data[::-1]):
            Settings(claude_api_key="test-key").save()
            self.assertNotIn("test-key", self.file.read_text(encoding="utf-8"))
            self.assertEqual(Settings.load().claude_api_key, "test-key")
        with mock.patch.object(lock, "_call", return_value=None):  # another account: the key is asked for again
            self.assertEqual(Settings.load().claude_api_key, "")


class GoingOn(unittest.TestCase):
    def test_started_again_after_a_crash_only(self) -> None:
        for codes, starts in (([0], 1), ([1], 1), ([0xC0000005, 0], 2), ([guard.FAULT, guard.AGAIN_PLEASE, 0], 3), ([0xC000013A], 1), ([-1073741819, 0], 2)):
            ran: list[list[str]] = []
            with mock.patch.object(guard, "begin"), self.subTest(codes):
                self.assertEqual(guard.watch(lambda command, left=codes: (ran.append(command), left.pop(0))[1], pause=0), 0)  # type: ignore[misc,func-returns-value]
                self.assertEqual(len(ran), starts)
                self.assertTrue(all(guard.AGAIN in c for c in ran[1:]) and guard.AGAIN not in ran[0])

    def test_not_for_ever(self) -> None:
        ran: list[int] = []
        with mock.patch.object(guard, "begin"), mock.patch.object(guard, "_tell") as told:
            self.assertEqual(guard.watch(lambda _: ran.append(1) or guard.FAULT, pause=0), guard.FAULT)
        self.assertEqual(len(ran), guard.FALLS + 1)
        told.assert_called_once()

    def test_no_words_of_the_user_in_the_notes(self) -> None:
        lines: list[str] = []
        with mock.patch.object(guard, "note", lines.append), mock.patch.dict(guard._seen, clear=True):
            for _ in range(12):
                guard.safely("here", lambda: {}["write to Maple Leaf"])
        self.assertEqual(len(lines), 2)  # the first and the tenth
        self.assertIn("KeyError at", lines[0])
        self.assertNotIn("Maple", "".join(lines))

    def test_a_loop_begins_again(self) -> None:
        left = [3]

        def work() -> None:
            left[0] -= 1
            raise RuntimeError

        with mock.patch.object(guard, "note"):
            guard.forever("test", work, lambda: left[0] <= 0)
        self.assertEqual(left, [0])

    def test_hooks_that_windows_took_away(self) -> None:
        h = hooks.GlobalHooks.__new__(hooks.GlobalHooks)
        h._thread, h._thread_id = mock.Mock(is_alive=lambda: True), 7  # type: ignore[assignment]
        now = time.monotonic()
        for idle, seen, again in ((0.0, now - 60, True), (300.0, now - 299, False), (0.0, now, False)):
            h._seen, h._renewed = seen, now - 100
            with mock.patch.object(hooks.winapi, "idle_seconds", return_value=idle), mock.patch.object(hooks, "_user32") as user32, self.subTest(idle=idle):
                h.check()
                self.assertEqual(user32.PostThreadMessageW.called, again)


class Microphone(unittest.TestCase):
    def listener(self, worked: list[bool], **more: Any) -> tuple[Any, list[str], mock.Mock]:
        ended: list[str] = []
        lost = mock.Mock()
        ear = voice.Listener(lambda _: None, ended.append, on_lost=lost, **more)

        def listen() -> str:
            if not worked:
                return "done"
            ear._heard_any = worked.pop(0)
            raise OSError("unplugged")

        ear._listen = listen  # type: ignore[method-assign]
        with mock.patch.object(voice, "RETRY", 0), mock.patch.object(voice, "_look_for_microphones"):
            ear._run()
        return ear, ended, lost

    def test_it_comes_back(self) -> None:
        _, ended, lost = self.listener([True, False, False])
        self.assertEqual(ended, ["done"])
        lost.assert_called_once()

    def test_there_never_was_one(self) -> None:
        _, ended, lost = self.listener([False, False])
        self.assertIn("Microphone problem", ended[0])
        lost.assert_not_called()


class OpenSource(unittest.TestCase):
    def test_a_model_that_fits(self) -> None:
        self.assertEqual([localai.fitting(gb) for gb in (32, 15.8, 11.9, 7.8, 3.9)], ["qwen3.5:9b", "qwen3.5:9b", "qwen3.5:4b", "qwen3.5:4b", ""])

    def test_it_is_not_started_again_and_again(self) -> None:
        with mock.patch.object(localai, "running", return_value=False), mock.patch.object(localai, "program", return_value="ollama"), mock.patch.object(localai, "_woke", [-1e9]), \
                mock.patch.object(localai.subprocess, "Popen", side_effect=OSError) as started:
            self.assertFalse(REAL_WAKE(0.1) or REAL_WAKE(0.1))
        started.assert_called_once()

    def test_no_room_on_the_disk(self) -> None:
        with mock.patch.object(localai, "running", return_value=False), mock.patch.object(localai, "program", return_value=""), \
                mock.patch.object(localai.shutil, "disk_usage", return_value=mock.Mock(free=3e9)), self.assertRaisesRegex(OSError, "not enough room"):
            localai.set_up("qwen3.5:9b", lambda *_: None, lambda: False)

    def test_the_app_tries_again_and_then_uses_it(self) -> None:
        from skyagent import ui

        app = mock.Mock(spec_set=["ui_queue", "getting_local", "settings", "closing", "tell_setup", "busy", "open_jobs", "listening", "panel", "write"])
        app.ui_queue, app.getting_local, app.busy, app.open_jobs, app.listening = ui.queue.Queue(), False, False, 0, None
        app.settings, app.closing = mock.Mock(setting_up="qwen3.5:9b"), mock.Mock(is_set=lambda: False)
        told: list[str] = []
        with mock.patch.object(localai, "set_up", side_effect=[OSError("no internet"), None]) as work, mock.patch.object(taskbrain, "check", return_value=["✓ works"]):
            ui.App.set_up_local_ai(app, lambda text, bad=False: told.append(text))
            ends = time.monotonic() + 10
            while app.getting_local and time.monotonic() < ends:
                time.sleep(0.01)
        while not app.ui_queue.empty():
            app.ui_queue.get()()
        self.assertEqual((work.call_count, app.settings.setting_up, app.getting_local), (2, "", False))
        self.assertIn("no internet", told[0])
        self.assertEqual(told[-1], "✓ works")

    def test_the_download_of_the_model(self) -> None:
        for last, good in (({"status": "success"}, True), ({"error": "no such model"}, False), ({"status": "pulling"}, False)):
            lines = [json.dumps(x).encode() + b"\n" for x in ({"digest": "a", "total": 3_400_000_000, "completed": 1_700_000_000}, last)] + [b""]
            line = mock.Mock()
            line.getresponse.return_value.readline.side_effect = lines
            seen: list[int] = []
            with mock.patch.object(localai.http.client, "HTTPConnection", return_value=line), self.subTest(last):
                if good:
                    localai._pull("qwen3.5:4b", lambda _, p: seen.append(p), lambda: False)
                    self.assertEqual(seen, [50])
                else:
                    self.assertRaises(OSError, localai._pull, "qwen3.5:4b", lambda *_: None, lambda: False)


if __name__ == "__main__":
    unittest.main()
