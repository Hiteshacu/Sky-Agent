"""Offline tests: no Groq calls, no real mouse or keyboard."""

from __future__ import annotations

import json
import random
import unittest
from array import array
from pathlib import Path
from typing import Any
from unittest import mock

from skyagent import agent as agent_module
from skyagent import instant, planner, product, research, safety, voice
from skyagent.config import Settings
from skyagent.groq import ChatReply, Usage, model_options, parse_wait
from skyagent.inputs import Control, parse_keys
from skyagent.planner import Plan, Step
from skyagent.safety import Level
from skyagent.screen import Element, Observation
from skyagent.winapi import Rect, WindowInfo


def setUpModule() -> None:
    """These tests also cover the online services, which are switched off in the product for now."""
    switch = mock.patch.object(product, "ONLINE_AI", True)
    switch.start()
    unittest.addModuleCleanup(switch.stop)

def element(id: int, kind: str, name: str, **extra: Any) -> Element:
    return Element(id, kind, name, Rect(100 * id, 100, 100 * id + 80, 130), **extra)


def observation(process: str = "chrome.exe", elements: list[Element] | None = None) -> Observation:
    window = WindowInfo(1234, "Test window", "Chrome_WidgetWin_1", process, 99)
    return Observation(window, Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1080), elements or [], "")


class InstantTests(unittest.TestCase):
    def check(self, text: str, expected: list[tuple[str, dict[str, Any]]] | None) -> None:
        commands = instant.parse(text)
        got = None if commands is None else [(c.action, c.args) for c in commands]
        self.assertEqual(got, expected, text)

    def test_open_apps(self) -> None:
        self.check("open a Chrome", [("open_app", {"name": "Chrome"})])
        self.check("Open Bowler browser", [("open_app", {"name": "Bowler"})])
        self.check("please open notepad.", [("open_app", {"name": "notepad"})])

    def test_search(self) -> None:
        self.check("search WhatsApp", [("web_search", {"query": "WhatsApp", "browser": None})])
        self.check(
            "open chrome and search AI trading bots",
            [("web_search", {"query": "AI trading bots", "browser": "chrome"})],
        )
        self.check("search salt and pepper", [("web_search", {"query": "salt and pepper", "browser": None})])

    def test_sequences(self) -> None:
        self.check(
            "open notepad and type hi",
            [("open_app", {"name": "notepad", "new_window": True}), ("type", {"text": "hi"})],
        )
        self.check(
            "open chrome then search whatsapp",
            [("open_app", {"name": "chrome"}), ("web_search", {"query": "whatsapp", "browser": None})],
        )

    def test_keys_and_scroll(self) -> None:
        self.check("press ctrl shift t", [("press", {"keys": "ctrl+shift+t", "times": 1})])
        self.check("press page down", [("press", {"keys": "pagedown", "times": 1})])
        self.check("new tab", [("press", {"keys": "ctrl+t"})])
        self.check("scroll down a lot", [("scroll", {"direction": "down", "amount": 10})])

    def test_urls(self) -> None:
        self.check("go to youtube.com in brave", [("open_url", {"url": "youtube.com", "browser": "brave"})])

    def test_spoken_sentences(self) -> None:
        self.check("Open Chrome. Search for WhatsApp.", [
            ("open_app", {"name": "Chrome"}), ("web_search", {"query": "WhatsApp", "browser": None})])
        self.check("type hello and press enter", [("type", {"text": "hello"}), ("press", {"keys": "enter"})])
        self.check("can you open notepad for me please", [("open_app", {"name": "notepad"})])
        self.check("Open YouTube and search lofi music", [
            ("open_url", {"url": "https://www.youtube.com/results?search_query=lofi+music", "browser": None})])

    def test_needs_the_model(self) -> None:
        for text in (
            "in Hitesh, please message hello",
            "forward the last message to Hitesh",
            "do a deep web search over AI option trading algorithms and mail it to Asha",
        ):
            self.check(text, None)

    def test_all_parsed_keys_exist(self) -> None:
        for keys in instant._KEY_NAMES.values():
            for one in keys.split():  # some are pressed one after the other
                parse_keys(one)


class SafetyTests(unittest.TestCase):
    def test_clicks(self) -> None:
        self.assertEqual(safety.for_click(element(1, "button", "Send")).level, Level.COUNTDOWN)
        self.assertEqual(safety.for_click(element(1, "button", "Delete chat")).level, Level.ALLOW)
        self.assertEqual(safety.for_click(element(1, "button", "Buy now")).level, Level.ALLOW)
        self.assertEqual(safety.for_click(element(1, "link", "Images")).level, Level.NONE)
        for label in ("Finish cancellation", "Cancel booking", "Yes, cancel", "Cancel my appointment", "End subscription"):
            self.assertEqual(safety.for_click(element(1, "button", label)).level, Level.ALLOW, label)
        for label in ("Cancel", "Keep my membership", "Cancellation policy", "Stop", "Stop video"):  # these end nothing
            self.assertEqual(safety.for_click(element(1, "button", label)).level, Level.NONE, label)
        self.assertEqual(safety.for_click(None).level, Level.NONE)

    def test_enter(self) -> None:
        obs = observation()
        search = element(1, "combobox", "Search Google or type a URL")
        composer = element(2, "edit", "Type a message")
        self.assertEqual(safety.for_enter(search, obs).level, Level.NONE)
        self.assertEqual(safety.for_enter(composer, obs).level, Level.COUNTDOWN)
        notepad = observation("notepad.exe")
        self.assertEqual(safety.for_enter(element(3, "document", "Text editor"), notepad).level, Level.NONE)
        self.assertEqual(safety.for_enter(None, observation("whatsapp.exe")).level, Level.COUNTDOWN)

    def test_passwords_and_keys(self) -> None:
        self.assertEqual(safety.for_typing(element(1, "edit", "Password", password=True)).level, Level.REFUSE)
        obs = observation("explorer.exe")
        self.assertEqual(safety.for_keys("shift+delete", None, obs).level, Level.ALLOW)
        self.assertEqual(safety.for_keys("delete", None, obs).level, Level.ALLOW)
        self.assertEqual(safety.for_keys("ctrl+t", None, obs).level, Level.NONE)


class GroqHelperTests(unittest.TestCase):
    def test_parse_wait(self) -> None:
        self.assertAlmostEqual(parse_wait("Please try again in 7.5s."), 7.5)
        self.assertAlmostEqual(parse_wait("try again in 2m30s"), 150)
        self.assertAlmostEqual(parse_wait("try again in 450ms"), 0.45)

    def test_model_options(self) -> None:
        self.assertEqual(model_options("openai/gpt-oss-120b", True)["reasoning_effort"], "low")
        self.assertEqual(model_options("qwen/qwen3.8-27b", True)["reasoning_effort"], "none")


class ResearchRenderTests(unittest.TestCase):
    def test_markdown_and_html(self) -> None:
        findings = [research.Finding("What is X?", "X is **great**.", [("Site", "https://example.com/")])]
        markdown = research._to_markdown("Topic <b>", "## Overview\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |", findings)
        self.assertIn("https://example.com/", markdown)
        html = research._to_html("Topic <b>", markdown)
        self.assertIn("<table", html)
        self.assertIn("<li>", html)
        self.assertNotIn("<b>", html.split("<body", 1)[1].split("</h1>", 1)[0])


class FakeHost:
    def __init__(self, approve: bool = True) -> None:
        self.approve = approve
        self.confirms: list[tuple[str, Level]] = []
        self.messages: list[str] = []
        self.research: list[tuple[str, str]] = []
        self.drawn: list[Any] = []

    def status(self, text: str, state: str = "working") -> None:
        pass

    def say(self, text: str) -> None:
        self.messages.append(text)

    def confirm(self, description: str, level: Level, countdown: int) -> bool:
        self.confirms.append((description, level))
        return self.approve

    def ask(self, question: str) -> str | None:
        return "Hitesh Kumar"

    def point(self, x: int, y: int, note: str = "") -> None:
        pass

    def draw(self, shapes: list[Any], seconds: float) -> None:
        self.drawn += shapes

    def clear_drawings(self) -> None:
        self.drawn.clear()

    def own_window(self, hwnd: int) -> bool:
        return False

    def target_window(self) -> int:
        return 0

    def start_research(self, topic: str, depth: str) -> None:
        self.research.append((topic, depth))


def call(name: str, **args: Any) -> dict[str, Any]:
    return {"id": name, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class FakeGroq:
    def __init__(self, turns: list[list[dict[str, Any]]]) -> None:
        self.turns = turns
        self.seen: list[list[dict[str, Any]]] = []
        self.usage = Usage()

    def chat(self, models: Any, messages: list[dict[str, Any]], tools: Any = None, **_: Any) -> ChatReply:
        self.seen.append(messages)
        calls = self.turns.pop(0)
        return ChatReply(models[0], "", calls, {}, None)  # type: ignore[arg-type]


class AgentLoopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.screen = observation(
            "chrome.exe",
            [element(1, "edit", "Search", focused=True, editable=True), element(2, "button", "Send"), element(3, "edit", "Type a message", editable=True)],
        )
        patches = [
            mock.patch.object(agent_module.screen, "observe", return_value=self.screen),
            mock.patch.object(agent_module.screen, "glance", return_value=self.screen),
            mock.patch.object(agent_module.screen, "annotated_jpeg", return_value="data:image/jpeg;base64,"),
            mock.patch.object(agent_module.winapi, "foreground_window", return_value=1234),
            mock.patch.object(agent_module.winapi, "root_window", side_effect=lambda h: h),
            mock.patch.object(agent_module.winapi, "app_windows", return_value=[]),
            mock.patch.object(agent_module.inputs, "click"),
            # Nothing in a test may start a program or open a file on this PC.
            mock.patch.object(agent_module.apps.subprocess, "Popen", side_effect=AssertionError("a test started a program")),
            mock.patch.object(agent_module.screen, "scroll_areas", return_value=[]),
            mock.patch.object(agent_module, "_picture", side_effect=lambda _: None),
            mock.patch.object(agent_module.winapi.user32, "IsWindow", return_value=True),
            mock.patch.object(agent_module.inputs, "type_text"),
            mock.patch.object(agent_module.inputs, "press"),
            mock.patch.object(agent_module.inputs, "release_modifiers"),
            mock.patch.object(agent_module.Agent, "_log"),
            mock.patch.object(agent_module.screen, "selected_text_length", return_value=0),
            mock.patch.object(agent_module.screen, "focus_left", return_value=False),
        ]
        self.mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)

    def make(self, turns: list[list[dict[str, Any]]], approve: bool = True) -> tuple[agent_module.Agent, FakeHost, FakeGroq]:
        host = FakeHost(approve)
        settings = Settings(groq_api_key="test-key", send_countdown_seconds=0, screenshots="never")
        agent = agent_module.Agent(settings, host)
        fake = FakeGroq(turns)
        agent.groq = fake  # type: ignore[assignment]
        # One desktop step by default; tests that need more pass their own plan.
        agent.understand = lambda text, **_: Plan("tasks", [Step("desktop", text)], "", text)  # type: ignore[method-assign]
        return agent, host, fake

    def test_message_flow_asks_before_sending(self) -> None:
        agent, host, fake = self.make([
            [call("type_text", id=3, text="hello", enter=True)],
            [call("done", summary="Sent hello to Hitesh.")],
        ])  # fmt: skip
        result = agent.run("reply hello in this chat", Control())
        self.assertTrue(result.success, result)
        self.assertEqual(len(host.confirms), 1)
        self.assertEqual(host.confirms[0][1], Level.COUNTDOWN)
        self.assertIn("hello", host.confirms[0][0])
        agent_module.inputs.press.assert_called_with("enter", mock.ANY)  # type: ignore[attr-defined]

    def test_send_button_prompt_shows_what_is_in_the_box(self) -> None:
        self.screen.elements[2] = element(3, "edit", "Type a message to Hitesh", editable=True, value="late by 15 minutes")
        self.screen.elements.append(element(4, "edit", "Password", editable=True, password=True, value="secret"))
        agent, host, fake = self.make([[call("click", id=2)], [call("done", summary="ok")]])
        agent.run("send it", Control())
        self.assertIn('Type a message to Hitesh: "late by 15 minutes"', host.confirms[0][0])
        self.assertNotIn("secret", host.confirms[0][0])

    def test_cancelled_send_stops_without_pressing_enter(self) -> None:
        agent, host, fake = self.make([[call("type_text", id=3, text="hello", enter=True)]], approve=False)
        result = agent.run("reply hello in this chat", Control())
        self.assertFalse(result.success)
        self.assertIn("cancelled", result.summary)
        agent_module.inputs.type_text.assert_not_called()  # type: ignore[attr-defined]

    def test_screen_ids_not_reused_after_change(self) -> None:
        agent, host, fake = self.make([
            [call("click", id=1), call("click", id=2)],
            [call("done", summary="ok")],
        ])  # fmt: skip
        result = agent.run("use the search, then whatever is next to it", Control())
        self.assertTrue(result.success)
        self.assertEqual(agent_module.inputs.click.call_count, 1)  # type: ignore[attr-defined]
        self.assertTrue(any("screen changed" in s for s in result.steps))
        self.assertEqual(len(fake.seen), 2)

    def test_unknown_element_is_reported_to_model(self) -> None:
        agent, host, fake = self.make([[call("click", id=99)], [call("done", summary="gave up", success=False)]])
        result = agent.run("click the thing", Control())
        self.assertFalse(result.success)
        self.assertIn("no element #99", " ".join(result.steps))
        last_prompt = fake.seen[-1][1]["content"]
        self.assertIn("no element #99", last_prompt)

    def test_password_field_is_refused(self) -> None:
        self.screen.elements.append(element(4, "edit", "Password", password=True))
        agent, host, fake = self.make([[call("type_text", id=4, text="hunter2")], [call("done", summary="asked")]])
        agent.run("log me in", Control())
        agent_module.inputs.type_text.assert_not_called()  # type: ignore[attr-defined]

    def test_instant_command_skips_model(self) -> None:
        agent, host, fake = self.make([])
        with mock.patch.object(agent_module.apps, "open_app", return_value=agent_module.apps.OpenResult("Opened Notepad.", 1)):
            result = agent.run("open notepad and type hi", Control())
        self.assertTrue(result.success, result)
        self.assertEqual(fake.seen, [])
        agent_module.inputs.type_text.assert_called_once()  # type: ignore[attr-defined]

    def test_repeated_action_is_caught(self) -> None:
        same = [call("type_text", id=1, text="poem")]
        agent, host, fake = self.make([same, same, same, same])
        result = agent.run("write a poem", Control())
        self.assertFalse(result.success)
        self.assertIn("repeating", result.summary)
        self.assertEqual(agent_module.inputs.type_text.call_count, 1)  # type: ignore[attr-defined]

    def test_plain_answer_finishes(self) -> None:
        agent, host, fake = self.make([[call("wait", seconds=0.5)]])
        fake.turns.append([])
        original = fake.chat

        def chat(*args: Any, **kwargs: Any) -> ChatReply:
            reply = original(*args, **kwargs)
            if not reply.tool_calls:
                reply.content = "It is 17 degrees."
            return reply

        fake.chat = chat  # type: ignore[method-assign]
        result = agent.run("what is the temperature", Control())
        self.assertTrue(result.success)
        self.assertEqual(result.summary, "It is 17 degrees.")

    def test_wrong_window_blocks_typing(self) -> None:
        agent, host, fake = self.make([[call("type_text", text="hi")], [call("done", summary="x")]])
        with mock.patch.object(agent_module.winapi, "foreground_window", side_effect=[1234] + [999] * 50), \
             mock.patch.object(agent_module.winapi, "focus_window", return_value=False), \
             mock.patch.object(agent_module.winapi, "window_text", return_value="Notepad"):
            result = agent.run("write hi in the box", Control())
        agent_module.inputs.type_text.assert_not_called()  # type: ignore[attr-defined]
        self.assertTrue(any("not in front" in s for s in result.steps), result.steps)

    def test_plan_sends_writing_to_groq_and_puts_it_in_place(self) -> None:
        agent, host, fake = self.make([[call("insert_result", result="R1", id=1)], [call("done", summary="Written.")]])
        plan = Plan("tasks", [
            Step("research", "solar power"),
            Step("groq", "Write a leave letter", needed_later=True),
            Step("desktop", "Put the result of step 2 in the box"),
        ], "", "do a deep research on solar power on Groq, write a leave letter and put it in the box")  # fmt: skip
        with mock.patch.object(agent_module.research, "ask", return_value="Dear Sir, " + "x" * 300) as ask, \
             mock.patch.object(agent_module.inputs, "enter_long_text") as paste:
            result = agent.run("...", Control(), plan)
        self.assertTrue(result.success, result)
        self.assertEqual(host.research, [("solar power", "deep")])
        ask.assert_called_once()
        self.assertTrue(paste.call_args[0][0].startswith("Dear Sir"))
        self.assertIn("R1", fake.seen[0][1]["content"])

    def test_correction_while_working_reaches_the_model(self) -> None:
        agent, host, fake = self.make([[call("click", id=1), call("click", id=1)], [call("done", summary="ok")]])
        control = Control()
        agent_module.inputs.click.side_effect = lambda *a, **k: control.tell("use the other box")  # type: ignore[attr-defined]
        result = agent.run("click the yellow thing", control)
        self.assertTrue(result.success)
        self.assertEqual(agent_module.inputs.click.call_count, 1)  # type: ignore[attr-defined]
        self.assertNotIn("NEW INSTRUCTION", fake.seen[0][1]["content"])
        self.assertIn("NEW INSTRUCTION from the user (takes priority): use the other box", fake.seen[1][1]["content"])

    def test_send_replaced_by_a_correction_continues(self) -> None:
        agent, host, fake = self.make([
            [call("type_text", id=3, text="6 pm", enter=True)],
            [call("done", summary="ok")],
        ], approve=False)  # fmt: skip
        control = Control()
        real = host.confirm

        def confirm(*args: Any) -> bool:
            control.tell("say 7 pm")
            return real(*args)

        host.confirm = confirm  # type: ignore[method-assign]
        result = agent.run("reply 6 pm in this chat", control)
        self.assertTrue(result.success, result)
        agent_module.inputs.type_text.assert_not_called()  # type: ignore[attr-defined]
        self.assertIn("say 7 pm", fake.seen[1][1]["content"])

    def test_correction_applies_to_later_steps(self) -> None:
        agent, host, fake = self.make([[call("done", summary="a")], [call("done", summary="b")]])
        control = Control()
        control.tell("jazz instead of lofi")
        plan = Plan("tasks", [Step("desktop", "look around"), Step("desktop", "search lofi")], "", "x")
        with mock.patch.object(agent_module.apps, "open_url") as opened:
            agent.run("x", control, plan)
        opened.assert_not_called()  # the outdated simple command must not run
        self.assertIn("jazz instead of lofi", fake.seen[1][1]["content"])

    def test_result_is_not_pasted_twice(self) -> None:
        same = [call("insert_result", result="R1", id=1)]
        agent, host, fake = self.make([same, same, [call("done", summary="ok")]])
        agent.results["R1"] = "x" * 500
        with mock.patch.object(agent_module.inputs, "enter_long_text") as paste:
            result = agent.run("put it in the box", Control())
        self.assertTrue(result.success)
        paste.assert_called_once()

    def test_failed_step_stops_the_rest(self) -> None:
        agent, host, fake = self.make([[call("done", summary="No such chat.", success=False)]])
        plan = Plan("tasks", [Step("desktop", "find the chat"), Step("desktop", "attach a file")], "", "x")
        result = agent.run("x", Control(), plan)
        self.assertFalse(result.success)
        self.assertIn("Not done yet: attach a file", result.summary)

    def test_ignored_speech_does_nothing(self) -> None:
        agent, host, fake = self.make([])
        result = agent.run("x", Control(), Plan("ignore"))
        self.assertEqual((result.summary, fake.seen, agent.memory), ("", [], []))

    def test_stop(self) -> None:
        agent, host, fake = self.make([[call("wait", seconds=5)]])
        control = Control()
        control.stop()
        result = agent.run("anything", control)
        self.assertEqual(result.summary, "Stopped.")


class PlannerTests(unittest.TestCase):
    def parse(self, data: dict[str, Any], running: bool = False, spoken: bool = True) -> Plan | None:
        return planner.parse_plan(json.dumps(data), "words", running, spoken)

    def test_rules(self) -> None:
        step = {"kind": "desktop", "instruction": "open Chrome", "web": False, "needed_later": False}
        self.assertEqual(self.parse({"kind": "change", "reply": "", "steps": [step]}).kind, "tasks")  # type: ignore[union-attr]
        self.assertEqual(self.parse({"kind": "change", "reply": "", "steps": [step]}, running=True).kind, "change")  # type: ignore[union-attr]
        self.assertEqual(self.parse({"kind": "ignore", "reply": "", "steps": []}).kind, "ignore")  # type: ignore[union-attr]
        typed = self.parse({"kind": "ignore", "reply": "", "steps": []}, spoken=False)
        self.assertEqual((typed.kind, typed.steps[0].instruction), ("tasks", "words"))  # type: ignore[union-attr]
        self.assertIsNone(planner.parse_plan("sorry", "words", False, False))


class PageReadyTests(unittest.TestCase):
    def test_toolbar_alone_is_not_a_loaded_page(self) -> None:
        from skyagent import screen

        def node(kind: int, *box: int) -> tuple[Any, dict[int, object]]:
            return screen.Rect(*box), {screen._TYPE: kind}

        toolbar = [node(50000, x, 5, x + 20, 25) for x in range(0, 400, 25)]
        page = node(50030, 0, 100, 1000, 800)
        self.assertEqual(screen._page_items([*toolbar, page]), 0)
        self.assertEqual(screen._page_items([*toolbar, page, node(50004, 10, 200, 90, 240)]), 1)


class PlainTextTests(unittest.TestCase):
    def test_markdown_for_the_bar(self) -> None:
        text = "## Title\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n**Bold** and `code`, 2 * 3 * 4\n- item\n---\n"
        self.assertEqual(research.plain(text), "Title\n\nBold and code, 2 * 3 * 4\n• item")
        report = research.Report("t", text, [], Path("b"))
        self.assertTrue(report.short().startswith("Bold and code"))


class ListeningTests(unittest.TestCase):
    def feed(self, segmenter: voice.Segmenter, level: int, seconds: float) -> list[Any]:
        rng = random.Random(1)
        blocks = int(seconds / voice.BLOCK_SECONDS)
        out = [segmenter.feed(array("h", (round(rng.gauss(0, level)) for _ in range(voice.BLOCK)))) for _ in range(blocks)]
        return [u for u in out if u is not None]

    def test_two_sentences_become_two_utterances(self) -> None:
        s = voice.Segmenter()
        found = self.feed(s, 40, 1.0)
        for _ in range(2):
            found += self.feed(s, 2500, 1.5) + self.feed(s, 40, 0.4) + self.feed(s, 2500, 0.5) + self.feed(s, 40, 1.5)
        self.assertEqual(len(found), 2)
        self.assertTrue(all(2.4 < len(u) / voice.SAMPLE_RATE < 4.0 for u in found))

    def test_clicks_and_steady_noise_are_not_speech(self) -> None:
        s = voice.Segmenter()
        self.assertEqual(self.feed(s, 40, 1) + self.feed(s, 4000, 0.1) + self.feed(s, 40, 2), [])
        self.assertEqual(self.feed(s, 70, 20), [])


class PromptReplyTests(unittest.TestCase):
    def reply(self, kind: str, level: Level, words: str, spoken: bool) -> Any:
        from skyagent import ui

        request = ui._Request(kind, "x", level)
        app = mock.Mock(pending=request, doubtful=False)
        used = ui.App._reply_to_prompt(app, words, ui._plain(words), spoken)
        return (app._answer.call_args[0][0] if app._answer.called else "asked again") if used else "instruction"

    def test_voice_approvals(self) -> None:
        self.assertIs(self.reply("confirm", Level.COUNTDOWN, "Yes, send it.", True), True)
        self.assertIs(self.reply("confirm", Level.COUNTDOWN, "No.", True), False)
        self.assertEqual(self.reply("confirm", Level.COUNTDOWN, "no, say 7 pm", True), "instruction")
        # Deleting or paying needs the exact word, not a stray "yes".
        self.assertEqual(self.reply("confirm", Level.ALLOW, "Yes.", True), "asked again")
        self.assertIs(self.reply("confirm", Level.ALLOW, "Allow.", True), True)
        self.assertIs(self.reply("continue", Level.ALLOW, "Continue", True), True)
        self.assertEqual(self.reply("ask", Level.NONE, "Hitesh Kumar", True), "Hitesh Kumar")


class SettingsTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        import tempfile

        from skyagent import config

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(config, "DATA_DIR", Path(folder)), mock.patch.object(
            config, "SETTINGS_FILE", Path(folder) / "settings.json"
        ):
            settings = Settings(preferred_browser="edge", max_steps=9)
            settings.save()
            loaded = Settings.load()
        self.assertEqual(loaded.preferred_browser, "edge")
        self.assertEqual(loaded.max_steps, 9)


if __name__ == "__main__":
    unittest.main()
