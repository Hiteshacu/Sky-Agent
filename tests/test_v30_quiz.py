"""Quizzes that are read as a whole page: which questions and choices are there, what the sentence asks for, how the AI is asked. Nothing is clicked."""
from __future__ import annotations

import json
import unittest
from typing import Any
from unittest import mock

from skyagent import choices, instant, quiz, screen, tasker, winapi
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

    def test_a_program_is_thought_about_at_once(self) -> None:
        mind = Mind({"why": "", "answer": "C"})
        self.assertEqual(choices.vote(mind, self.question().question, Control(), "What does this program print?\ntotal = 0"), (2, True))
        self.assertEqual([deep for _, deep in mind.asked], [True])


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
