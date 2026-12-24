"""Coding questions: what is wanted, what a page says after running code, and which lines are changed. Nothing is run, clicked or asked."""

from __future__ import annotations

import unittest
from typing import Any

from skyagent import coder, screen
from skyagent.winapi import Rect, WindowInfo

CODE = ["def total(prices):", "    result = 0", "    for price in prices:", "        result += prise", "    return result"]


def seen(*things: tuple[str, str, Rect], **more: Any) -> screen.Observation:
    found = [screen.Element(i, kind, name, rect, editable=kind == "edit", **more) for i, (kind, name, rect) in enumerate(things, 1)]
    return screen.Observation(WindowInfo(1, "Page - Microsoft Edge", "Chrome_WidgetWin_1", "msedge.exe", 1), Rect(0, 0, 900, 900), Rect(0, 0, 900, 900), found, "")


class Wanted(unittest.TestCase):
    def test_the_users_own_words(self) -> None:
        for text in ("read all the questions, answer them and go next, and if there is a coding question write the code and run it",
                     "answer all the questions in this quiz, write the code, run it and fix the errors", "write the code for this question and run it", "solve this coding question"):
            self.assertEqual(coder.wanted(text), "quiz", text)
        for text in ("run the code and fix the error", "debug this program", "run this code and correct the error only at that line", "run it and fix the error"):
            self.assertEqual(coder.wanted(text), "here", text)
        for text in ("what is a coding question", "explain how to run this code", "fix the spelling", "correct the grammar of this email", "run notepad", "answer the questions of this quiz"):
            self.assertEqual(coder.wanted(text), "", text)

    def test_how_to_mend_is_no_choice_of_questions(self) -> None:
        from skyagent import tasker

        for text in ("answer all questions and correct only that line", "answer all questions, not rewriting everything from the start", "answer every question, don't rewrite the whole code"):
            self.assertIsNone(tasker._ONE_OF_THEM.search(coder.plain_goal(text)), text)
        for text in ("answer only the first question", "answer all questions except the last", "answer question 3"):
            self.assertIsNotNone(tasker._ONE_OF_THEM.search(coder.plain_goal(text)), text)

    def test_write_or_mend(self) -> None:
        self.assertTrue(coder.is_stub(["def reverse(items):", "    # write your code here", "    pass"]))
        self.assertTrue(coder.is_stub([]))
        self.assertFalse(coder.is_stub(CODE))
        self.assertTrue(coder.only_mends("run the code and fix the error", ""))
        self.assertTrue(coder.only_mends("answer all questions", "Fix the bug in this program."))
        self.assertFalse(coder.only_mends("write the code and run it, and fix the error", "Write a function that adds two numbers."))
        self.assertFalse(coder.only_mends("solve this question and run the code", "Write a function."))


class ThePage(unittest.TestCase):
    def test_the_button_that_runs(self) -> None:
        for name in ("Run", "▶ Run code", "Run Code (Ctrl+Enter)", "Run tests", "Execute", "Compile & Run", "Compile and run", "Run query", "Run my code", "Run Python", "Test code"):
            self.assertGreater(coder.runs(screen.Element(1, "button", name, Rect(0, 0, 9, 9))), 1, name)
        for name in ("Running shoes", "Submit", "Run for office", "Test yourself", "Next question", "Tests", "Runs", "Reset code", "Checkout"):
            self.assertEqual(coder.runs(screen.Element(1, "button", name, Rect(0, 0, 9, 9))), 0, name)
        two = seen(("button", "Run", Rect(0, 0, 50, 20)), ("button", "Run", Rect(0, 400, 50, 420)))
        self.assertIsNone(coder.run_button(two))
        both = seen(("button", "Run", Rect(0, 0, 50, 20)), ("button", "Run tests", Rect(60, 0, 120, 20)))
        self.assertEqual(coder.run_button(both).name, "Run tests")  # type: ignore[union-attr]

    def test_the_box_for_the_code(self) -> None:
        code, stdin, name = ("edit", "Code", Rect(0, 0, 700, 300)), ("edit", "Custom input", Rect(0, 310, 700, 400)), ("edit", "Your name", Rect(0, 410, 200, 430))
        self.assertEqual(coder.code_box(seen(code, stdin, name)).name, "Code")  # type: ignore[union-attr]
        self.assertIsNone(coder.code_box(seen(stdin, name)))
        self.assertIsNone(coder.code_box(seen(("edit", "One", Rect(0, 0, 700, 300)), ("edit", "Two", Rect(0, 310, 700, 600)))))  # which one?
        tiny = screen.Element(9, "edit", "Editor content", Rect(77, 9, 77, 28), editable=True)
        self.assertIs(coder.code_box(seen(stdin), [tiny]), tiny)

    def test_only_what_is_new(self) -> None:
        base = ["Question 2", "1", "2", *CODE, "Run", "Output"]
        now = ["Question 2", "1", "2", *CODE[:3], "        result += price", CODE[4], "Run", "Output", "5", "Question 2"]
        self.assertEqual(coder.fresh(now, base, CODE, [*CODE[:3], "        result += price", CODE[4]]), ["5", "Question 2"])
        self.assertEqual(coder.fresh(["Task", "NameError: x", "  result += prise"], ["Task"], CODE, CODE), ["NameError: x", "  result += prise"])

    def test_what_the_page_says(self) -> None:
        for text in ("NameError: name 'x' is not defined", "Traceback (most recent call last):", "main.c:3:5: error: expected ';'", "Wrong Answer", "2 of 3 tests passed", "Passed: 0/3", "SyntaxError: invalid syntax",
                     "java.lang.NullPointerException", "Time limit exceeded", "error[E0425]: cannot find value", "Test 1 failed", "Compilation error", "no such column: nam", "Segmentation fault"):
            self.assertEqual(coder.verdict(text), "bad", text)
        for text in ("3 of 3 tests passed", "All tests passed!", "Accepted", "Correct", "Passed: 3/3", "3 passed, 0 failed", "Your solution is correct"):
            self.assertEqual(coder.verdict(text), "good", text)
        for text in ("[3, 2, 1]", "", "Output\nhello", "The error rate is 5", "0 errors\n[1]"):
            self.assertEqual(coder.verdict(text), "", text)

    def test_the_line_that_is_named(self) -> None:
        self.assertEqual(coder.named_line('File "main.py", line 4, in total\nNameError: x', CODE), 4)
        self.assertEqual(coder.named_line('File "tests.py", line 24, in total\n    result += prise\nNameError: x', CODE), 4)  # tests stand above the code
        self.assertEqual(coder.named_line("main.py:2:5: error: bad", CODE), 2)
        self.assertEqual(coder.named_line('File "main.py", line 90\nNameError: x', CODE), 0)
        self.assertEqual(coder.named_line("line 3 of the poem", CODE), 0)


class Mending(unittest.TestCase):
    right = [*CODE[:3], "        result += price", CODE[4]]

    def change(self, new: str, first: int = 4, last: int = 4) -> list[str] | str:
        return coder.mended(CODE, [{"first": first, "last": last, "new": new}])

    def test_however_the_ai_writes_it(self) -> None:
        for new in ("        result += price", "result += price", "4| result += price", "4|         result += price", "```python\n        result += price\n```", "        result += price\n", "        result += price   "):
            self.assertEqual(self.change(new), self.right, new)

    def test_lines_are_added_and_deleted(self) -> None:
        more = self.change("if price > 0:\n    result += price")
        self.assertEqual(more, [*CODE[:3], "        if price > 0:", "            result += price", CODE[4]])
        self.assertEqual(coder.mended([*CODE, "print(total([1]))"], [{"first": 6, "last": 6, "new": ""}]), CODE)
        self.assertEqual(coder.mended(self.right, [{"first": 6, "last": 6, "new": "print(total([1]))"}]), [*self.right, "print(total([1]))"])

    def test_what_is_refused(self) -> None:
        for first, last, new in ((9, 9, "x = 1"), (4, 2, "x"), (4, 4, "        result += prise"), (4, 4, "        result += (price")):
            self.assertIsInstance(self.change(new, first, last), str, new)
        self.assertIsInstance(coder.mended(CODE, [{"first": 3, "last": 4, "new": "a = 1"}, {"first": 4, "last": 4, "new": "b = 1"}]), str)
        self.assertIsInstance(coder.mended(CODE, [{"first": 4, "last": 4, "new": "result += price"}], [self.right]), str)  # tried before
        self.assertIsInstance(coder.mended(CODE, [{"line": 4}]), str)

    def test_other_languages_and_tabs(self) -> None:
        java = ["int f(int n) {", "\tint r = 0", "\treturn r;", "}"]
        self.assertEqual(coder.mended(java, [{"first": 2, "last": 2, "new": "    int r = 0;"}]), ["int f(int n) {", "\tint r = 0;", "\treturn r;", "}"])

    def test_only_these_lines_are_touched(self) -> None:
        import random

        self.assertEqual(coder.pieces(CODE, self.right), [(3, 4, ["        result += price"])])
        chance = random.Random(4)
        for _ in range(3000):
            old = [chance.choice("abcd") for _ in range(chance.randint(1, 8))]
            new = [chance.choice("abcde") for _ in range(chance.randint(1, 8))]
            result, below = list(old), len(old)
            for a, b, instead in coder.pieces(old, new):
                self.assertTrue(a < b <= below, (old, new))
                below = a
                result[a:b] = instead
            self.assertEqual(result, new)

    def test_the_change_in_words(self) -> None:
        self.assertEqual(coder.told_change(CODE, self.right), "line 4: “result += prise” → “result += price”")


if __name__ == "__main__":
    unittest.main()
