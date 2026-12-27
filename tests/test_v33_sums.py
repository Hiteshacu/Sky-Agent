"""Sums that a small AI writes down are computed by the program (sums.py)."""

import unittest
from typing import Any

from skyagent import choices, sums
from skyagent.inputs import Control
from skyagent.screen import Element
from skyagent.winapi import Rect


class WhatASumIs(unittest.TestCase):
    def test_as_people_and_models_write_it(self) -> None:
        for written, result in (
            ("6 × (6 + 1) / 2", 21), ("6*7/2 = 21", 21), ("x = 6*7/2", 21), ("6(6+1)", 42), ("6 x 7 / 2", 21), ("2^7 − 1", 127), ("3² + 1", 10),
            ("√49 + 1", 8), ("sqrt(16)", 4), ("5! / 4", 30), ("0+1+2+3+4", 10), ("-3 + 1", -2), ("17 % 5", 2),
        ):  # fmt: skip
            self.assertEqual(sums.value(written), result, written)

    def test_nothing_else_is_worked_out(self) -> None:
        for written in ("", "n*(n+1)/2", "__import__('os')", "9**9**9", "1/0", "(1", "open('a')", "True", "50!", "[1, 2]", "'a'*3", "(-8)**0.5", "a.b", "(lambda: 1)()"):
            self.assertIsNone(sums.value(written), written)


class WhichChoiceItIs(unittest.TestCase):
    def test_numbers(self) -> None:
        for choice, known in (("21", (21, 0)), ("1,024", (1024, 0)), ("-3.5 m/s", (-3.5, 1)), ("3/4", (0.75, 0)), ("50 %", (50, 0)), ("21.", (21, 0))):
            self.assertEqual(sums.number(choice), known, choice)
        for choice in ("Pine", "Oak 21", "21 of 30", "2^n", ""):
            self.assertIsNone(sums.number(choice), choice)
        self.assertTrue(sums.all_numbers(["21", "36", "42", "30"]))
        self.assertFalse(sums.all_numbers(["21", "36", "none of them"]))

    def test_the_one_that_fits(self) -> None:
        self.assertEqual(sums.which("6*(6+1)/2", ["21", "36", "42", "30"]), 0)
        self.assertEqual(sums.which("(60-20)/3", ["13.3", "40", "13", "20"]), 0)  # rounded as the choice is written
        self.assertIsNone(sums.which("(60-20)/3", ["12", "40", "13", "20"]))  # 13.33 is not 13
        self.assertIsNone(sums.which("6*7", ["42", "42.0", "1", "2"]))  # two fit
        self.assertIsNone(sums.which("n/2", ["21", "36"]))


class WhatItWrote(unittest.TestCase):
    """Sentences as the model on the laptop wrote them (practice/laptop_sums.py)."""

    def test_a_wrong_equation(self) -> None:
        for work, right in (
            ("Formula n(n+1)/2 with n=6 gives 6*7/2 = 42.", 21), ("Substitute n=8: 8*9*17/6 = 72*17/6 = 1224.", 204), ("n=8; n*(n+1)*(2*n+1)/6 = 8*9*17/6 = 1224", 204),
            ("6 × 7 ÷ 2 = 42", 21), ("$6 \\times 7 / 2 = 42$", 21), ("1,024*2 = 2,040", 2048), ("7 rows * 13 = 91, 91-2 = 88", 89), ("sqrt(16)+1 = 6", 5),
        ):  # fmt: skip
            self.assertEqual(sums.checked(work), (True, right), work)
        self.assertEqual(sums.checked("6*7 = 41. 41/1 = 41"), (True, None))  # what follows from it is not known

    def test_what_is_right_or_not_only_numbers(self) -> None:
        for work in (
            "Substitute n=6 into the formula: 6*(6+1)/2 = 6*7/2 = 42/2 = 21.", "x=3: y=3*(9)-6+1=27-6+1=22", "Total trees = 7 * 13 = 91. Standing trees = 91 - 2 = 89.",
            "Discounted price = $12 * (1 - 0.25) = $9 per bottle. Total for 3 bottles = $9 * 3 = $27.", "f(0)=1, f(1)=1, f(2)=3", "s = 1+4+9+25 = 39.", "", "2^8 - 1 = 256 - 1 = 255.",
            "(60-20)/3 = 13.33", "40/3 = 13", "40/3 = 14", "1/2 = 50%", "6+7 = 13*2 = 26", "2*60 = 120 = 2 hours", "n*6 + 1 = 10", "2n+1 = 13", "10 mod 3*1 = 1", "10:30 + 2 = 12:30",
            "f(3)+2 = 9", "max(3, 4*2) = 8", "half of 6+2 = 4", "3+12 = 5 times 3", "5! = 120", "n - 3*2 = 4", "(144+2)/4 = 146/4 = 36", "\\frac{6*7}{2} = 21", "25 % 7*2 = 8",
        ):  # fmt: skip
            self.assertFalse(sums.checked(work).wrong, work)

    def vote(self, text: str, work: str, letter: str, *four: str, sure: str = "yes", around: str = "") -> tuple[int | None, bool]:
        class Mind:
            online = False

            def decide(self, *_: Any) -> dict[str, str]:
                return {"work": work, "answer": letter, "sure": sure}

        options = tuple(Element(i, "Button", name, Rect(0, i * 40, 200, i * 40 + 30)) for i, name in enumerate(four))
        return choices.vote(Mind(), choices.Question(text, options, 1, 1, None, False), Control(), around)

    def test_the_choice_that_is_right_is_taken(self) -> None:
        four = "21", "36", "42", "30"
        self.assertEqual(self.vote("Which value comes out for n = 6?", "6*7/2 = 42", "C", *four), (0, True))
        self.assertEqual(self.vote("Which value comes out for n = 6?", "6*7/2 = 42", "?", *four, sure="no"), (0, True))
        self.assertEqual(self.vote("Which value comes out for n = 6?", "6*7/2 = 21", "A", *four), (0, True))
        self.assertEqual(self.vote("Which value comes out for n = 6?", "6*8/2 = 42", "C", *four), (2, False))  # 24 is no choice: it says that it is unsure
        self.assertEqual(self.vote("How many leaves has a clover?", "It has three.", "B", "2", "3", "5", "8"), (1, True))

    def test_a_formula_in_a_picture_is_no_program(self) -> None:
        read = "\nTHE TEXT IN THE PICTURE of this question, as a program read it (single letters and signs may be wrong, such as l for 1):\ny = n × (n + 1) / 2"
        self.assertEqual(self.vote("What is y for n = 6?", "6*7/2 = 42", "C", "21", "36", "42", "30", around=read), (0, True))
        self.assertEqual(self.vote("What is y at the end?", "1+1 = 11", "A", "11", "2", "1", "0", around=read.partition(":\n")[0] + ":\nlet y = '1';\ny = y + '1';"), (0, True))
        self.assertEqual(self.vote("What is the area of a triangle with base 6 cm and height 7 cm?", "6*7/2 = 42", "C", "21 cm²", "36 cm²", "42 cm²", "30 cm²"), (0, True))

        self.assertEqual(self.vote("Let n = 6. What comes out for the whole range of trees, while k stays the same?", "6*7/2 = 42", "C", "21", "36", "42", "30"), (0, True))

    def test_not_where_numbers_mean_something_else(self) -> None:
        self.assertEqual(self.vote("What does this program print?", "1+1 = 11", "A", "11", "2", "1", "0"), (0, True))
        self.assertEqual(self.vote("What is the sum of these binary numbers?", "101+1 = 110", "A", "110", "102", "111", "100"), (0, True))
        self.assertEqual(self.vote("What is 101 + 1 in base 2?", "101+1 = 110", "A", "110", "102", "111", "100"), (0, True))


if __name__ == "__main__":
    unittest.main()
