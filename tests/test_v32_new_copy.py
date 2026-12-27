"""Which copy runs, the update by double-click, and two models that answer together. Nothing is asked online."""
from __future__ import annotations

import pathlib
import re
import tempfile
import time
import unittest
from typing import Any
from unittest import mock

from skyagent import choices, product, providers, relay, taskbrain
from skyagent.inputs import Control
from skyagent.screen import Element
from skyagent.winapi import Rect
from tests import REAL_ONLINE

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIRST, SECOND = providers.PROVIDERS["nvidia"].solves


class WhichCopy(unittest.TestCase):
    def test_a_copy_from_the_zip_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            here = pathlib.Path(folder, "skyagent")
            here.mkdir()
            with mock.patch.object(product, "__file__", str(here / "product.py")):
                self.assertEqual(product.made(), "")
                (here / "made.txt").write_text("$Format:%ct %h$\n")  # not packed by GitHub
                self.assertEqual(product.made(), "")
                (here / "made.txt").write_text("1798387200 1a2b3c4\n")
                self.assertRegex(product.made(), r"^2\d Dec 2026 \d\d:\d\d \(1a2b3c4\)$")

    def test_the_update_keeps_the_settings(self) -> None:
        text = (ROOT / "Update Sky Agent.bat").read_bytes().decode()
        self.assertEqual(text.count("\r\n"), text.count("\n"))  # cmd.exe needs it
        self.assertNotRegex(text, r"(?i)reset|clean|force(?! \$env:NEW|\")|del ")
        self.assertIn("skyagent/made.txt export-subst", (ROOT / ".gitattributes").read_text())
        self.assertTrue(re.search(r"(?m)^/?data/?$", (ROOT / ".gitignore").read_text()))


def question(text: str = "Which tree keeps its needles?") -> choices.Question:
    options = tuple(Element(i, "button", n, Rect(0, 40 * i, 90, 40 * i + 30)) for i, n in enumerate(("Pine", "Oak", "Birch"), 1))
    return choices.Question(text, options, 1, 9, None, False)


class Service(taskbrain.TaskBrain):
    """Every model has its own answer and its own speed."""

    def __init__(self, says: dict[str, tuple[str, str, float]], thought: str = "A", exact: bool = False) -> None:
        super().__init__(FIRST, True, "k", "nvidia", exact=exact)
        self.says, self.thought, self.asked = says, thought, []  # type: ignore[var-annotated]

    def decide(self, messages: Any, form: Any, stop: Any, most: int = 260, deep: bool = False) -> dict[str, Any]:
        model = self.prefers[0] if self.prefers else self.model
        self.asked.append((model, deep))
        self.last = model
        if deep:
            return {"why": "", "answer": self.thought}
        letter, sure, seconds = self.says[model]
        ends = time.monotonic() + seconds
        while time.monotonic() < ends:
            if stop():
                raise taskbrain.GroqError("Cancelled")
            time.sleep(0.01)
        if letter == "!":
            raise taskbrain.GroqError("busy")
        return {"work": "", "answer": letter, "sure": sure}


class TwoTogether(unittest.TestCase):
    def vote(self, a: tuple[str, str, float], b: tuple[str, str, float], thought: str = "A", exact: bool = False, text: str = "Which tree keeps its needles?") -> tuple[int | None, bool, int]:
        mind = Service({FIRST: a, SECOND: b}, thought, exact)
        with mock.patch.object(choices, "LATE", 0.1):
            letter, sure = choices.vote(mind, question(text), Control())
        self.asked = mind.asked
        return letter, sure, sum(deep for _, deep in mind.asked)

    def test_the_same_answer_twice_is_taken(self) -> None:
        self.assertEqual(self.vote(("B", "yes", 0), ("B", "no", 0.02)), (1, True, 0))
        self.assertEqual({m for m, _ in self.asked}, {FIRST, SECOND})
        self.assertEqual(self.vote(("B", "yes", 0), ("B", "yes", 0), text="What does this program print?\nprint(3)"), (1, True, 0))

    def test_different_answers_are_thought_about(self) -> None:
        self.assertEqual(self.vote(("B", "yes", 0), ("C", "yes", 0), "C"), (2, True, 1))
        self.assertEqual(self.vote(("B", "yes", 0), ("C", "yes", 0), "A"), (0, False, 1))  # three different ones: it says that it is not sure
        self.assertEqual(self.vote(("B", "yes", 0), ("C", "yes", 0), "?"), (1, False, 1))

    def test_a_late_one_is_not_waited_for(self) -> None:
        began = time.monotonic()
        self.assertEqual(self.vote(("B", "yes", 0), ("C", "yes", 5)), (1, True, 0))
        self.assertLess(time.monotonic() - began, 1)
        self.assertEqual(self.vote(("!", "", 0), ("C", "yes", 0.02)), (2, True, 0))
        self.assertEqual(self.vote(("!", "", 0), ("C", "no", 0.02), "A"), (0, True, 1))
        with self.assertRaises(taskbrain.GroqError):
            self.vote(("!", "", 0), ("!", "", 0))

    def test_a_model_that_the_user_chose_is_the_only_one(self) -> None:
        self.assertEqual(self.vote(("B", "yes", 0), ("C", "yes", 0), exact=True), (1, True, 0))
        self.assertEqual(self.asked, [(FIRST, False)])


class Thinking(unittest.TestCase):
    def setUp(self) -> None:
        for known in (taskbrain._says_no, taskbrain._no_form, taskbrain._works, relay._slow, relay._until, relay._row, relay._takes):
            self.addCleanup(known.clear)
            known.clear()
        patch = mock.patch.object(taskbrain.TaskBrain, "_online", REAL_ONLINE)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_switches_of_a_model(self) -> None:
        mind = taskbrain.TaskBrain(SECOND, True, "k", "nvidia")
        self.assertNotIn("reasoning_budget", mind._body(SECOND, [], 0, True, 100))  # it refuses this one
        self.assertIn("reasoning_budget", mind._body(FIRST, [], 0, True, 100))

    def test_what_is_refused_with_thinking_is_kept_for_quick_answers(self) -> None:
        mind = taskbrain.TaskBrain(SECOND, True, "k", "nvidia", exact=True)
        mind.hedge = 1.0
        bodies: list[dict[str, Any]] = []

        def post(body: Any, stop: Any, patience: float) -> tuple[int, Any, float]:
            bodies.append(body)
            deep = body.get("chat_template_kwargs", {}).get("enable_thinking")
            return (400, "not this switch", 0.0) if deep else (200, {"choices": [{"message": {"content": "fine"}}]}, 0.0)

        with mock.patch.object(mind, "_post", post):
            mind._online([], lambda: False, 100, True)
            bodies.clear()
            mind._online([], lambda: False, 100, False)
        self.assertEqual(bodies[0]["chat_template_kwargs"], {"enable_thinking": False})

    def test_thinking_long_is_not_being_slow(self) -> None:
        mind = taskbrain.TaskBrain(FIRST, True, "k", "nvidia", exact=True)
        mind.hedge = 1.0
        for deep in (True, False):
            with mock.patch.object(relay, "TARDY", 0.0), mock.patch.object(mind, "_post", return_value=(200, {"choices": [{"message": {"content": "fine"}}]}, 0.0)):
                mind._online([], lambda: False, 100, deep)
            self.assertEqual(relay.slow(f"{mind._base} {FIRST}"), not deep)


if __name__ == "__main__":
    unittest.main()
