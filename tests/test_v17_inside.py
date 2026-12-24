"""Working inside a chat with an AI and other programs. The chat here is pretended: no window is touched, no AI is asked."""

import re
import unittest
from typing import Any
from unittest import mock

from skyagent import agent as agents
from skyagent import inputs, inside, instant, screen, sense, winapi
from skyagent.config import Settings
from skyagent.editing import answer_below
from skyagent.inputs import Control
from skyagent.inside import Wish, wish
from skyagent.winapi import Rect

from .test_offline import FakeHost


class Chat:
    """A chat program: a box, a list of old chats, and an answer that comes in pieces."""

    def __init__(self, name: str = "Claude", box: str = "Write your prompt to Claude") -> None:
        self.window = winapi.WindowInfo(1, f"{name} - Google Chrome", "Chrome_WidgetWin_1", "chrome.exe", 1)
        self.name, self.box_name = name, box
        self.box, self.focused, self.sidebar = "", True, True
        self.said: list[tuple[str, str]] = []
        self.coming: list[str] = []  # the pieces of the answer that are not there yet
        self.opened, self.clicked = "", list[str]()
        self.deaf = False  # Enter does nothing
        self.names = True  # the page says who speaks

    def elements(self) -> list[screen.Element]:
        side = [("button", "Close sidebar", 10, 90), ("link", "New chat", 10, 120), ("link", "Projects", 10, 150), ("link", "Why rain falls", 10, 230), ("link", "Trip to the lake", 10, 260), ("link", "Rain in Peru", 10, 290)]
        rest = [("button", "Retry", 420, 560), ("button", "Send message", 1100, 640), ("button", "Add files, connectors, and more", 400, 640), ("button", "Model selector, small", 900, 640)]
        if self.coming:
            rest[1] = ("button", "Stop response", 1100, 640)
        shown = (side if self.sidebar else [("button", "Open sidebar", 10, 90)]) + rest
        return [screen.Element(1, "edit", self.box_name, Rect(400, 600, 1150, 635), value=self.box, focused=self.focused, editable=True),
                *(screen.Element(i, kind, name, Rect(x, y, x + 60, y + 24)) for i, (kind, name, x, y) in enumerate(shown, 2))]  # fmt: skip

    def text(self) -> str:
        return "\n".join([*(f"{who} said:\n{words}" if self.names else words for who, words in self.said), f"{self.name} can make mistakes. Please double-check responses."])

    def observe(self, *_: Any, **__: Any) -> screen.Observation:
        if self.coming and self.said:
            self.said[-1] = (self.said[-1][0], self.said[-1][1] + self.coming.pop(0))
        texts = [(Rect(10, 200, 80, 220), "Recents")] if self.sidebar else []
        return screen.Observation(self.window, Rect(0, 0, 1200, 700), Rect(0, 0, 1200, 700), self.elements(), self.text(), self.box if self.focused else None, texts)

    def press(self, keys: str, *_: Any, **__: Any) -> None:
        if keys == "enter" and self.box and not self.deaf:
            self.said += [("You", self.box), (self.name, "")]
            self.coming, self.box = ["Rain is water", " that falls", " from clouds."], ""

    def type(self, words: str, *_: Any, **__: Any) -> int:
        self.box += words
        return len(words)

    def click(self, x: int, y: int, *_: Any, **__: Any) -> None:
        for e in self.elements():
            if e.center == (x, y):
                self.clicked.append(e.name)
                self.sidebar = True if e.name == "Open sidebar" else False if e.name == "Close sidebar" else self.sidebar


class InsideTests(unittest.TestCase):
    def chat(self, chat: Chat | None = None, approve: bool = True, answers: tuple[str, ...] = ()) -> Chat:
        self.c = c = chat or Chat()
        self.asked: list[str] = []
        replies = list(answers)
        self.host = host = FakeHost(approve)
        host.ask = lambda q: (self.asked.append(q), replies.pop(0) if replies else None)[1]  # type: ignore[method-assign,assignment]
        host.target_window = lambda: 1  # type: ignore[method-assign]
        for target, name, new in (
            (inputs, "press", lambda *a, **k: self.c.press(*a, **k)), (inputs, "type_text", lambda *a, **k: self.c.type(*a, **k)), (inputs, "enter_long_text", lambda *a, **k: self.c.type(*a, **k)), (inputs, "click", lambda *a, **k: self.c.click(*a, **k)),
            (inputs, "release_modifiers", lambda: None), (screen, "observe", lambda *a, **k: self.c.observe()), (screen, "passage", lambda *_: None), (screen, "whole_text", lambda *_: self.c.box), (screen, "selected_text_length", lambda: 0), (screen, "out_of_view", lambda *_: []),
            (winapi, "foreground_window", lambda: 1), (winapi, "root_window", lambda h: h), (winapi, "app_windows", lambda *a, **k: [self.c.window]), (winapi, "focus_window", lambda *a, **k: True), (winapi, "window_text", lambda h: self.c.window.title),
            (Control, "sleep", lambda s, n: None), (inside, "_OPENS", 0.05), (inside, "_STILL", 0.0),
        ):  # fmt: skip
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.a = a = agents.Agent(Settings(), host)
        a._focus_target = lambda: None  # type: ignore[method-assign]
        a._ensure_target = lambda: None  # type: ignore[method-assign]
        a._log = lambda *_, **__: None  # type: ignore[method-assign]
        a.mind.save = lambda: None  # type: ignore[method-assign]
        return c

    def say(self, words: str) -> agents.RunResult:
        return self.a.run(words, Control())

    # -------------------------------------------------------------- the words

    def test_what_is_wanted(self) -> None:
        for words, wanted in {
            "ask ChatGPT what is rain": Wish("ask", "ChatGPT", "what is rain"),
            "please ask Claude to write a poem": Wish("ask", "Claude", "write a poem"),
            "open chat gpt and ask it how rain is made": Wish("ask", "ChatGPT", "how rain is made"),
            "open Claude and type explain gravity": Wish("type", "Claude", "explain gravity"),
            "open Claude and type explain gravity and send it": Wish("ask", "Claude", "explain gravity"),
            "open Claude and write a poem on rain": Wish("ask", "Claude", "write a poem on rain"),
            "ask Gemini for a list of rivers and paste it in Notepad": Wish("ask", "Gemini", "give me a list of rivers", "paste it in Notepad"),
            "write this in points in the ChatGPT box": Wish("type", "ChatGPT", "this in points"),
            "reply to this message with thank you": Wish("reply", "", "thank you"),
            "open my last chat": Wish("nth", "", "last"),
            "in Slack open the settings": Wish("go", "Slack", "open the settings"),
        }.items():
            self.assertEqual(wanted, wish(words), words)
        for words in ("ask me a question", "ask Ravi to come", "tell me a joke", "reply politely to this message", "reply to Ravi that I am late", "open Claude", "what is Claude", "who made ChatGPT"):
            self.assertIsNone(wish(words), words)

    def test_the_name_must_be_a_program_that_is_open(self) -> None:
        self.chat()
        for words in ("type the numbers in a row", "open the file in detail", "write my name in capital letters", "show the results in Hindi", "type meet me in London"):
            self.assertIsNone(self.a.inside_wish(words), words)

    def test_which_program_is_shown(self) -> None:
        c = self.chat()
        c.window = winapi.WindowInfo(1, "Claude Monet - Wikipedia - Google Chrome", "", "chrome.exe", 1)
        c.name, c.box_name = "Maple", "Comment"
        self.assertFalse(inside.is_program("Claude", c.observe()))
        c.box_name = "Message Claude"
        self.assertTrue(inside.is_program("Claude", c.observe()))
        for title, name in (("Rain - Claude", "Claude"), ("Google Gemini", "Gemini"), ("Microsoft Copilot: Your companion", "Copilot"), ("(2) ChatGPT", "ChatGPT")):
            self.assertTrue(inside._titled(name, title), title)

    # -------------------------------------------------------------- asking

    def test_a_question_is_sent_after_a_yes(self) -> None:
        c = self.chat()
        result = self.say("ask Claude what is rain")
        self.assertTrue(result.success, result)
        self.assertEqual("what is rain", c.said[0][1])
        self.assertIn("what is rain", self.host.confirms[0][0])

    def test_no_means_not_sent(self) -> None:
        c = self.chat(approve=False)
        result = self.say("ask Claude what is rain")
        self.assertFalse(result.success)
        self.assertEqual(([], "what is rain"), (c.said, c.box))
        self.assertIn("Not sent", result.summary)

    def test_type_never_sends(self) -> None:
        c = self.chat()
        self.assertTrue(self.say("type what is rain in Claude").success)
        self.assertEqual(([], "what is rain", []), (c.said, c.box, self.host.confirms))

    def test_a_draft_is_left_alone(self) -> None:
        c = self.chat()
        c.box = "my own half sentence"
        result = self.say("ask Claude what is rain")
        self.assertFalse(result.success)
        self.assertEqual(([], "my own half sentence"), (c.said, c.box))

    def test_sent_is_said_only_if_it_is_in_the_chat(self) -> None:
        c = self.chat()
        c.deaf = True
        with mock.patch.object(self.a, "_until", lambda test, *a, **k: (o := c.observe(), test(o))):
            result = self.say("ask Claude what is rain")
        self.assertFalse(result.success and "asked" in result.summary.lower(), result)

    def test_the_answer_is_waited_for_and_read(self) -> None:
        self.chat()
        result = self.say("ask Claude what is rain and read me the answer")
        self.assertEqual("Rain is water that falls from clouds.", result.summary)
        self.assertEqual("Rain is water that falls from clouds.", self.say("read the last answer").summary)
        self.assertEqual("Rain is water that falls from clouds.", self.say("what did Claude say").summary)

    def test_a_page_that_does_not_say_who_speaks(self) -> None:
        c = self.chat()
        c.names = False
        self.assertEqual("Rain is water that falls from clouds.", self.say("ask Claude what is rain and read me the answer").summary)

    def test_an_answer_that_repeats_the_question_and_buttons_without_a_space(self) -> None:
        page = "New chat\nwhat is rain\nYou asked “what is rain”.\nIt is water.\n\nCopyRetry\nMessage Maple\n+↑"
        self.assertEqual("You asked “what is rain”.\nIt is water.", answer_below(page, "what is rain", {"Copy", "Retry", "Message Maple", "New chat"}))
        self.assertEqual("", answer_below(page, "why", {"Copy"}))

    def test_a_list_of_chats_without_a_heading(self) -> None:
        c = self.chat()
        with mock.patch.object(inside, "_HISTORY", re.compile("(?!)")):
            self.say("open the chat about the lake")
            self.say("open my last chat")
        self.assertEqual(["Trip to the lake", "Why rain falls"], c.clicked)

    def test_other_names_for_the_same_thing(self) -> None:
        self.assertGreater(sense.fit("preferences", sense.Thing("Settings", "control")), sense.SURE)
        self.assertGreater(sense.fit("Settings", sense.Thing("Settings", "control")), sense.fit("preferences", sense.Thing("Settings", "control")))
        self.assertLess(sense.fit("delete", sense.Thing("Remove", "control")), sense.SURE)

    # ------------------------------------------------------------ the buttons

    def test_buttons_by_what_they_mean(self) -> None:
        for words, button in {"start a new chat": "New chat", "new conversation": "New chat", "regenerate the answer": "Retry", "try again": "Retry", "attach a file": "Add files, connectors, and more",
                              "change the model": "Model selector, small", "close the sidebar": "Close sidebar", "open the chat about the lake": "Trip to the lake", "open my last chat": "Why rain falls", "open the second chat": "Trip to the lake"}.items():  # fmt: skip
            c = self.chat()
            result = self.say(words)
            self.assertEqual([button], c.clicked, (words, result))

    def test_what_is_so_already_is_not_clicked(self) -> None:
        c = self.chat()
        self.assertIn("already open", self.say("open the sidebar").summary)
        self.assertEqual([], c.clicked)

    def test_a_closed_list_of_chats_is_opened(self) -> None:
        c = self.chat()
        c.sidebar = False
        self.say("open the chat about the lake")
        self.assertEqual(["Open sidebar", "Trip to the lake"], c.clicked)

    def test_two_chats_that_fit_are_asked_about(self) -> None:
        c = self.chat(answers=("the one in Peru",))
        self.say("open the chat about rain")
        self.assertIn("Which chat", self.asked[0])
        self.assertEqual(["Rain in Peru"], c.clicked)


class Songs(unittest.TestCase):
    """Songs and singers have names that no dictionary knows."""

    def test_an_unusual_name_beside_another_task(self) -> None:
        common = frozenset("play music and open the some a song songs by then videos pictures folder".split())
        world = sense.World(sense.on_this_pc(["Notepad"], ["chrome"], [], []), common=common)
        for what in ("lofi music", "Quorra videos", "Dekko pictures", "the song Belavari"):
            for rest in ("", " and open Notepad"):
                with self.subTest(what + rest):
                    self.assertEqual(f"play {what}{rest}".replace(" and ", " then "), sense.read([f"play {what}{rest}"], world).text)

    def test_a_song_with_a_name_and_one_that_is_pointed_at(self) -> None:
        for said, meant in (("play the song shape of you", "song shape of you"), ("play the movie Belavari", "movie Belavari")):
            [command] = instant.parse(said) or []
            self.assertEqual(("play", meant), (command.action, command.args["what"]))
        for said in ("play the song on the left", "play the video I saw yesterday", "play the song again", "play the video full screen"):
            self.assertNotIn("play", [c.action for c in instant.parse(said) or []], said)

if __name__ == "__main__":
    unittest.main()
