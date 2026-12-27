"""Quizzes that are read as a whole page: which questions and choices are there, what the sentence asks for, how the AI is asked. Nothing is clicked."""
from __future__ import annotations

import json
import time
import unittest
from dataclasses import replace
from typing import Any
from unittest import mock

from PIL import Image, ImageDraw

from skyagent import choices, instant, question_intent, quiz, screen, tasker, touch, winapi
from skyagent.agent import Agent
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.winapi import Rect

SEEN = Rect(0, 90, 1500, 890)
TEXT, BUTTON, RADIO = 50020, 50000, 50013


def page(*things: tuple[int, str, int, int, int, int], selected: str = "") -> screen.Observation:
    """(kind, name, left, top, width, height) in the order in which they are written."""
    nodes = []
    for kind, name, x, y, w, h in things:
        p: dict[int, Any] = dict.fromkeys(screen._PROPERTIES)
        p.update({screen._TYPE: kind, screen._NAME: name, screen._HAS_INVOKE: kind == BUTTON, screen._HAS_SELECTION_ITEM: kind == RADIO, screen._SELECTED: name == selected})
        nodes.append((Rect(x, y, x + w, y + h), p))
    return screen.as_whole(winapi.WindowInfo(1, "Tree Questions", "Chrome_WidgetWin_1", "msedge.exe", 1), Rect(0, 0, 1500, 900), nodes, SEEN, "https://leaf.example/quiz?q=3")


def card(y: int = 1200, names: tuple[str, ...] = ("A Pine", "B Oak", "C Birch", "D Maple"), kind: int = BUTTON) -> list[tuple[int, str, int, int, int, int]]:
    return [(kind, n, 300 + 420 * (i % 2), y + 90 * (i // 2), 400, 70) for i, n in enumerate(names)]


BAR = [(TEXT, "Leaf School", 30, 100, 100, 30), (BUTTON, "Log in", 1300, 100, 90, 30)]


class Reading(unittest.TestCase):
    def one(self, o: screen.Observation) -> quiz.Found:
        found = quiz.questions(o)
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_choices_below_the_screen(self) -> None:
        f = self.one(page(*BAR, (TEXT, "Question 3 of 25", 300, 200, 200, 24), (TEXT, "Which tree keeps its needles?", 300, 240, 500, 30), *card(), (BUTTON, "← Previous", 300, 1400, 120, 40), (BUTTON, "Use Hint (3)", 500, 1400, 120, 40), (BUTTON, "Next →", 900, 1400, 120, 40)))
        q = f.question
        self.assertEqual((q.number, q.total, q.text, [e.name for e in q.options]), (3, 25, "Which tree keeps its needles?", ["Pine", "Oak", "Birch", "Maple"]))
        self.assertEqual(q.onward and q.onward.name, "Next →")
        self.assertIsNotNone(f.picture)  # 900 pixels with nothing in them: a picture

    def test_a_bar_that_stays_is_no_question(self) -> None:
        """Scrolled down: the question is above the window, and the bar lies where the picture is."""
        things = [*BAR, (TEXT, "Question 3 of 25", 300, -400, 200, 24), (TEXT, "How many leaves are drawn?", 300, -360, 500, 30), *card(400), (BUTTON, "Next →", 900, 600, 120, 40)]
        self.assertEqual(self.one(page(*things)).question.text, "How many leaves are drawn?")
        self.assertNotIn("Leaf School", self.one(page(*things)).around)

    def test_letter_and_words_apart(self) -> None:
        things = [(TEXT, "Question 1 of 3", 300, 200, 200, 24), (TEXT, "A grove has 7 rows. How many trees?", 300, 240, 500, 30)]
        for i, n in enumerate(("91", "89")):
            things += [(TEXT, "AB"[i], 320, 320 + 90 * i, 14, 20), (TEXT, n, 370, 320 + 90 * i, 60, 20)]
        self.assertEqual([e.name for e in self.one(page(*things)).question.options], ["91", "89"])
        glued = self.one(page(*things[:2], *card(320, ("APine", "BOak"))))
        self.assertEqual([e.name for e in glued.question.options], ["Pine", "Oak"])

    def test_the_letter_before_the_words(self) -> None:
        self.assertEqual(choices.bare(["A72", "B18", "C36", "D8"]), ["72", "18", "36", "8"])
        self.assertEqual(choices.bare(["A 6", "B. 10", "C) -5"]), ["6", "10", "-5"])
        for names in (["Apple", "Banana", "Cherry"], ["A", "B"], ["Yes", "No"], ["B 1", "A 2"]):
            self.assertEqual(choices.bare(names), names)
        o = page(*BAR, (TEXT, "Question 3 of 25", 300, 200, 200, 30), (TEXT, "How many trees does the formula give for n = 8?", 300, 260, 700, 30), *card(names=("A72", "B18", "C36", "D8"), kind=RADIO))
        self.assertEqual([e.name for e in self.one(o).question.options], ["72", "18", "36", "8"])

    def test_choices_without_letters(self) -> None:
        f = self.one(page((TEXT, "Is bamboo a kind of grass?", 300, 240, 500, 30), *card(320, ("True", "False"))))
        self.assertEqual([e.name for e in f.question.options], ["True", "False"])
        self.assertFalse(f.question.lettered)

    def test_a_row_of_buttons_is_no_question(self) -> None:
        self.assertEqual(quiz.questions(page((TEXT, "Your basket", 300, 240, 500, 30), *card(320, ("Pay now", "Delete all")))), [])
        self.assertEqual(quiz.questions(page((TEXT, "Want more?", 300, 240, 500, 30), *card(320, ("Next", "Submit")))), [])

    def test_several_on_one_page(self) -> None:
        things = []
        for k, (text, names) in enumerate((("1. Which tree keeps its needles?", ("Pine", "Oak")), ("2. A palm is", ("a tree", "a grass", "a fern")), ("3. Is moss a plant?", ("Yes", "No")))):
            things.append((TEXT, text, 300, 200 + 400 * k, 500, 30))
            for i, n in enumerate(names):
                things += [(RADIO, n, 300, 260 + 400 * k + 50 * i, 20, 20), (TEXT, n, 330, 260 + 400 * k + 50 * i, 100, 20)]
        found = quiz.questions(page(*things, (BUTTON, "Submit quiz", 300, 1500, 100, 40)))
        self.assertEqual([[e.name for e in f.question.options] for f in found], [["Pine", "Oak"], ["a tree", "a grass", "a fern"], ["Yes", "No"]])
        self.assertEqual([quiz._Run.name(f.question) for f in found], ["1", "2", "3"])
        self.assertEqual([f.question.finish for f in found], [False, False, True])

    def test_code_between_the_question_and_the_choices(self) -> None:
        f = self.one(page((TEXT, "Question 5 of 9", 300, 200, 200, 24), (TEXT, "What does this print?", 300, 240, 500, 30), (TEXT, "total = 0\nprint(total)", 300, 300, 500, 60), *card(400, ("A 0", "B 1"))))
        self.assertIn("What does this print?", f.question.text)
        self.assertIn("total = 0\nprint(total)", f.around)


class FurtherDown(unittest.TestCase):
    def test_an_ai_online_is_told_what_is_not_in_view(self) -> None:
        o = page((TEXT, "Your page", 300, 200, 200, 30), (BUTTON, "Help", 300, 300, 90, 30), (TEXT, "Letters", 300, 1500, 90, 30), (TEXT, "Weekly", 300, 1540, 90, 30), (RADIO, "Weekly", 400, 1540, 20, 20),
                 (BUTTON, "Save page", 300, 1600, 90, 30), (TEXT, "A long word about the garden, its beds, its paths and all of its old trees.", 300, 1700, 90, 30), (BUTTON, "Up here", 300, -400, 90, 30))
        now = tasker.View(["x"], {3: o.flow[1]})
        told, found = tasker.further(o, SEEN, now)
        self.assertEqual({n: e.name for n, e in found.items()}, {4: "Weekly", 5: "Save page", 6: "Up here"})
        self.assertIn('Letters\n[4] radio "Weekly"\n[5] button "Save page"', told)
        self.assertIn('FURTHER UP ON THIS PAGE, not on the screen yet:\n[6] button "Up here"', told)
        self.assertNotIn("Help", told)

    def test_nothing_more_nothing_told(self) -> None:
        self.assertEqual(tasker.further(page((TEXT, "Your page", 300, 200, 200, 30)), SEEN, tasker.View()), ("", {}))


class Marks(unittest.TestCase):
    def shown(self, *colours: str) -> dict[str, str]:
        o = page((TEXT, "Which tree keeps its needles?", 300, 200, 400, 30), *card(300))
        f = quiz.questions(o)[0]
        area = quiz._span(f.question, False)
        picture = Image.new("RGB", (area.width, area.height), "white")
        for e, c in zip(f.question.options, colours, strict=True):
            r = e.rect
            ImageDraw.Draw(picture).rectangle((r.left - area.left, r.top - area.top, r.right - area.left, r.bottom - area.top), fill=c)
        run = object.__new__(quiz._Run)
        run.answered, run.unsure, run.open, run.marked, run.began = ["1 B"], [], [], {}, 0.0
        with mock.patch.object(quiz.touch, "_picture", return_value=picture):
            run.marks(f)
        self.told = run.told()
        return run.marked

    def test_red_and_green(self) -> None:
        self.assertEqual(self.shown("#d8f3e6", "#fbe0e2", "white", "white"), {"1": "A"})
        self.assertIn("0 as right and 1 as wrong: 1 should be A", self.told)

    def test_green_alone_may_only_mean_chosen(self) -> None:
        self.assertEqual(self.shown("white", "#d8f3e6", "white", "white"), {"1": "green"})
        self.assertNotIn("right", self.told)

    def test_other_colours_say_nothing(self) -> None:
        self.assertEqual(self.shown("#eeeeee", "#e3dcff", "#eeeeee", "#eeeeee"), {})
        self.assertEqual(self.shown("white", "#fbe0e2", "white", "white"), {})


class InTheSecondFilm(unittest.TestCase):
    def test_every_sentence_is_understood(self) -> None:
        one, ten = {"repeat": False, "advance": False}, {"repeat": True, "advance": True, "until": 10, "from": 3}
        for said, args in {
            "Okay listen i'm giving you a task okay you can see the question please stick the correct answer for this": one,
            "Please read the question and answer the correct answer for the verb question": one,
            "Please read the question and tick the correct answer for the above question": one,
            "And like that only answer all the questions": {"repeat": True, "advance": True},
            "Kill from question number three to ten": ten, "Till from question number 3 to 10.": ten, "Answer all the questions from 3 to 10": ten,
        }.items():
            with self.subTest(said):
                commands = instant.parse(said)
                self.assertEqual([(c.action, c.args) for c in commands or []], [("answer_choices", args)])

    def test_with_a_question_on_the_page(self) -> None:
        agent = Agent(Settings(), mock.Mock())
        o = page((TEXT, "Which tree keeps its needles?", 300, 200, 400, 30), *card(300))
        with mock.patch.object(agent, "_whole_page", return_value=(o, SEEN)):
            for said, meant in {"choose the right one": "answer this", "pick the answer for this": "answer this", "do the same for the rest": "answer all", "continue like that": "answer all",
                                "do this for all the questions": "answer all", "what is the correct answer": "read this", "yes": "", "open the calculator": "", "pick a colour": "", "go on": "",
                                "select the right window": "", "what is the capital of Peru": ""}.items():  # fmt: skip
                with self.subTest(said):
                    self.assertTrue(agent.about_a_quiz(said).startswith(meant) if meant else not agent.about_a_quiz(said), agent.about_a_quiz(said))
            agent.read_out = time.monotonic()  # it was read out a moment ago
            self.assertEqual(agent.about_a_quiz("Yes, please."), "answer this question")
            self.assertEqual(agent.about_a_quiz("no"), "")
        with mock.patch.object(agent, "_whole_page", return_value=(page((TEXT, "Notes", 300, 200, 400, 30)), SEEN)):
            self.assertEqual(agent.about_a_quiz("choose the right one"), "")


class UnderABar(unittest.TestCase):
    """What a click would really reach, when a bar stays at the top while the page is scrolled under it."""
    button = screen.Element(7, "button", "D 8", Rect(300, 100, 700, 170))

    def over(self, *chain: tuple[Rect, str]) -> str:
        with mock.patch.object(screen, "at", return_value=list(chain)):
            return touch.lies_over(self.button)

    def test_the_way_is_free(self) -> None:
        self.assertEqual(self.over(), "")  # nobody can tell
        self.assertEqual(self.over((Rect(330, 120, 345, 150), "8"), (Rect(300, 100, 700, 170), "D 8")), "")
        self.assertEqual(self.over((Rect(301, 101, 699, 169), "")), "")

    def test_a_menu_of_the_bar_lies_over_it(self) -> None:
        self.assertEqual(self.over((Rect(480, 110, 560, 150), "Subjects"), (Rect(0, 90, 1500, 180), "")), "Subjects")

    def test_it_is_brought_to_the_middle_first(self) -> None:
        agent, lower = Agent.__new__(Agent), Rect(300, 400, 700, 470)
        agent.mode = "drive"
        o = mock.Mock(window=winapi.WindowInfo(1, "Tree Questions", "Chrome_WidgetWin_1", "chrome.exe", 1))

        def scroll(element: screen.Element, *_: Any) -> bool:
            agent._brought = replace(element, rect=lower)
            return True

        with mock.patch.object(touch, "lies_over", return_value="Subjects"), mock.patch.object(agent, "_whole_page", return_value=(o, SEEN)), mock.patch.object(agent, "_scroll_to", side_effect=scroll) as scrolled:
            self.assertEqual(agent._from_under(self.button, o, Control()).rect, lower)
            middle = replace(self.button, rect=Rect(300, 420, 700, 490))
            self.assertIs(agent._from_under(middle, o, Control()), middle)  # a window of the page: scrolling does not help
        scrolled.assert_called_once()


class OneAllowForTheQuiz(unittest.TestCase):
    """ "Submit answer" after each question: asked once, also when the general way and the quick way take turns."""

    def asked(self, before: set[tuple[str, str, str]] | None, times: int = 1) -> int:
        taker = screen.Element(9, "button", "Submit answer", Rect(0, 0, 9, 9))
        question = mock.Mock(key="q", taker=taker, onward=taker, single=False, finish=None)
        found, agent = mock.Mock(question=question), mock.Mock(_allowed_in_this_task=before)
        for _ in range(times):  # each time the quick way begins anew
            run = quiz._Run.__new__(quiz._Run)
            run.agent, run.control, run.allowed, run.window = agent, Control(), False, mock.Mock(process="chrome.exe")
            with mock.patch.object(run, "press"), mock.patch.object(run, "look", return_value=(mock.Mock(), None)), mock.patch.object(quiz, "questions", return_value=[found]), mock.patch.object(tasker, "_site", return_value="leaf.example"):
                run.take_it(found)
        return int(agent._confirm.call_count)

    def test_asked_once(self) -> None:
        self.assertEqual(self.asked(set(), 3), 1)
        self.assertEqual(self.asked({("submit answer", "chrome.exe", "leaf.example")}), 0)

    def test_another_site_or_a_new_command_is_asked_again(self) -> None:
        self.assertEqual(self.asked({("submit answer", "chrome.exe", "maple.example")}), 1)
        self.assertEqual(self.asked(None, 2), 2)


class WordsOfAPicture(unittest.TestCase):
    """A program or a formula in a picture is asked with the words that were read; the picture itself goes out only if they are not enough."""

    def ask(self, words: str, votes: list[tuple[int | None, bool]], text: str = "What does it give for n = 8?", online: bool = True, card: bool = True, sends: bool = True) -> tuple[quiz.Vote, list[str]]:
        options = tuple(screen.Element(i, "button", n, Rect(0, 0, 9, 9)) for i, n in enumerate(("72", "18", "36", "8")))
        run = quiz._Run.__new__(quiz._Run)
        run.brain, run.control, sent = mock.Mock(spec=["online"], online=online), Control(), []

        def vote(_brain: Any, _q: Any, _c: Any, _around: str = "", picture: str = "") -> tuple[int | None, bool]:
            sent.append(picture)
            return votes[len(sent) - 1]

        shown = Image.new("RGB", (40, 40), "white")
        with mock.patch.object(run, "picture_of", return_value=(shown, words)), mock.patch.object(run, "may_send", return_value=sends), mock.patch.object(run, "sees_quickly", return_value=card), mock.patch.object(quiz.eyes, "_sent", return_value="PICTURE"), mock.patch.object(choices, "vote", side_effect=vote):
            return run.ask(quiz.Found(choices.Question(text, options, 3, 25, None, False), "", Rect(0, 0, 40, 40))), sent

    def test_words_are_enough(self) -> None:
        self.assertEqual(self.ask("n × (n+1)\n   2", [(2, True)]), (quiz.Vote(2, True), [""]))

    def test_not_sure_so_it_is_looked_at(self) -> None:
        self.assertEqual(self.ask("n × (n+1)\n   2", [(1, False), (2, True)]), (quiz.Vote(2, True), ["", "PICTURE"]))

    def test_the_model_of_the_laptop_gets_both(self) -> None:
        """No second model checks what it says."""
        self.assertEqual(self.ask("n × (n+1) / 2", [(2, True)], online=False), (quiz.Vote(2, True), ["PICTURE"]))

    def test_the_laptop_without_a_graphics_card(self) -> None:
        """Looking takes longer there: the words first, and the picture if they do not do. A drawing is always looked at."""
        self.assertEqual(self.ask("n × (n+1) / 2", [(2, True)], online=False, card=False), (quiz.Vote(2, True), [""]))
        self.assertEqual(self.ask("a²+ b", [(None, False), (2, True)], online=False, card=False), (quiz.Vote(2, True), ["", "PICTURE"]))
        self.assertEqual(self.ask("", [(2, True)], "How many leaves are drawn?", online=False, card=False), (quiz.Vote(2, True), ["PICTURE"]))

    def test_what_was_not_seen_is_not_sure(self) -> None:
        """The real one said "The image shows a tree with 4 distinct leaves" of a drawing that it had not got."""
        self.assertEqual(self.ask("", [(1, True)], "How many leaves are drawn?", online=False, sends=False), (quiz.Vote(1, False), [""]))
        self.assertEqual(self.ask("n × (n+1) / 2", [(2, True)], online=False, sends=False), (quiz.Vote(2, True), [""]))

    def test_a_drawing_is_looked_at(self) -> None:
        for words, text in (("", "What is shown?"), ("Root Leaf", "Which part is marked?"), ("y = 2x", "Which graph belongs to it?")):
            self.assertEqual(self.ask(words, [(0, True)], text)[1], ["PICTURE"], text)


class BroughtIntoView(unittest.TestCase):
    """On a slow computer the page still glides when its way is measured. Then one notch seemed to be short, and Sky scrolled too far, back and
    forth, six times, and gave up."""

    def scrolled(self, start: int, seen_of_it: Any, notch: int = 100) -> tuple[bool, list[int]]:
        view, at, turns = Rect(0, 80, 1020, 716), [start], list[int]()
        run = quiz._Run.__new__(quiz._Run)
        run.control, run.notch, run.bar, run.args, run.agent = Control(), 100.0, 0.13, {}, mock.Mock()

        def place() -> Rect:
            return Rect(80, at[0], 500, at[0] + 70)

        def scroll(_x: int, _y: int, notches: int, _c: Any) -> None:
            turns.append(notches)
            at[0] -= notches * notch

        def there(_key: Any) -> Any:
            option = screen.Element(1, "button", "A 3", place())
            return mock.Mock(), view, quiz.Found(choices.Question("Oak?", (option,), 1, 2, None, False), "")

        def still(_key: Any, _which: Any, before: int) -> int:
            now = place().center[1]
            return int(before + (now - before) * seen_of_it(len(turns)))

        with mock.patch.multiple(run, there=there, still=still), mock.patch.object(quiz.inputs, "scroll", scroll), mock.patch.object(quiz, "_rest"), mock.patch.object(quiz.touch, "_picture"):
            got = run.bring((), lambda f: f.question.options[0].rect)
        return got is not None and view.top < place().center[1] < view.bottom, turns

    def test_wherever_it_is(self) -> None:
        for name, seen_of_it in {"at once": lambda n: 1.0, "always a fifth": lambda n: 0.2, "first a tenth": lambda n: 0.1 if n == 1 else 1.0, "every second time": lambda n: 0.15 if n % 2 else 1.0}.items():
            for start in (-2600, -900, -300, 900, 1500, 2600, 5000):
                for notch in (53, 100, 150):
                    with self.subTest(name, start=start, notch=notch):
                        came, turns = self.scrolled(start, seen_of_it, notch)
                        self.assertTrue(came, turns)


class HowLargeAPictureIs(unittest.TestCase):
    """The fifth of five leaves was cut off, because the drawing was wider than the text around it."""

    def test_to_the_edge_or_to_what_stands_beside_it(self) -> None:
        def things(*r: Rect) -> Any:
            return mock.Mock(flow=[screen.Element(i, "text", "Oak", x) for i, x in enumerate(r)])

        seen, place = Rect(0, 100, 1200, 900), Rect(320, 200, 880, 600)
        self.assertEqual(quiz._up_to_the_next(place, things(Rect(320, 150, 880, 190), Rect(320, 610, 880, 640)), seen), Rect(0, 200, 1200, 600))
        self.assertEqual(quiz._up_to_the_next(place, things(Rect(20, 300, 200, 330), Rect(1000, 400, 1190, 430), Rect(950, 700, 1190, 730)), seen), Rect(200, 200, 1000, 600))
        self.assertEqual(quiz._up_to_the_next(place, things(Rect(500, 300, 600, 330)), seen), Rect(0, 200, 1200, 600))  # words in the picture itself

    def test_the_empty_paper_is_left_out(self) -> None:
        paper = Image.new("RGB", (800, 400), "white")
        self.assertEqual(quiz._without_margin(paper).size, (800, 400))
        paper.paste("green", (100, 150, 140, 180))
        paper.paste("green", (600, 200, 640, 230))
        self.assertEqual(quiz._without_margin(paper).size, (572, 112))


class Said(unittest.TestCase):
    def test_what_is_to_be_answered(self) -> None:
        for said, wanted in {
            "See, I will be giving you a task. Okay, read this question. Take the correct answer, click the correct answer and then click next, like that answer all the 25 questions": {"limit": 25, "repeat": True},
            "okay, see, you can see the screen, right? I want you to read the question, pick the correct answer, okay? Like that answer from one to ten questions": {"until": 10, "repeat": True},
            "answer questions 3 to 7": {"from": 3, "until": 7}, "solve till question ten": {"until": 10}, "answer question 5": {"from": 5, "until": 5},
            "do 5 questions": {"limit": 5}, "answer it and click next": {"repeat": False, "advance": True}, "answer this question": {"repeat": False, "advance": False},
        }.items():
            with self.subTest(said):
                commands = instant.parse(said) or []
                self.assertEqual([c.action for c in commands], ["answer_choices"])
                self.assertEqual({k: commands[0].args.get(k) for k in wanted}, wanted)

    def test_to_the_end(self) -> None:
        for text in ("Please read the question and tick the correct option and go on like this till the end", "See the question and choose the right one, and same way finish all the questions",
                     "Read the questions and select the answers"):
            action, args = question_intent.interpret(text) or ("", {})
            self.assertEqual((action, args.get("repeat"), args.get("advance")), ("answer_choices", True, True), text)
        self.assertEqual(question_intent.interpret("scroll down and read the options and tick the correct answer"), ("answer_choices", {"repeat": False, "advance": False}))
        for text in ("choose the option called dark mode in the settings", "tick the option remember me", "take the answer from the email and paste it in Word"):
            self.assertIsNone(question_intent.interpret(text), text)

    def test_said_while_it_is_done_already(self) -> None:
        running = "read the question and take the correct answer and like that answer all the twenty five questions"
        self.assertTrue(question_intent.joins(running, "just take the correct answer and then click over next"))
        for more in ("stop", "open WhatsApp", "answer from question three to seven"):
            self.assertFalse(question_intent.joins(running, more), more)
        self.assertFalse(question_intent.joins("answer this question", "take the correct answer and click next"))

    def test_what_is_no_order_to_answer(self) -> None:
        for said in ("what is the answer to question 3", "set the timer from 5 to 10", "type answer questions 1 to 10", "I want to give you a task", "go to question 5"):
            self.assertNotIn("answer_choices", [c.action for c in instant.parse(said) or []], said)


class Mind:
    online = True
    hedge = None

    def __init__(self, *answers: dict[str, str]) -> None:
        self.answers, self.asked = list(answers), list[tuple[Any, bool]]()

    def decide(self, messages: Any, form: Any, stop: Any, most: int = 0, deep: bool = False) -> dict[str, str]:
        self.asked.append((messages, deep))
        return self.answers.pop(0)


class Asking(unittest.TestCase):
    def question(self) -> quiz.Found:
        return quiz.questions(page((TEXT, "Question 1 of 3", 300, 200, 200, 24), (TEXT, "Which tree keeps its needles?", 300, 240, 500, 30), *card(320)))[0]

    def test_a_short_question_first(self) -> None:
        mind = Mind({"work": "", "answer": "A", "sure": "yes"})
        self.assertEqual(choices.vote(mind, self.question().question, Control()), (0, True))
        self.assertEqual([deep for _, deep in mind.asked], [False])
        self.assertLess(len(json.dumps(mind.asked[0][0])), 900)
        self.assertIsNone(mind.hedge)

    def test_thinking_only_when_unsure(self) -> None:
        mind = Mind({"work": "", "answer": "B", "sure": "no"}, {"why": "needles", "answer": "A"})
        self.assertEqual(choices.vote(mind, self.question().question, Control()), (0, True))
        self.assertEqual([deep for _, deep in mind.asked], [False, True])
        mind = Mind({"work": "", "answer": "B", "sure": "no"}, {"why": "", "answer": "?"})
        self.assertEqual(choices.vote(mind, self.question().question, Control()), (1, False))  # its first guess, and that is said

    def test_a_program_is_followed_in_the_open(self) -> None:
        for code in ("What does this program print?\ntotal = 0", "x = 4\ny = x * 2\nWhat is y?", "for (i = 0; i < 3; i++) {\n  s += i;\n}"):
            mind = Mind({"work": "total=0", "answer": "C", "sure": "yes"})
            self.assertEqual(choices.vote(mind, self.question().question, Control(), code), (2, True))
            messages, deep = mind.asked[0]
            self.assertFalse(deep)
            self.assertIn("after every step", messages[0]["content"])
        for plain in ("Which program has the most users?", "What is a loop in a river called?", "If 3x = 12, what is x?"):
            self.assertFalse(choices._TO_WORK_OUT.search(plain), plain)


class Ahead(unittest.TestCase):
    def test_begins_only_when_questions_are_to_be_answered(self) -> None:
        maker = quiz.Quiz()
        with mock.patch.object(quiz.threading, "Thread") as thread:
            for said in ("open notepad", "read this question", "answer question 5"):
                maker.begin_ahead(said)
            thread.assert_not_called()
            maker.begin_ahead("take the correct answer, click the correct answer")
            thread.assert_called_once()


if __name__ == "__main__":
    unittest.main()
