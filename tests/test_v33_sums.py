"""Sums that a small AI writes down are computed by the program (sums.py)."""

import unittest

from skyagent import sums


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


if __name__ == "__main__":
    unittest.main()
