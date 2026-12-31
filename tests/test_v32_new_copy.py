"""Which copy runs, the update by double-click, and two models that answer together. Nothing is asked online."""
from __future__ import annotations

import pathlib
import re
import tempfile
import time
import unittest
from typing import Any
from unittest import mock

from PIL import Image

from skyagent import choices, product, providers, quiz, reader, relay, taskbrain, ui, updates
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

    def test_the_newest_one_is_asked_for_without_telling_anything(self) -> None:
        class Reply:
            def __enter__(self) -> Any: return self
            def __exit__(self, *_: Any) -> None: pass
            def read(self, _: int) -> bytes: return b'[{"commit": {"committer": {"date": "2026-12-27T16:00:00Z"}}}]'

        with mock.patch.object(updates.urllib.request, "urlopen", return_value=Reply()) as asked:
            self.assertEqual(updates.newest_copy(), 1798387200)
        request = asked.call_args.args[0]
        branch = re.search(r'set "BRANCH=(.+?)"', (ROOT / "Update Sky Agent.bat").read_text())
        self.assertIsNotNone(branch)
        self.assertIn(f"sha={branch[1] if branch else ''}&", request.full_url)  # the one that the update would fetch
        self.assertEqual(dict(request.header_items()), {"User-agent": "SkyAgent"})
        with mock.patch.object(updates.urllib.request, "urlopen", side_effect=OSError):
            self.assertEqual(updates.newest_copy(), 0)

    def test_an_old_copy_says_so_once(self) -> None:
        window = mock.Mock(told_newest=0)
        with mock.patch.object(updates, "newest_copy", return_value=2000), mock.patch.object(product, "made_at", return_value=(1000, "1a2b3c4")):
            self.assertTrue(ui.App._older_copy(window))
            ui.App._older_copy(window)
        window.ui_queue.put.assert_called_once()
        self.assertIn("OLD copy", window.ui_queue.put.call_args.args[0].args[0])
        window = mock.Mock(told_newest=0)
        for newest, mine in ((2000, 2000), (2000, 3000), (2000, 0), (0, 1000)):  # the newest, one of a developer, nobody can tell, no internet
            with mock.patch.object(updates, "newest_copy", return_value=newest), mock.patch.object(product, "made_at", return_value=(mine, "")):
                self.assertEqual(ui.App._older_copy(window), newest > 0)
        window.ui_queue.put.assert_not_called()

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


class InAPicture(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(setattr, choices, "_no_pictures", 0.0)

    def test_the_words_keep_their_rows_and_indents(self) -> None:
        read = [(Rect(60, 40, 160, 60), "s += i * 2"), (Rect(20, 10, 200, 30), "for i in range(4):"), (Rect(20, 71, 100, 91), "print(s)"), (Rect(220, 11, 270, 31), "# sum")]
        self.assertEqual(quiz.laid_out(read), "for i in range(4):  # sum\n    s += i * 2\nprint(s)")
        self.assertEqual(quiz.laid_out([]), "")

    def test_the_reader_and_what_replaces_it(self) -> None:
        picture = Image.new("RGB", (40, 20))
        words = [(Rect(0, 0, 9, 9), "x = 1")]
        with mock.patch.object(reader, "there", return_value=True), mock.patch.object(reader.ocr, "lines", return_value=words) as windows:
            with mock.patch.object(reader, "_asked", return_value=words):
                self.assertEqual(reader.lines(picture), (words, True))
            windows.assert_not_called()
            with mock.patch.object(reader, "_asked", side_effect=TimeoutError):
                self.assertEqual(reader.lines(picture), (words, False))
        line = mock.Mock(poll=mock.Mock(return_value=True), recv=mock.Mock(return_value=[((1, 2, 3, 4), "y")]))
        with mock.patch.object(reader, "_open", return_value=line):
            self.assertEqual(reader._asked(picture), [(Rect(1, 2, 3, 4), "y")])
        with mock.patch.dict("os.environ", clear=True):
            self.assertEqual(reader.serve(), 1)  # started by somebody else: nothing happens

    def test_a_service_that_takes_no_pictures_gets_the_words(self) -> None:
        pictures = []

        def decide(mind: Any, messages: Any, form: Any, stop: Any, most: int = 260, deep: bool = False) -> dict[str, Any]:
            pictures.append(bool(messages[-1].get("picture")))
            if pictures[-1]:
                raise taskbrain.GroqError("content safety screening is temporarily unavailable")
            return {"work": "", "answer": "C", "sure": "yes"}

        mind = Service({})
        with mock.patch.object(Service, "decide", decide):
            self.assertEqual(choices.vote(mind, question(), Control(), "THE TEXT IN THE PICTURE", "cGlj"), (2, True))
            self.assertIn(True, pictures)
            pictures.clear()
            self.assertEqual(choices.vote(mind, question(), Control(), "THE TEXT IN THE PICTURE", "cGlj"), (2, True))
            self.assertNotIn(True, pictures)  # it does not wait for the same refusal again

    def test_one_that_never_answers(self) -> None:
        def decide(mind: Any, messages: Any, form: Any, stop: Any, most: int = 260, deep: bool = False) -> dict[str, Any]:
            while messages[-1].get("picture"):
                if stop():
                    raise taskbrain.GroqError("Cancelled")
                time.sleep(0.01)
            return {"work": "", "answer": "B", "sure": "yes"}

        with mock.patch.object(Service, "decide", decide), mock.patch.object(choices, "FOR_A_PICTURE", 0.1):
            self.assertEqual(choices.vote(Service({}), question(), Control(), "", "cGlj"), (1, True))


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
        for known in (taskbrain._says_no, taskbrain._no_form, taskbrain._works, taskbrain._refused, relay._slow, relay._until, relay._row, relay._takes):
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

    def test_who_thinks_first(self) -> None:
        chosen = providers.PROVIDERS["nvidia"].models[0]
        for deep, exact, first in ((True, False, FIRST), (False, False, chosen), (True, True, chosen)):
            mind, asked = taskbrain.TaskBrain(chosen, True, "k", "nvidia", exact=exact), []

            def post(body: Any, stop: Any, patience: float, asked: list[str] = asked) -> tuple[int, Any, float]:
                asked.append(body["model"])
                return 200, {"choices": [{"message": {"content": "fine"}}]}, 0.0

            with mock.patch.object(mind, "_post", post):
                mind._online([], lambda: False, 100, deep)
            self.assertEqual(asked, [first])

    def test_thinking_long_is_not_being_slow(self) -> None:
        mind = taskbrain.TaskBrain(FIRST, True, "k", "nvidia", exact=True)
        mind.hedge = 1.0
        for deep in (True, False):
            with mock.patch.object(relay, "TARDY", 0.0), mock.patch.object(mind, "_post", return_value=(200, {"choices": [{"message": {"content": "fine"}}]}, 0.0)):
                mind._online([], lambda: False, 100, deep)
            self.assertEqual(relay.slow(f"{mind._base} {FIRST}"), not deep)


if __name__ == "__main__":
    unittest.main()
