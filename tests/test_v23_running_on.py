"""The work goes on: models take turns, outages are waited out, and nothing that was done is forgotten. No AI and no service is asked."""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from skyagent import agent as agent_module
from skyagent import product, providers, relay, taskbrain, tasker, ui, unfinished
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.groq import GroqError
from tests import REAL_ONLINE, test_v15
from tests import test_offline as base
from tests.test_v15 import WHOLE, step

FORM = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
ASKED = [{"role": "system", "content": "You choose."}, {"role": "user", "content": "Which seat?"}]
NVIDIA = providers.PROVIDERS["nvidia"].models


def good(text: str = "L5") -> tuple[int, Any, float]:
    return 200, {"choices": [{"message": {"content": json.dumps({"answer": text})}}]}, 0.0


class TakingTurns(unittest.TestCase):
    """``plan``: what each model answers, one after the other; the last one stays."""

    def setUp(self) -> None:
        for known in (taskbrain._says_no, taskbrain._no_form, taskbrain._works, taskbrain._refused):
            known.clear()  # type: ignore[attr-defined]
        relay.clear()
        self.asked: list[str] = []
        self.told: list[str] = []
        patches = [mock.patch.object(taskbrain.TaskBrain, "_online", REAL_ONLINE), mock.patch.object(taskbrain, "AGAIN", (0.02,) * 22), mock.patch.object(relay, "SLOW", 0.05),
                   mock.patch.object(relay, "POOR", 0.05), mock.patch.object(taskbrain, "HEDGE", 0.3)]  # fmt: skip
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(relay.clear)

    def test_a_model_is_left_before_it_is_full(self) -> None:
        """A made-up service that takes 12 questions "a minute" from each model, one of them only 8; a minute is a second here."""
        takes = {m: 8 if m == NVIDIA[1] else 12 for m in NVIDIA}
        came: dict[str, list[float]] = {m: [] for m in NVIDIA}
        refused: list[str] = []

        def post(_: Any, body: Any, *__: Any) -> tuple[int, Any, float]:
            now, m = time.monotonic(), body["model"]
            came[m].append(now)
            if sum(now - t < 1.0 for t in came[m]) > takes[m]:
                refused.append(m)
                return 429, "Too Many Requests", 0.0
            return good()

        mind = taskbrain.TaskBrain(NVIDIA[0], True, "test-key", "nvidia")
        mind.patience, mind.told_busy = 30.0, self.told.append
        few = mock.Mock(wraps=providers.PROVIDERS["nvidia"], a_minute=12, models=NVIDIA, seeing=())
        with mock.patch.object(relay, "MINUTE", 1.05), mock.patch.dict(providers.PROVIDERS, {"nvidia": few}), mock.patch.object(taskbrain.TaskBrain, "_post", post):
            began = time.monotonic()
            for n in range(80):
                self.assertIn("L5", str(mind.decide(ASKED, FORM, lambda: False)))
                if n == 40:  # all of them together take 44: only the one that takes fewer than we thought had to say so
                    self.assertTrue(set(refused) <= {NVIDIA[1]} and len(refused) <= 2, refused)
            took = time.monotonic() - began
        self.assertLessEqual(len(refused), 10)  # more than all of them take: a try now and then, no storm
        self.assertLess(took, 8.0)

    def test_who_is_slow_is_not_asked_first_again(self) -> None:
        """Somebody waits. The first two think for long: a third one is asked, answers, and is asked first the next time."""
        asked: list[str] = []

        def post(_: Any, body: Any, stop: Any, *__: Any) -> tuple[int, Any, float]:
            asked.append(body["model"])
            ends = time.monotonic() + (5.0 if body["model"] in NVIDIA[:2] else 0.02)
            while time.monotonic() < ends and not stop():
                time.sleep(0.01)
            return good()

        mind = taskbrain.TaskBrain(NVIDIA[0], True, "test-key", "nvidia")
        mind.hedge = 0.1
        few = mock.Mock(wraps=providers.PROVIDERS["nvidia"], a_minute=30, models=NVIDIA, seeing=())
        with mock.patch.object(relay, "TARDY", 0.05), mock.patch.dict(providers.PROVIDERS, {"nvidia": few}), mock.patch.object(taskbrain.TaskBrain, "_post", post):
            began = time.monotonic()
            self.assertIn("L5", str(mind.decide(ASKED, FORM, lambda: False)))
            self.assertLess(time.monotonic() - began, 1.5)
            self.assertEqual(list(NVIDIA[:3]), asked[:3])
            asked.clear()
            mind.decide(ASKED, FORM, lambda: False)
            self.assertEqual([NVIDIA[2]], asked)
            with mock.patch.object(relay, "MINUTE", 0.0):  # after a while it gets another chance
                relay.took(f"{mind._base} {NVIDIA[0]}", 9.0)
            self.assertFalse(relay.slow(f"{mind._base} {NVIDIA[0]}"))

    def test_who_is_slow_all_day_is_asked_less_and_less(self) -> None:
        relay.clear()
        self.addCleanup(relay.clear)
        clock = [1000.0]
        with mock.patch.object(relay, "time", mock.Mock(monotonic=lambda: clock[0])):
            for lasts in (60, 120, 240, 480, 900, 900):
                relay.took("a", 30.0)
                clock[0] += lasts - 1
                self.assertTrue(relay.slow("a"))
                clock[0] += 2
                self.assertFalse(relay.slow("a"))
            relay.took("a", 0.5)  # and one good answer makes it good again
            relay.outrun("a")
            self.assertFalse(relay.slow("a"))  # once can be chance
            relay.outrun("a")
            self.assertTrue(relay.slow("a"))

    def test_a_full_key_does_not_hide_who_is_slow(self) -> None:
        """No hurry is asked for. The first model hangs: that costs time twice, and not at every question."""
        asked: list[str] = []

        def post(_: Any, body: Any, stop: Any, *__: Any) -> tuple[int, Any, float]:
            asked.append(body["model"])
            ends = time.monotonic() + (5.0 if body["model"] == NVIDIA[0] else 0.02)
            while time.monotonic() < ends and not stop():
                time.sleep(0.01)
            return good()

        mind = taskbrain.TaskBrain(NVIDIA[0], True, "test-key", "nvidia")
        few = mock.Mock(wraps=providers.PROVIDERS["nvidia"], a_minute=30, models=NVIDIA, seeing=())
        with mock.patch.object(taskbrain, "HEDGE", 0.1), mock.patch.dict(providers.PROVIDERS, {"nvidia": few}), mock.patch.object(taskbrain.TaskBrain, "_post", post):
            for _ in range(4):
                mind.decide(ASKED, FORM, lambda: False)
        self.assertEqual([*NVIDIA[:2], *NVIDIA[:2], NVIDIA[1], NVIDIA[1]], asked)

    def test_the_pace_of_one_model(self) -> None:
        clock = [1000.0]
        with mock.patch.object(relay, "time", mock.Mock(monotonic=lambda: clock[0])):
            for _ in range(30):
                self.assertTrue(relay.ready("a", 30))
                relay.asks("a")
                clock[0] += 1
            self.assertAlmostEqual(30.0, relay.rest("a", 30))
            self.assertTrue(relay.ready("b", 30))  # each on its own
            relay.asks("a")
            relay.refused("a", 30)  # 30 before it were too many: 24 from now on
            clock[0] += 30.5
            self.assertFalse(relay.ready("a", 30))
            clock[0] += 60
            for _ in range(24):
                self.assertTrue(relay.ready("a", 30))
                relay.asks("a")
            self.assertFalse(relay.ready("a", 30))
            for _ in range(12):
                relay.good("a", 30)  # and more again, little by little
            self.assertTrue(relay.ready("a", 30))
            for _ in range(10):  # refused again and again: tried again soon, and not a minute later
                relay.asks("d")
                relay.refused("d", 30)
                relay.trouble("d", 1.0)
            self.assertLessEqual(relay.rest("d", 30), relay.LONGEST)
            relay.asks("c")
            relay.refused("c")  # it was full without us: that says nothing about our pace
            self.assertTrue(relay.ready("c"))

    def mind(self, plan: dict[str, list[Any]], patience: float = 0.0, exact: bool = False) -> taskbrain.TaskBrain:
        mind = taskbrain.TaskBrain(NVIDIA[0], True, "test-key", "nvidia", exact=exact)
        mind.patience, mind.told_busy = patience, self.told.append

        def post(body: Any, stop: Any, _: float) -> Any:
            model = body["model"]
            self.asked.append(model)
            answers = plan[model]
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
            if isinstance(answer, float):  # it lets us wait so long, and then it is good
                ends = time.monotonic() + answer
                while time.monotonic() < ends:
                    if stop():
                        raise GroqError("Cancelled")
                    time.sleep(0.01)
                return good("late")
            return answer

        mind._post = post  # type: ignore[method-assign, assignment]
        return mind

    def ask(self, mind: taskbrain.TaskBrain) -> str:
        return str(mind.decide(ASKED, FORM, lambda: False)["answer"])

    def test_the_next_model_answers_the_same_question(self) -> None:
        for trouble in ((429, "Too Many Requests", 0.0), (503, "", 0.0), (0, "TimeoutError", 0.0), (404, "", 0.0), (0, "ConnectionResetError", 0.0)):
            with self.subTest(trouble):
                relay.clear()
                self.asked.clear()
                self.assertEqual("L5", self.ask(self.mind({m: [trouble] if m == NVIDIA[0] else [good()] for m in NVIDIA})))
                self.assertEqual(list(NVIDIA[:2]), self.asked)

    def test_it_comes_back_to_the_first_one(self) -> None:
        mind = self.mind({m: [(429, "", 0.0), good()] if m == NVIDIA[0] else [good()] for m in NVIDIA})
        self.ask(mind)
        time.sleep(0.05)
        self.ask(mind)
        self.assertEqual([NVIDIA[0], NVIDIA[1], NVIDIA[0]], self.asked)
        self.assertEqual(NVIDIA[0], mind.last)

    def test_a_slow_one_does_not_hold_up_the_work(self) -> None:
        began = time.monotonic()
        self.assertEqual("L5", self.ask(self.mind({m: [5.0] if m == NVIDIA[0] else [good()] for m in NVIDIA})))
        self.assertLess(time.monotonic() - began, 2)

    def test_all_are_full_for_a_while(self) -> None:
        full = (429, "Too Many Requests", 0.0)
        mind = self.mind({m: [full] * 6 + [good()] for m in NVIDIA}, patience=20)
        self.assertEqual("L5", self.ask(mind))
        self.assertGreater(mind.lost, 0)  # the task does not pay for that
        with self.assertRaisesRegex(GroqError, "too many requests"):  # without patience, for a short talk
            relay.clear()
            self.ask(self.mind({m: [full] for m in NVIDIA}))

    def test_the_internet_is_gone_for_a_while(self) -> None:
        with mock.patch.object(taskbrain.TaskBrain, "_rest", lambda *_: None):
            mind = self.mind({m: [(0, "URLError", 0.0)] for m in NVIDIA}, patience=20)
            back = iter([(0, "URLError", 0.0)] * 6 + [good()])
            mind._post = lambda *_: next(back)  # type: ignore[method-assign, assignment]
            self.assertEqual("L5", self.ask(mind))
            self.assertIn("go on by myself as soon as the internet is back", " ".join(self.told))
            self.assertTrue(all(relay.ready(f"{mind._base} {m}") for m in NVIDIA))  # that was no fault of the models
            with self.assertRaisesRegex(GroqError, "Is this laptop online"):
                self.ask(self.mind({m: [(0, "URLError", 0.0)] for m in NVIDIA}))

    def test_a_model_the_user_chose_is_never_replaced(self) -> None:
        mind = self.mind({m: [(429, "", 0.0)] * 5 + [good()] if m == NVIDIA[0] else [good("other")] for m in NVIDIA}, patience=5, exact=True)
        self.assertEqual("L5", self.ask(mind))
        self.assertEqual({NVIDIA[0]}, set(self.asked))

    def test_stop_ends_the_waiting_at_once(self) -> None:
        stop = threading.Event()
        threading.Timer(0.3, stop.set).start()
        began = time.monotonic()
        with self.assertRaisesRegex(GroqError, "Cancelled"):
            self.mind({m: [(429, "", 30.0)] for m in NVIDIA}, patience=600).decide(ASKED, FORM, stop.is_set)
        self.assertLess(time.monotonic() - began, 2)

    def test_a_key_that_is_wrong_is_no_reason_to_wait(self) -> None:
        for status in (401, 403):
            taskbrain._refused.clear()
            with self.assertRaisesRegex(GroqError, "does not accept your API key"):
                self.ask(self.mind({m: [(status, "", 0.0)] for m in NVIDIA}, patience=600))
        taskbrain._refused.clear()
        taskbrain._works.add(providers.PROVIDERS["nvidia"].base)  # the key works, but not for this one model
        self.assertEqual("L5", self.ask(self.mind({m: [(403, "", 0.0)] if m == NVIDIA[0] else [good()] for m in NVIDIA})))

    def test_answers_that_cannot_be_used_go_to_another_model(self) -> None:
        nonsense = (200, {"choices": [{"message": {"content": "I think so!"}}]}, 0.0)
        self.assertEqual("L5", self.ask(self.mind({m: [nonsense] if m == NVIDIA[0] else [good()] for m in NVIDIA})))
        self.assertEqual(list(NVIDIA[:2]), self.asked)


class Remembering(unittest.TestCase):
    def test_an_online_ai_gets_every_step_and_fact(self) -> None:
        history = [f"clicked “Row {i}” -> new on the screen: a long text" for i in range(60)]
        shown = tasker._numbered(history, kept=24)
        self.assertTrue(all(f"“Row {i}”" in shown for i in range(60)))
        self.assertLess(len(shown), 9000)
        self.assertNotIn("“Row 3”", tasker._numbered(history, kept=14))  # the laptop has no room for that
        noted = tasker._noted([f"fact {i}." for i in range(80)], 30)
        self.assertTrue(all(f"fact {i}." in noted for i in range(80)))

    def test_it_is_kept_and_goes_away(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path, keep = Path(folder) / "unfinished.json", [True]
            now = unfinished.Unfinished(path, lambda: keep[0])
            now.write(unfinished.Work("write to Maple Leaf", ["opened the chat"], ["Maple is away"], ["opened the chat"], about="click “Send”", commits=True))
            later = unfinished.Unfinished(path, lambda: keep[0])
            work = later.fell()
            assert work is not None
            self.assertEqual(("write to Maple Leaf", ["Maple is away"], True), (work.task, work.notes, work.commits))
            self.assertIn("click “Send” was just being done: it may be done or not", work.told()[-1])
            later.rest()
            self.assertIsNone(unfinished.Unfinished(path, lambda: True).fell())  # that was no crash
            self.assertIsNotNone(unfinished.Unfinished(path, lambda: True).work)
            keep[0] = False  # remembering is switched off
            self.assertIsNone(unfinished.Unfinished(path, lambda: False).work)
            self.assertFalse(path.exists())
            for broken in ("", "{", '{"task": 5}', '{"task": "x", "history": [1]}', "[]"):
                path.write_text(broken, encoding="utf-8")
                self.assertIsNone(unfinished.Unfinished(path, lambda: True).work, broken)
            now.done()
            self.assertFalse(path.exists())


class Titles(unittest.TestCase):
    def test_a_name_alone_is_no_title(self) -> None:
        from skyagent.proof import whole_title
        said = "put lunch with Maple Leaf into my calendar on Monday at 1 pm"
        self.assertEqual("Lunch with Maple Leaf", whole_title(said, "Title", "Maple Leaf"))
        for task, box, text in ((said, "Title", "Lunch with Maple Leaf"), (said, "Guests", "Maple Leaf"), (said, "Title", "Lunch"), ("fill it with Maple Leaf", "Title", "Maple Leaf"),
                                ("search for Maple Leaf", "What", "Maple Leaf")):  # fmt: skip
            self.assertEqual("", whole_title(task, box, text), (task, box, text))


class Days(unittest.TestCase):
    def test_another_day_stands_in_the_box(self) -> None:
        from datetime import date

        from skyagent.proof import wrong_day
        said, today = "reserve a table for 4 people on 26 December at 7:30 pm", date(2026, 12, 20)
        for value, wrong in (("7:30 pm", True), ("19:30", True), ("25 December 2026", True), ("26 December 2026", False), ("Dec 26", False), ("26/12/2026", False), ("", False)):
            self.assertEqual(wrong, bool(wrong_day(said, [("People", "4"), ("Date", value)], today)), value)
        for task, boxes in ((said, [("Date of birth", "1 May 2000")]), (said, [("Date", "25 December"), ("Date", "28 December")]), (said + " or 27 December", [("Date", "27 December")]),
                            ("a bus on 26 December and back on 28 December", [("Date", "28 December")]), ("find a table", [("Date", "25 December")]),
                            ("a table on 26 December, and if that is full the day later", [("Date", "27 December")])):  # fmt: skip
            self.assertEqual("", wrong_day(task, boxes, today), (task, boxes))


class GoingOn(unittest.TestCase):
    """A task that was cut off is taken up again, by a new agent that knows only what lies on the disk."""

    setUp = test_v15.LongerTasks.setUp
    patches = base.AgentLoopTests.setUp
    page, click, write = test_v15.LongerTasks.page, test_v15.LongerTasks.click, test_v15.LongerTasks.write
    CINEMA = test_v15.LongerTasks.CINEMA

    def agent(self, path: Path) -> Any:
        self.host = base.FakeHost(False)
        self.host.ask = lambda _: None  # type: ignore[method-assign]
        agent = agent_module.Agent(Settings(), self.host)
        agent.unfinished = unfinished.Unfinished(path, lambda: True)
        return agent

    def run_with(self, agent: Any, said: str, *answers: Any) -> Any:
        self.ai = test_v15.MadeUpAI(*answers)
        with mock.patch.object(taskbrain, "choose", return_value=self.ai):
            return agent.run(said, Control())

    def test_continue_does_only_what_is_missing(self) -> None:
        def gone(_: str) -> Any:
            raise GroqError("The online task AI does not answer now.")

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(product, "ONLINE_AI", False):
            path = Path(folder) / "unfinished.json"
            result = self.run_with(self.agent(path), self.CINEMA, step("click", 1), gone)
            self.assertFalse(result.success)
            self.assertIn("say “continue”", result.summary)
            again = self.agent(path)
            result = self.run_with(again, "continue", step("click", 2), step("finished", text="Two seats at 6 pm."), WHOLE)
            self.assertTrue(result.success, result)
            self.assertEqual(["6:00 PM", "2 seats"], self.clicked)  # the first step was not done a second time
            self.assertIn("6:00 PM", self.ai.steps[0].partition("the work stopped here")[0])
            self.assertIn(self.CINEMA, self.ai.steps[0])
            self.assertFalse(path.exists())

    def test_the_program_falls_in_the_middle_of_a_click(self) -> None:
        class Fall(BaseException):
            pass

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(product, "ONLINE_AI", False):
            path, seen = Path(folder) / "unfinished.json", []

            def falls(_: str) -> None:
                seen.append(path.read_text(encoding="utf-8"))
                raise Fall

            self.on_click = falls
            with self.assertRaises(Fall):
                self.run_with(self.agent(path), self.CINEMA, step("click", 1))
            path.write_text(seen[0], encoding="utf-8")  # as it was at that moment: nothing tidied up after the fall
            work = self.agent(path).unfinished.fell()
            assert work is not None
            self.assertEqual("click “6:00 PM”", work.about)
            self.assertIn("it may be done or not", work.told()[-1])

    def test_a_quiz_or_a_thing_that_is_made_is_said_again_as_a_whole(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "unfinished.json"
            agent = self.agent(path)
            agent._remember_whole("answer all the questions of this practice quiz")
            again = self.agent(path)
            self.assertEqual("answer all the questions of this practice quiz", again._belongs("continue"))
            self.assertIsNone(again._takes_up)  # there are no steps to go on from
            beside = self.agent(path)
            beside._beside = True
            beside._remember_whole("something beside")
            self.assertEqual("answer all the questions of this practice quiz", beside.unfinished.work.task)

    def test_after_a_restart_it_goes_on_unless_something_may_have_been_sent(self) -> None:
        for again, commits, tries, goes in ((True, False, 0, True), (True, True, 0, False), (True, False, 2, False), (False, False, 0, False)):
            with self.subTest(again=again, commits=commits, tries=tries), tempfile.TemporaryDirectory() as folder:
                left = unfinished.Unfinished(Path(folder) / "unfinished.json", lambda: True)
                left.write(unfinished.Work("write to Maple Leaf", steps=["opened the chat"], about="click “Send”", commits=commits, tries=tries))
                app = mock.Mock(again=again, open_jobs=[], era=1)
                app.agent.unfinished = left
                ui.App._take_up(app)
                self.assertEqual(goes, app.add_job.called)
                told = app.write.call_args[0][0]
                self.assertIn("write to Maple Leaf", told)
                self.assertEqual(commits, "Please look whether it is done" in told)


if __name__ == "__main__":
    unittest.main()
