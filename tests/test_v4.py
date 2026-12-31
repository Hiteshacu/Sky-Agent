"""Offline tests for version 4: browsers, tabs, scrolling, more AI services, research in tabs."""

from __future__ import annotations

import base64
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from typing import Any
from unittest import mock

from skyagent import agent as agent_module
from skyagent import apps, browse, config, instant, product, providers, research, screen
from skyagent.config import Settings
from skyagent.groq import ChatReply, Groq, GroqError
from skyagent.inputs import Control
from skyagent.planner import Plan, Step
from skyagent.winapi import Rect, WindowInfo

from . import test_offline as base


def setUpModule() -> None:
    """These tests also cover the online services, which are switched off in the product for now."""
    switch = mock.patch.object(product, "ONLINE_AI", True)
    switch.start()
    unittest.addModuleCleanup(switch.stop)

def said(text: str) -> list[tuple[str, dict[str, Any]]] | None:
    commands = instant.parse(text)
    return None if commands is None else [(c.action, c.args) for c in commands]


class SpokenCommandTests(unittest.TestCase):
    def test_which_browser(self) -> None:
        for text, expected in {
            "Please open Chrome. Okay, later go to Edge browser.": [("open_app", {"name": "Chrome"}), ("open_app", {"name": "Edge"})],
            "switch to the Firefox": [("open_app", {"name": "Firefox"})],
            "um, okay so go to the browser": [("open_app", {"name": "browser"})],
            "go to specific browser": [("which_browser", {})],
            "open a new chrome window": [("open_app", {"name": "chrome", "new_window": True})],
            "open youtube in edge": [("open_url", {"url": "https://www.youtube.com/", "browser": "edge"})],
            "open Firefox and go to Gmail": [("open_url", {"url": "https://mail.google.com/", "browser": "firefox"})],
            "Close the browser": [("close_app", {"name": "browser"})],
            "close notepad": [("close_app", {"name": "notepad"})],
            "show me the browser history": None,
            "close all tabs": [("close_app", {"name": "browser", "all_tabs": True})],
            "open new browser": [("open_app", {"name": "browser", "new_window": True})],
        }.items():
            self.assertEqual(said(text), expected, text)

    def test_tabs_and_results(self) -> None:
        for text, expected in {
            "go to the first tab": [("press", {"keys": "ctrl+1"})],
            "go to tab 3": [("press", {"keys": "ctrl+3"})],
            "last tab": [("press", {"keys": "ctrl+9"})],
            "open three tabs": [("press", {"keys": "ctrl+t", "times": 3})],
            "Okay, open first link": [("open_result", {"n": 1})],
            "click on the second result": [("open_result", {"n": 2})],
        }.items():
            self.assertEqual(said(text), expected, text)

    def test_every_way_to_scroll(self) -> None:
        down, up = {"direction": "down"}, {"direction": "up"}
        for text, expected in {
            "Just scroll down": [down], "scroll up": [up], "scroll up down": [up, down], "down": [down], "go up": [up],
            "scroll": [down], "scroll a bit": [{**down, "amount": 2}], "scroll down a lot": [{**down, "amount": 10}],
            "scroll to the bottom": [{**down, "to_end": True}], "scroll all the way up": [{**up, "to_end": True}],
            "go to the top": [{**up, "to_end": True}], "scroll down till the end": [{**down, "to_end": True}],
            "scroll down two pages": [{**down, "pages": 2}], "keep scrolling down until I say stop": [{**down, "keep": True}],
            "scroll down slowly": [{**down, "keep": True}], "scroll the left side down": [{**down, "where": "left"}],
            "scroll down in the chat list": [{**down, "where": "chat list"}], "scroll right": [{"direction": "right"}],
        }.items():  # fmt: skip
            got = said(text)
            self.assertIsNotNone(got, text)
            self.assertEqual([a for _, a in got or []], expected, text)
            self.assertEqual({n for n, _ in got or []}, {"scroll"}, text)
        self.assertEqual(said("Go to left and scroll down."), [("look_at", {"where": "left"}), ("scroll", down)])
        for text in ("scroll down and find the price", "scroll down until you see the footer", "move the file down to the folder"):
            self.assertIsNone(said(text), text)
        self.assertEqual(said("type scroll down"), [("type", {"text": "scroll down"})])

    def test_research(self) -> None:
        words = "Type, I want you to do a deep web search over latest laptops and then open a notepad and write all the information in that"
        self.assertEqual(said(words), [("research", {"topic": "latest laptops", "depth": "deep", "browser": None})])
        self.assertEqual(
            said("open a tab and use my browser and do a deep research over solar pumps in edge"),
            [("research", {"topic": "solar pumps", "depth": "deep", "browser": "edge"})],
        )
        for text in ("do a deep research on tea and send it to Asha", "do a deep research on tea and make a slide"):
            self.assertIsNone(said(text), text)
        self.assertEqual(said("search for research on cancer"), [("web_search", {"query": "research on cancer", "browser": None})])


class Area(screen.ScrollArea):
    """A scrollable part whose position the tests set."""

    def __init__(self, rect: Rect, name: str = "", at: float = 0.0, stuck: bool = False) -> None:
        super().__init__(rect, name, None)
        self.at, self.stuck, self.moves = at, stuck, 0

    def percent(self, horizontal: bool = False) -> float:
        return self.at

    def jump(self, percent: float) -> bool:
        self.at = percent
        return True


class ScrollAndWindowTests(unittest.TestCase):
    make = base.AgentLoopTests.make

    def setUp(self) -> None:
        base.AgentLoopTests.setUp(self)  # type: ignore[arg-type]
        self.left = Area(Rect(0, 100, 500, 1000), "Chat list")
        self.main = Area(Rect(500, 100, 1900, 1000), "Messages")
        self.wheel: list[tuple[int, int, int]] = []

        def turn(x: int, y: int, notches: int, control: Control, horizontal: bool = False) -> None:
            self.wheel.append((x, y, notches))
            for area in (self.left, self.main):
                if area.rect.contains(x, y) and not area.stuck:
                    area.at = min(100.0, max(0.0, area.at + notches))

        for patch in (
            mock.patch.object(agent_module.screen, "scroll_areas", side_effect=lambda *_: [self.main, self.left]),
            mock.patch.object(agent_module.inputs, "scroll", side_effect=turn),
            mock.patch.object(agent_module.inputs, "move_to"),
            mock.patch.object(agent_module.winapi, "cursor_pos", return_value=(1900, 1070)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_left_side_stays_chosen(self) -> None:
        agent, _, fake = self.make([])
        for text in ("go to left and scroll down", "scroll down"):
            result = agent.run(text, Control())
            self.assertTrue(result.success, result)
        self.assertEqual((len(self.wheel), self.main.at, fake.seen), (2, 0.0, []))
        self.assertGreater(self.left.at, 0)
        agent.run("scroll the chat list up", Control())
        self.assertEqual(self.left.at, 7.0)

    def test_a_part_that_does_not_move_is_not_reported_as_scrolled(self) -> None:
        agent, _, _ = self.make([])
        self.main.stuck = True
        agent.run("scroll down", Control())
        self.assertGreater(self.left.at, 0)  # it tried the next part
        self.left.stuck, agent._spot = True, None
        with self.assertRaisesRegex(LookupError, "nothing in this window can be scrolled"):
            agent._do_scroll({"direction": "down"}, None, Control())

    def test_ends(self) -> None:
        agent, _, _ = self.make([])
        self.assertIn("scrolled to the bottom", agent.run("scroll to the bottom", Control()).summary)
        self.assertEqual(self.main.at, 100.0)
        self.assertIn("already at the bottom", agent.run("scroll down", Control()).summary)
        self.assertIn("scrolled up", agent.run("scroll up", Control()).summary)

    def test_keep_scrolling_ends_when_the_user_speaks(self) -> None:
        agent, _, _ = self.make([])
        control = Control()
        with mock.patch.object(control, "sleep", side_effect=lambda _: control.enough.set() if len(self.wheel) > 4 else None):
            result = agent.run("keep scrolling", control)
        self.assertEqual((result.success, result.summary), (True, "scrolled down and stopped."))
        self.assertFalse(control.easy.is_set())

    def test_closing_an_app(self) -> None:
        agent, host, _ = self.make([])
        windows = [WindowInfo(5, "News - Google Chrome", "Chrome_WidgetWin_1", "chrome.exe", 1),
                   WindowInfo(6, "notes - Notepad", "Notepad", "notepad.exe", 2)]
        with mock.patch.object(agent_module.winapi, "app_windows", return_value=windows), \
             mock.patch.object(agent_module.winapi.user32, "PostMessageW") as post, \
             mock.patch.object(agent_module.winapi.user32, "IsWindowVisible", return_value=False):
            self.assertEqual(agent.run("close the browser", Control()).summary, "closed browser.")
            self.assertEqual((post.call_args[0][:2], host.confirms), ((5, 0x10), []))
            agent._request = "tidy up my desktop"  # the model's own idea: ask first
            agent._do_close_app({"name": "notepad"}, None, Control())
            self.assertEqual((post.call_args[0][0], len(host.confirms)), (6, 1))
            with self.assertRaises(LookupError):
                agent._do_close_app({"name": "edge"}, None, Control())

    def test_drag_onto_the_bin_asks(self) -> None:
        agent, host, _ = self.make([], approve=False)
        self.screen.elements.append(base.element(9, "listitem", "Recycle Bin: delete"))
        with mock.patch.object(agent_module.inputs, "drag") as dragged, self.assertRaises(agent_module.Declined):
            agent._do_drag({"id": 1, "to_id": 9}, agent_module.TurnContext(self.screen), Control())
        dragged.assert_not_called()

    def test_every_step_carries_the_users_own_words(self) -> None:
        agent, _, _ = self.make([])
        agent._request = "write milk in the notes box and then tick mute"
        text = agent._messages("write milk", [], self.screen, False)[1]["content"]
        self.assertIn('own words were: "write milk in the notes box and then tick mute"', text)
        self.assertNotIn("own words", agent._messages("Write milk in the notes box, and then tick mute.", [], self.screen, False)[1]["content"])

    def test_only_one_screenshot_per_action(self) -> None:
        agent, _, _ = self.make([])
        offered: list[bool] = []

        def think(messages: Any, image: bool, control: Control, tools: Any) -> ChatReply:
            offered.append(any(t["function"]["name"] == "look" for t in tools))
            answer = base.call("look") if len(offered) < 3 else base.call("done", summary="ok")
            return ChatReply("m", "", [answer], {}, {})

        with mock.patch.object(agent, "_think", side_effect=think):
            result = agent._desktop("do something odd", Control()) if hasattr(agent, "_desktop") else agent.run("do something odd", Control(), Plan("tasks", [Step("desktop", "do something odd")], "", ""))
        self.assertEqual((result.success, offered), (True, [True, False, False]))

    def test_remember_about_me(self) -> None:
        agent, _, _ = self.make([])
        with mock.patch.object(Settings, "save") as saved:
            self.assertIn("I will remember", agent.run("Remember that I prefer tea.", Control()).summary)
        saved.assert_called_once()
        self.assertEqual(agent.settings.about_me, "I prefer tea")

    def test_research_plan_writes_notepad_only_once(self) -> None:
        agent, _, fake = self.make([])
        outcome = browse.Outcome("tea", [browse.Page("Tea", "https://tea.example", "- green")], "SUMMARY\nTea is a drink.\n\nMAIN FINDINGS\n- x")
        plan = Plan("tasks", [Step("research", "tea", needed_later=True), Step("desktop", "Open Notepad and write the result of step 1")],
                    "", "research tea in Firefox and write it in notepad")  # fmt: skip
        with mock.patch.object(agent, "_browse", return_value=outcome) as browsed:
            result = agent.run("...", Control(), plan)
        self.assertTrue(result.success, result)
        self.assertEqual((browsed.call_args[0][2], browsed.call_args[1]["notepad"], fake.seen), ("firefox", True, []))
        self.assertIn("Tea is a drink.", result.summary)
        self.assertNotIn("MAIN FINDINGS", result.summary)
        plan.steps = [Step("research", "tea", needed_later=True), Step("desktop", "Open Word and write the result of step 1")]
        fake.turns = [[base.call("done", summary="ok")]]
        with mock.patch.object(agent, "_browse", return_value=outcome) as browsed:
            agent.run("...", Control(), plan)
        self.assertFalse(browsed.call_args[1]["notepad"])


class ServiceTests(unittest.TestCase):
    def reply(self, content: str = "ok") -> Any:
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.headers.items.return_value = []
        response.read.return_value = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        return response

    def error(self, code: int, message: str, wrapped: bool = False) -> urllib.error.HTTPError:
        body: Any = {"error": {"message": message}}
        return urllib.error.HTTPError("x", code, "", {}, io.BytesIO(json.dumps([body] if wrapped else body).encode()))  # type: ignore[arg-type]

    def test_each_key_goes_only_to_its_own_service(self) -> None:
        client = Groq("groq-key", others={"gemini": "gemini-key", "openrouter": "router-key"})
        seen = {}
        with mock.patch("skyagent.groq._OPENER.open", side_effect=lambda r, timeout: seen.update({r.full_url: r}) or self.reply()):
            for model in ("openai/gpt-oss-20b", "gemini:gemini-3.5-flash-lite", "openrouter:openrouter/free", "local:qwen3.5:9b"):
                client.chat([model], [{"role": "user", "content": "x"}])
        got = {url.split("/")[2]: (r.get_header("Authorization"), json.loads(r.data)["model"]) for url, r in seen.items()}
        self.assertEqual(got, {
            "api.groq.com": ("Bearer groq-key", "openai/gpt-oss-20b"),
            "generativelanguage.googleapis.com": ("Bearer gemini-key", "gemini-3.5-flash-lite"),
            "openrouter.ai": ("Bearer router-key", "openrouter/free"),
            "127.0.0.1:11434": ("Bearer none", "qwen3.5:9b"),
        })  # fmt: skip

    def test_used_up_or_refused_services_are_passed_over(self) -> None:
        client = Groq("k", others={"gemini": "g", "openrouter": "o"})
        models = ["gemini:a", "gemini:b", "openrouter:c", "openai/gpt-oss-20b"]
        answers: list[Any] = [
            self.error(429, "Quota exceeded: GenerateRequestsPerDayPerProject. Please retry in 5s", wrapped=True),
            self.error(400, "API key not valid", wrapped=True), self.error(404, "No such model"), self.reply("from Groq"),
        ]  # fmt: skip
        with mock.patch("skyagent.groq._OPENER.open", side_effect=answers) as opened:
            self.assertEqual(client.chat(models, [{"role": "user", "content": "x"}]).content, "from Groq")
            opened.side_effect = [self.reply("again")]
            client.chat(models, [{"role": "user", "content": "x"}])  # goes straight to Groq
        self.assertIn("gemini", client.refused)

    def test_nvidia_zai_and_deepgram(self) -> None:
        keys = {"nvidia": "nv", "zai": "za", "deepgram": "dg"}
        client = Groq("k", others=keys)
        sent: list[Any] = []

        def answer(request: Any, timeout: float) -> Any:
            sent.append(request)
            return self.reply("<think>hm, 2+2</think>\n4")

        tools = [{"type": "function", "function": {"name": "done", "parameters": {}}}]
        with mock.patch("skyagent.groq._OPENER.open", side_effect=answer):
            for model in ("nvidia:minimaxai/minimax-m3.1-flash", "zai:glm-4.7-flash"):
                self.assertEqual(client.chat([model], [{"role": "user", "content": "x"}], tools, tool_choice="required").content, "4")
        self.assertEqual([(r.full_url.split("/")[2], r.get_header("Authorization")) for r in sent],
                         [("integrate.api.nvidia.com", "Bearer nv"), ("api.z.ai", "Bearer za")])
        body = json.loads(sent[1].data)
        self.assertEqual((body["tool_choice"], body["thinking"], "max_completion_tokens" in body), ("auto", {"type": "disabled"}, False))
        self.assertFalse([m for m in providers.models(keys) if m.startswith("deepgram")])

    def test_work_goes_on_elsewhere_when_groq_is_used_up(self) -> None:
        client = Groq("k", others={"zai": "z", "nvidia": "n"})
        models = ["openai/gpt-oss-120b", "zai:glm-4.7-flash", "nvidia:minimaxai/minimax-m3.1-flash"]
        used_up = self.error(429, "Rate limit reached on requests per day (RPD). Please try again in 5h2m")
        broke = self.error(429, "Insufficient balance or no resource package. Please recharge.")
        with mock.patch("skyagent.groq._OPENER.open", side_effect=[used_up, broke, self.reply("done")]):
            self.assertEqual(client.chat(models, [{"role": "user", "content": "x"}]).model, models[2])
        self.assertIn("zai", client.refused)

    def test_a_model_that_hangs_is_left_alone_for_a_while(self) -> None:
        client = Groq("k", others={"nvidia": "n"})
        models = ["nvidia:a", "nvidia:b"]
        with mock.patch("skyagent.groq._OPENER.open", side_effect=[TimeoutError("The read operation timed out"), self.reply(), self.reply()]) as opened:
            for _ in range(2):
                self.assertEqual(client.chat(models, [{"role": "user", "content": "x"}]).model, "nvidia:b")
        self.assertEqual(opened.call_count, 3)

    def test_a_slow_service_is_not_waited_for_while_the_user_waits(self) -> None:
        client = Groq("k", others={"nvidia": "n"})
        waits: list[float] = []

        def answer(request: Any, timeout: float) -> Any:
            waits.append(timeout)
            if "nvidia" in request.full_url:
                raise TimeoutError("The read operation timed out")
            return self.reply()

        with mock.patch("skyagent.groq._OPENER.open", side_effect=answer):
            self.assertEqual(client.chat(["nvidia:a", "openai/gpt-oss-20b"], [{"role": "user", "content": "x"}], quick=True).model, "openai/gpt-oss-20b")
            client.chat(["nvidia:b", "openai/gpt-oss-20b"], [{"role": "user", "content": "x"}])
        self.assertEqual(waits, [12.0, 60.0, 40.0, 60.0])

    def test_deepgram_hears_when_whisper_is_used_up(self) -> None:
        client = Groq("k", others={"deepgram": "dg"})
        heard = mock.MagicMock()
        heard.__enter__.return_value = heard
        heard.headers.items.return_value = []
        heard.read.return_value = json.dumps({"results": {"channels": [{"alternatives": [{"transcript": "Open Chrome."}]}]}}).encode()
        daily = "Rate limit reached on requests per day (RPD). Please try again in 5h2m"
        with mock.patch("skyagent.groq._OPENER.open", side_effect=[self.error(429, daily), self.error(429, daily), heard]) as opened:
            self.assertEqual(client.transcribe(b"wav", vocabulary="Chrome, Asha Rao"), "Open Chrome.")
        request = opened.call_args[0][0]
        self.assertEqual((request.get_header("Authorization"), request.data), ("Token dg", b"wav"))
        self.assertIn("mip_opt_out=true&keyterm=Chrome&keyterm=Asha+Rao", request.full_url)
        with mock.patch("skyagent.groq._OPENER.open", side_effect=[heard]):  # straight there the next time
            client.transcribe(b"wav")

    def test_keys_on_this_pc_need_consent(self) -> None:
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "from-pc", "NVIDIA_API_KEY": "nv-pc"}):
            self.assertEqual(Settings().other_keys(), {})
            self.assertEqual(Settings(keys_from_this_pc=["nvidia"]).other_keys(), {"nvidia": "nv-pc"})  # only that one
            self.assertEqual(config.keys_on_this_pc()["gemini"], "from-pc")

    def test_the_screen_stays_with_groq_unless_allowed(self) -> None:
        host = base.FakeHost(True)
        agent = agent_module.Agent(Settings(groq_api_key="k", gemini_api_key="g"), host)
        self.assertTrue(research.thinkers(agent.groq)[0].startswith("gemini:"))
        self.assertEqual(agent._screen_helpers(seeing=True), [])
        agent.settings.others_see_screen = True
        self.assertTrue(agent._screen_helpers(seeing=True)[0].startswith("gemini:"))
        agent.settings.others_see_screen, agent.settings.others_first = False, True
        for image in (False, True):
            with mock.patch.object(agent.groq, "chat") as chat:
                agent._think([{"role": "system", "content": "s"}, {"role": "user", "content": [{"type": "text", "text": "t"}]}], image, Control())
            order = chat.call_args[0][0]
            self.assertTrue(order[0].startswith("gemini:"), order)
            self.assertFalse(order[-1].startswith("gemini:"), order)  # Groq is still there as the backup
        with mock.patch.object(agent.groq, "chat", side_effect=GroqError("x")) as chat:
            agent.understand("do something unusual")
        self.assertTrue(chat.call_args[0][0][0].startswith("gemini:"))
        self.assertEqual(providers.models({}, "qwen3.5:9b"), ["local:qwen3.5:9b"])


class BrowseTests(unittest.TestCase):
    def test_topic_without_the_chores(self) -> None:
        for text, topic in {
            "electric scooters under 1 lakh, read every page, collect the information and write it down in the notebook": "electric scooters under 1 lakh",
            "solar pumps and write all information in a notepad": "solar pumps", "how to read and write in Python": "how to read and write in Python",
            "laptops and phones": "laptops and phones",
        }.items():  # fmt: skip
            self.assertEqual(agent_module._topic(text), topic)

    def test_search_results(self) -> None:
        target = "https://www.pcmag.com/picks/the-best-laptops"
        code = "a1" + base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
        found = browse.results([
            ("Skip to main content", "https://www.google.com/x"), ("Sign in to your account", "https://accounts.google.com/a"),
            ("The Best Laptops We've Tested", f"https://www.bing.com/ck/a?!&&p=1&u={code}&ntb=1"),
            ("Buy a laptop today", "https://www.googleadservices.com/pagead/aclk?x=1"),
            ("PCMag", target), ("Laptop guide 2026", "https://www.rtings.com/laptop#top"),
        ])  # fmt: skip
        self.assertEqual(found, [("The Best Laptops We've Tested", target), ("Laptop guide 2026", "https://www.rtings.com/laptop")])
        own = browse.results([  # who searches "Gmail" gets pages of Google itself
            ("Google apps", "https://www.google.com/intl/en/about/products"), ("Sign in to your account", "https://accounts.google.com/a"),
            ("Gmail: Private and secure email Google https://www.google.com › gmail", "https://www.google.com/gmail/about/"), ("Gmail - Google Workspace mail.google.com › mail", "https://mail.google.com/mail/"),
        ])  # fmt: skip
        self.assertEqual([url for _, url in own], ["https://www.google.com/gmail/about/", "https://mail.google.com/mail/"])
        for url, ok in (("https://m.youtube.com/watch?v=1", False), ("https://a.com/x.PDF", False), ("https://a.com/x", True), ("https://netflix.com", True)):
            self.assertEqual(browse.readable(url), ok, url)

    def test_main_text_keeps_the_topic(self) -> None:
        article = "The new solar pump lifts water from deep wells and costs less than a diesel pump over its life."
        text = "\n".join(["Home", "Menu", "₹12,500 only", article, article] + [f"Filler sentence number {i} that says nothing of any use at all here." for i in range(400)])
        kept = browse.main_text(text, "solar pump", 2000)
        self.assertIn(article, kept)
        self.assertEqual(kept.count(article), 1)
        self.assertNotIn("Menu", kept)
        self.assertLessEqual(len(kept), 2000)

    def researcher(self, answers: Any) -> browse.Researcher:
        groq = mock.Mock()
        groq.chat.side_effect = lambda models, messages, **_: ChatReply("m", answers(messages[0]["content"]), [], {}, {})
        return browse.Researcher(groq, Control(), lambda _: None, "edge", ["m"])

    def test_the_whole_run(self) -> None:
        def answer(prompt: str) -> str:
            if "different Google searches" in prompt:
                return '["tea health", "tea types"]'
            if "Take notes" in prompt:
                return "SKIP" if "useless" in prompt else "- a fact"
            if "still missing" in prompt.replace("\n", " "):
                return "[]"
            return "SUMMARY\nTea is good [1]."

        worker = self.researcher(answer)
        opened: list[str] = []

        def open_(url: str) -> screen.WebPage:
            opened.append(url)
            worker.window, worker.address = 77, url
            return screen.WebPage(url, ("useless " if "site1" in url else "tea ") * 200, None)

        notebook = mock.Mock(path=Path("x.txt"))
        listed = [screen.Link(f"Result number {i}", f"https://site{i}.example/a", None) for i in range(12)]
        with mock.patch.object(worker, "_open", side_effect=open_), mock.patch.object(worker, "_look_down"), \
             mock.patch.object(browse.screen, "links", return_value=listed), mock.patch.object(browse.screen, "web_page", return_value=None), \
             mock.patch.object(browse.winapi, "window_text", return_value="Tea - Wikipedia and 3 more pages - Personal - Microsoft\u200b Edge"), \
             mock.patch.object(browse.winapi, "focus_window"):
            outcome = worker.run("tea", "standard", notebook)
        self.assertEqual(len(outcome.pages), 5)
        self.assertEqual(outcome.pages[0].title, "Tea - Wikipedia")
        self.assertEqual(len([u for u in opened if "google" in u]), 2)
        self.assertEqual(notebook.write.call_count, 6)  # five pages and the summary
        self.assertTrue(notebook.write.call_args[1]["at_top"])

    def test_robot_check_is_not_answered_but_left(self) -> None:
        worker = self.researcher(lambda _: "[]")
        pages = [screen.WebPage("https://www.google.com/sorry", "Our systems have detected unusual traffic", None), screen.WebPage("https://www.bing.com/search", "ok", None)]
        worker.control.sleep = lambda _: None  # type: ignore[method-assign]
        with mock.patch.object(worker, "_open", side_effect=pages) as opened, mock.patch.object(worker, "_look_down"), \
             mock.patch.object(browse.screen, "web_page", return_value=None), \
             mock.patch.object(browse.screen, "links", side_effect=[[], [], [screen.Link("A good result", "https://a.example", None)]]):
            self.assertEqual(worker._search("tea"), [("A good result", "https://a.example")])
        self.assertIn("bing.com", opened.call_args[0][0])

    def test_notes_go_only_into_our_own_file(self) -> None:
        window = WindowInfo(5, "Research - tea - Notepad", "Notepad", "notepad.exe", 1)
        control = Control()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(browse.subprocess, "Popen"), \
             mock.patch.object(browse.winapi, "app_windows", return_value=[window]), mock.patch.object(browse.winapi, "class_name", return_value="RichEditD2DPT"), \
             mock.patch.object(browse.background, "_focused_child", return_value=6), mock.patch.object(control, "sleep"), \
             mock.patch.object(browse.Notebook, "_read", return_value="My own diary"), \
             mock.patch.object(browse.time, "monotonic", side_effect=[0, 1, 2, 99]), self.assertRaises(RuntimeError):
            browse.Notebook(Path(folder) / "Research - tea.txt", "RESEARCH: tea\n", control)


class AppTests(unittest.TestCase):
    def test_a_browser_that_is_not_installed_says_what_is(self) -> None:
        with mock.patch.object(apps, "browser_exe", side_effect=lambda k: None if k == "brave" else "x"), \
             mock.patch.object(apps, "_existing_window", return_value=None), self.assertRaisesRegex(FileNotFoundError, "Installed browsers: chrome"):
            apps.open_app(mock.Mock(), "brave")

    def test_groq_error_when_everything_is_used_up(self) -> None:
        client = Groq("k")
        client.usage.cooldown_until["m"] = 1e12
        with self.assertRaises(GroqError):
            client.chat(["m"], [{"role": "user", "content": "x"}])


if __name__ == "__main__":
    unittest.main()
