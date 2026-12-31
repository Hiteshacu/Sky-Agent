"""Text that is there: remove, take back, copy from … to …, paste somewhere else. On a pretended desktop: no window is touched."""

import unittest
from dataclasses import replace
from typing import Any
from unittest import mock

from skyagent import agent as agents
from skyagent import editing, inputs, screen, spans, winapi
from skyagent.config import Settings
from skyagent.editing import Now, last_answer, understood
from skyagent.inputs import Control
from skyagent.winapi import Rect

from .test_offline import FakeHost

TEXT = """Good morning everyone. I will come tomorrow at 9.30 a.m. to the office. Dr. Reed will join us.
Rain is water that falls from clouds. It is important for plants, animals and people.
The history of rain gauges is long. The first one was made in Korea.
See you soon!"""
CHAT = """New chat
Search chats
You said:
What is rain?
ChatGPT said:
Rain is water that falls from clouds.

It is important for plants and animals. Farmers wait for it.

Too much rain can cause floods.
Copy
Ask anything
ChatGPT can make mistakes. Check important info."""


class Document:
    def __init__(self, hwnd: int, process: str, title: str, text: str = "", page: bool = False, plain: bool = False) -> None:
        self.window = winapi.WindowInfo(hwnd, title, "Window", process, hwnd)
        self.text, self.page, self.plain = text, page, plain  # plain: the program shows its words, but does not let them be selected
        self.at = self.anchor = 0 if page else len(text)
        self.past: list[str] = []
        self.composer = ""  # the box of a page

    def chosen(self) -> tuple[int, int]:
        return min(self.at, self.anchor), max(self.at, self.anchor)

    def put(self, words: str, back: int = 0) -> None:
        if self.page:
            self.composer += words
            return
        a, b = self.chosen()
        a -= back if a == b else 0
        self.past.append(self.text)
        self.text = self.text[:a] + words + self.text[b:]
        self.at = self.anchor = a + len(words)


class Desktop:
    """Windows with text, a clipboard and the keys that change them."""

    def __init__(self, *documents: Document) -> None:
        self.documents = list(documents)
        self.front = documents[0]
        self.clip, self.count = "", 1
        self.mouse = 0

    def open(self, process: str, title: str) -> Document:
        self.front = Document(100 + len(self.documents), process, title)
        self.documents.append(self.front)
        return self.front

    def copy(self, words: str) -> bool:
        self.clip, self.count = words, self.count + 1
        return True

    def press(self, keys: str, control: Any, times: int = 1) -> None:
        d = self.front
        for _ in range(times):
            a, b = d.chosen()
            if keys == "ctrl+c" and b > a:
                self.copy(d.text[a:b])
            elif keys == "ctrl+v":
                d.put(self.clip)
            elif keys == "backspace":
                d.put("", 1)
            elif keys == "ctrl+z" and d.past:
                d.text = d.past.pop()
                d.at = d.anchor = len(d.text)
            elif keys in ("ctrl+home", "ctrl+end"):
                d.at = d.anchor = 0 if keys == "ctrl+home" else len(d.text)
            elif keys in ("left", "right"):
                d.at = d.anchor = (a if keys == "left" else b) if b > a else max(0, min(len(d.text), d.at + (1 if keys == "right" else -1)))
            elif keys in ("shift+left", "shift+right"):
                d.at = max(0, min(len(d.text), d.at + (1 if keys == "shift+right" else -1)))
            elif keys in ("enter", "shift+enter"):
                d.put("\n")

    def type(self, words: str, *_: Any, **__: Any) -> int:
        self.front.put(words)
        return len(words)

    def box(self, d: Document) -> screen.Element:
        return screen.Element(1, "document" if not d.page else "edit", "Text editor" if not d.page else "Ask anything", Rect(0, 100, 800, 600) if not d.page else Rect(0, 610, 800, 650),
                              value=d.text if not d.page else d.composer, editable=True, focused=not d.page or bool(d.composer))  # fmt: skip

    def observe(self, *_: Any, **__: Any) -> screen.Observation:
        d = self.front
        elements = [self.box(d)]
        if d.page:
            elements += [screen.Element(2, "document", d.window.title, Rect(0, 100, 800, 600)), screen.Element(3, "button", "Copy", Rect(10, 560, 40, 580))]
        return screen.Observation(d.window, Rect(0, 0, 800, 700), Rect(0, 0, 800, 700), elements, d.text if d.page else "", d.text if not d.page else d.composer or None)

    def passage(self, hwnd: int, element: screen.Element | None) -> Any:
        d, desk = self.front, self
        if d.plain or element is None and not d.page:
            return None

        class Passage:
            text = d.text if element is None or not d.page else d.composer

            def selection(self) -> tuple[int, int]:
                return d.chosen()

            def at(self, x: int, y: int) -> int:
                return desk.mouse

            def select(self, a: int, b: int) -> bool:
                d.anchor, d.at = a, b
                return True

        return Passage()


class EditingTests(unittest.TestCase):
    def desk(self, *documents: Document, answers: tuple[str, ...] = (), approve: bool = True) -> Desktop:
        self.d = d = Desktop(*(documents or (Document(1, "notepad.exe", "Untitled - Notepad", TEXT),)))
        self.asked: list[str] = []
        replies = list(answers)
        host = FakeHost(approve)
        host.ask = lambda q: (self.asked.append(q), replies.pop(0) if replies else None)[1]  # type: ignore[method-assign,assignment]
        host.target_window = lambda: d.front.window.hwnd  # type: ignore[method-assign]
        self.host = host
        for target, attribute, new in (
            (inputs, "press", d.press), (inputs, "type_text", d.type), (inputs, "enter_long_text", d.type), (inputs, "click", lambda *a, **k: None), (inputs, "to_clipboard", d.copy),
            (inputs, "clipboard_text", lambda: d.clip or None), (inputs, "clipboard_count", lambda: d.count), (inputs, "release_modifiers", lambda: None), (screen, "observe", d.observe),
            (screen, "passage", d.passage), (screen, "whole_text", lambda h, e: d.front.text if not d.front.page else d.front.composer), (screen, "selected_text_length", lambda: d.front.chosen()[1] - d.front.chosen()[0]), (winapi, "foreground_window", lambda: d.front.window.hwnd),
            (winapi, "root_window", lambda h: h), (winapi, "app_windows", lambda *a, **k: [x.window for x in d.documents]), (winapi, "focus_window", self.go), (Control, "sleep", lambda s, n: None),
        ):  # fmt: skip
            patch = mock.patch.object(target, attribute, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.a = a = agents.Agent(Settings(), host)
        a._focus_target = lambda: None  # type: ignore[method-assign]
        a._ensure_target = lambda: None  # type: ignore[method-assign]
        a._log = lambda *_, **__: None  # type: ignore[method-assign]
        a._do_open_app = self.open  # type: ignore[method-assign]
        a._do_switch_window = self.switch  # type: ignore[method-assign]
        a.mind.save = lambda: None  # type: ignore[method-assign]
        return d

    def test_capital_letters_need_no_ai(self) -> None:
        d = self.desk()
        first = TEXT.split()[0]
        self.assertTrue(self.a.run("make the first word uppercase", Control()).success)
        self.assertEqual(d.front.text, TEXT.replace(first, first.upper(), 1))

    def go(self, hwnd: int, *_: Any, **__: Any) -> bool:
        self.d.front = next(x for x in self.d.documents if x.window.hwnd == hwnd)
        return True

    def open(self, args: dict[str, Any], *_: Any) -> str:
        name = str(args["name"])
        self.a._opened = self.d.open({"Notepad": "notepad.exe", "Word": "winword.exe"}[name], f"New - {name}").window.hwnd
        return f"Opened {name}."

    def switch(self, args: dict[str, Any], *_: Any) -> str:
        found = next((x for x in self.d.documents if str(args["title"]).lower() in x.window.title.lower()), None)
        if found is None:
            raise LookupError(f"no window is called {args['title']}")
        self.d.front, self.a._opened = found, found.window.hwnd
        return "switched"

    def say(self, *sentences: str) -> agents.RunResult:
        for s in sentences:
            result = self.a.run(s, Control())
        return result

    def test_a_box_that_tells_its_words_in_one_line(self) -> None:
        """The older Notepad: the lines must not get lost when a part is moved."""
        d = self.desk(Document(1, "notepad.exe", "Notes", "One.\nTwo.\nThree.", plain=True))
        d.box = lambda doc: replace(Desktop.box(d, doc), value=" ".join(doc.text.split()))  # type: ignore[method-assign]
        self.say("move the last line to the top")
        self.assertEqual("Three.\nOne.\nTwo.", d.front.text)

    def test_a_lost_line_is_noticed(self) -> None:
        self.assertFalse(editing._same_lines("One. Two.", "One.\nTwo."))
        self.assertTrue(editing._same_lines("One. \n\nTwo.\n", "One.\nTwo."))

    # ------------------------------------------------------------ taking away

    def test_what_was_written_is_taken_back(self) -> None:
        for words in ("remove it", "just go back or remove", "scratch that", "take that back", "remove what you wrote", "remove the sentence you just wrote", "no, delete that"):
            d = self.desk(Document(1, "notepad.exe", "Notes - Notepad", "My own words.\n"))
            self.say("type I will come tomorrow")
            self.assertEqual("My own words.\nI will come tomorrow", d.front.text)
            result = self.say(words)
            self.assertTrue(result.success, (words, result))
            self.assertEqual("My own words.", d.front.text.strip(), words)
            self.say("put it back")
            self.assertEqual("My own words.\nI will come tomorrow", d.front.text, words)

    def test_go_back_after_writing_is_no_page_back(self) -> None:
        d = self.desk(Document(1, "notepad.exe", "Notes - Notepad", ""))
        self.assertFalse(self.a.about_text("go back"))
        self.say("type hello there")
        self.assertTrue(self.a.about_text("go back"), "it must not be done as “page back” while the user still speaks")
        self.say("go back")
        self.assertEqual("", d.front.text)

    def test_one_after_the_other(self) -> None:
        d = self.desk(Document(1, "notepad.exe", "Notes - Notepad", ""))
        self.say("type one apple", "type two pears", "remove it")
        self.assertEqual("one apple", d.front.text.strip())
        self.say("remove it")
        self.assertEqual("", d.front.text.strip())

    def test_parts_are_removed(self) -> None:
        for words, gone in (
            ("remove the last sentence", "\nSee you soon!"), ("delete the last line", "\nSee you soon!"), ("delete the second paragraph", TEXT.split("\n")[1] + "\n"), ("remove the word tomorrow", "tomorrow "),
            ("delete the sentence that starts with I will", "I will come tomorrow at 9.30 a.m. to the office. "), ("delete from rain is water to the end", TEXT[TEXT.index("\nRain") :]),
            ("delete everything after will join us", TEXT[TEXT.index(".\nRain") :]), ("remove the paragraph about history", TEXT.split("\n")[2] + "\n"), ("delete the last two words", " you soon!"),
        ):  # fmt: skip
            d = self.desk()
            result = self.say(words)
            self.assertTrue(result.success, (words, result))
            self.assertEqual(TEXT.replace(gone, "", 1).split(), d.front.text.split(), words)
            self.assertNotIn("\n\n", d.front.text, words)

    def test_much_is_removed_only_after_a_question(self) -> None:
        d = self.desk(Document(1, "notepad.exe", "Notes", TEXT * 3), approve=False)
        self.assertFalse(self.say("delete from good morning everyone. I will come to the end").success and not self.host.confirms)
        self.assertEqual(TEXT * 3, d.front.text)

    def test_which_one_is_asked(self) -> None:
        d = self.desk(Document(1, "notepad.exe", "Notes", "The red car. The blue car. The green car."), answers=("the second",))
        self.say("remove the word car")
        self.assertIn("3 times", self.asked[0])
        self.assertEqual("The red car. The blue. The green car.", d.front.text)

    def test_a_program_that_does_not_let_its_text_be_selected(self) -> None:
        d = self.desk(Document(1, "editor.exe", "Notes", TEXT, plain=True))
        self.say("remove the word tomorrow")
        self.assertEqual(TEXT.replace("tomorrow ", ""), d.front.text)

    def test_nothing_is_changed_if_it_is_not_there(self) -> None:
        d = self.desk()
        result = self.say("remove the word elephant")
        self.assertFalse(result.success)
        self.assertIn("elephant", result.summary)
        self.assertEqual(TEXT, d.front.text)

    # --------------------------------------------------------------- changing

    def test_words_are_changed(self) -> None:
        for words, old, new in (("replace tomorrow with on Monday", "tomorrow", "on Monday"), ("change the last sentence to Goodbye", "See you soon!", "Goodbye!"), ("replace the word clouds by the sky", "clouds", "the sky")):
            d = self.desk()
            self.assertTrue(self.say(words).success, words)
            self.assertEqual(TEXT.replace(old, new), d.front.text)
            self.say("undo that")
            self.assertEqual(TEXT, d.front.text)

    def test_words_that_were_just_written_are_changed(self) -> None:
        d = self.desk(Document(1, "notepad.exe", "Notes", ""))
        self.say("type good morning to all", "change good morning to good evening")
        self.assertEqual("good evening to all", d.front.text)

    def test_everywhere(self) -> None:
        d = self.desk(Document(1, "notepad.exe", "Notes", "a cat, a cat and a dog"))
        self.say("replace all cat with bird")
        self.assertEqual("a bird, a bird and a dog", d.front.text)

    def test_adding_and_moving(self) -> None:
        d = self.desk(Document(1, "notepad.exe", "Notes", "One.\nTwo."))
        self.say("write thank you at the end")
        self.assertEqual("One.\nTwo.\nthank you", d.front.text)
        self.say("write Dear team at the top")
        self.assertEqual("Dear team\nOne.\nTwo.\nthank you", d.front.text)
        self.say("move the last line to the top")
        self.assertEqual("thank you\nDear team\nOne.\nTwo.", d.front.text)
        self.say("cut the first line and paste it at the end")
        self.assertEqual("Dear team\nOne.\nTwo.\nthank you", d.front.text)

    def test_the_ai_says_it_in_other_words(self) -> None:
        d = self.desk()
        with mock.patch.object(self.a, "_thinks", return_value=True), mock.patch.object(self.a, "_task_brain", return_value=None), mock.patch.object(editing.offline, "_ask", return_value="I look forward to seeing you."):
            self.say("rewrite the last sentence more politely")
        self.assertTrue(d.front.text.endswith("I look forward to seeing you."), d.front.text)
        with mock.patch.object(self.a, "_thinks", return_value=True), mock.patch.object(self.a, "_task_brain", return_value=None), mock.patch.object(editing.offline, "_ask", return_value="I come at ten."):
            self.assertFalse(self.say("rewrite the second sentence more politely").success, "a number was lost")

    # ----------------------------------------------------- copying and pasting

    def test_from_a_sentence_to_the_end_into_notepad(self) -> None:
        d = self.desk(Document(1, "chrome.exe", "Rain - ChatGPT - Google Chrome", TEXT, page=True))
        result = self.say("copy starting from rain is water to the end and paste it in Notepad")
        self.assertTrue(result.success, result)
        self.assertEqual("notepad.exe", d.front.window.process)
        self.assertEqual(TEXT[TEXT.index("Rain is") :], d.front.text)

    def test_to_the_end_is_not_the_buttons_below(self) -> None:
        d = self.desk(Document(1, "chrome.exe", "Rain - ChatGPT - Google Chrome", CHAT, page=True))
        self.say("copy from it is important to the end")
        self.assertTrue(d.clip.startswith("It is important") and d.clip.endswith("cause floods."), d.clip)

    def test_from_this_sentence(self) -> None:
        d = self.desk(Document(1, "chrome.exe", "Rain - Google Chrome", TEXT, page=True))
        d.mouse = TEXT.index("history")
        self.say("copy from this sentence to the end")
        self.assertEqual(TEXT[TEXT.index("The history") :], d.clip)

    def test_parts_of_a_page(self) -> None:
        for words, want in (("copy the second paragraph", TEXT.split("\n")[1]), ("copy the paragraph about history", TEXT.split("\n")[2]), ("copy from it is important to made in korea", TEXT[TEXT.index("It is") : TEXT.index(".\nSee")])):
            d = self.desk(Document(1, "chrome.exe", "Rain - Google Chrome", TEXT, page=True))
            self.assertTrue(self.say(words).success, words)
            self.assertEqual(want, d.clip, words)

    def test_the_last_answer_and_then_the_next_sentence(self) -> None:
        d = self.desk(Document(1, "chrome.exe", "Rain - ChatGPT - Google Chrome", CHAT, page=True))
        self.say("copy the last answer")
        self.assertTrue(d.clip.startswith("Rain is water") and d.clip.endswith("cause floods."), d.clip)
        self.assertFalse(self.say("copy the word elephant").success)
        self.say("put it in Word")
        self.assertEqual(("winword.exe", d.clip), (d.front.window.process, d.front.text))
        self.say("remove that")
        self.assertEqual("", d.front.text.strip())

    def test_copy_that(self) -> None:
        d = self.desk()
        d.front.anchor, d.front.at = 0, 12
        self.say("copy that")
        self.assertEqual("Good morning", d.clip)
        d = self.desk(Document(1, "notepad.exe", "Notes", ""))
        self.say("type see you at noon", "copy that")
        self.assertEqual("see you at noon", d.clip)
        d = self.desk(Document(1, "chrome.exe", "Shop - Google Chrome", "Only a shop.", page=True))
        result = self.say("copy that")
        self.assertFalse(result.success)
        self.assertIn("nothing is selected", result.summary.lower())

    def test_writing_in_a_program(self) -> None:
        d = self.desk(Document(1, "chrome.exe", "Mail - Google Chrome", "Hello", page=True))
        self.say("write I will come tomorrow in Notepad")
        self.assertEqual(("notepad.exe", "I will come tomorrow"), (d.front.window.process, d.front.text))
        self.assertEqual("", d.documents[0].composer)
        self.say("write see you soon in Notepad")
        self.assertEqual("I will come tomorrow\nsee you soon", d.front.text)
        self.say("remove the last sentence")
        self.assertEqual("I will come tomorrow", d.front.text.strip())

    def test_a_document_of_the_user_is_left_alone(self) -> None:
        d = self.desk(Document(1, "chrome.exe", "Page - Google Chrome", TEXT, page=True), Document(2, "notepad.exe", "My diary - Notepad", "Dear diary"))
        self.say("copy the last sentence and paste it in Notepad")
        self.assertEqual("Dear diary", d.documents[1].text)
        self.assertEqual("See you soon!", d.front.text)

    # ---------------------------------------------------------- understanding

    def test_other_things_stay_what_they_are(self) -> None:
        now = Now("Good morning everyone.", True, False)
        for words in ("copy the pdf files from Downloads to Documents", "delete the last message", "remove the first item from the cart", "delete the last email", "move the window to the left", "type see you at the end", "open the first link",
                      "change the date to Friday", "write a poem about rain in Word", "make it bold", "select the first option", "remove the file", "delete my account", "change the theme to dark", "add milk to the shopping list", "put the kettle on",
                      "close the last tab", "replace the battery", "delete everything", "copy the link", "undo", "paste"):  # fmt: skip
            self.assertIsNone(understood(words, now), words)

    def test_never_mind_removes_nothing(self) -> None:
        for words in ("forget it", "cancel that", "never mind"):
            self.assertIsNone(understood(words, Now("Hello.", True)), words)
        for words in ("drop it", "take it off", "go back", "remove it", "get rid of milk", "change the title to Home", "copy the link", "write to Maple"):
            self.assertIsNone(understood(words, Now()), words)

    def test_undo_stays_undo_until_something_was_removed(self) -> None:
        self.assertIsNone(understood("undo that", Now()))
        self.assertEqual("back", (understood("undo that", Now(taken=True)) or [])[0].do)

    def test_last_answer(self) -> None:
        self.assertEqual("", last_answer("Just a page\nwith lines", set()))
        self.assertEqual("Yes.\nIt is.", last_answer("You said:\nIs it?\nClaude responded:\nYes.\nIt is.\nRetry\nReply to Claude", {"Retry"}))

    def test_words_as_they_are_heard(self) -> None:
        a, b = spans.find(spans.part("from rain is what are to the end of the sentence") or spans.Part(""), TEXT)
        self.assertEqual("Rain is water that falls from clouds.", TEXT[a:b])
        self.assertEqual([], spans.places("an elephant in the room", TEXT))
        with self.assertRaises(spans.Several):
            spans.find(replace(spans.Part("words"), words="is"), TEXT)


if __name__ == "__main__":
    unittest.main()
