"""Several things at once: the long task waits at a safe place, the errand is done, and it goes on."""

from __future__ import annotations

import contextlib
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import tests  # noqa: F401
from skyagent import agent as agent_module
from skyagent import apps, modes, together
from skyagent.agent import RunResult
from skyagent.config import Settings
from skyagent.inputs import Control, Interrupted, Stopped
from tests.test_offline import FakeHost


def until(test: Any, seconds: float = 5.0) -> bool:
    ends = time.monotonic() + seconds
    while not test():
        if time.monotonic() > ends:
            return False
        time.sleep(0.01)
    return True


class Holding(unittest.TestCase):
    def run_beside(self, work: Any) -> threading.Thread:
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return thread

    def test_it_waits_and_goes_back_to_its_window(self) -> None:
        control, seen = Control(), []
        control.on_resume = lambda: seen.append("back")
        going = threading.Event()

        def long() -> None:
            going.set()
            while not seen:
                control.checkpoint()

        thread = self.run_beside(long)
        self.assertTrue(going.wait(2))
        control.hold()
        self.assertTrue(until(lambda: control.at_rest))
        time.sleep(0.1)
        self.assertEqual(seen, [])
        control.release()
        thread.join(3)
        self.assertEqual((seen, control.at_rest), (["back"], False))
        self.assertGreater(control.waited, 0.05)

    def test_never_in_the_middle_of_a_word(self) -> None:
        control = Control()
        with control.whole():
            control.hold()
            control.checkpoint()  # goes on
            self.assertFalse(control.at_rest)
        thread = self.run_beside(control.checkpoint)
        self.assertTrue(until(lambda: control.at_rest))
        control.release()
        thread.join(2)
        self.assertFalse(thread.is_alive())

    def test_the_user_in_the_middle_of_a_word_still_counts(self) -> None:
        control = Control()
        control.pause(by_user=True)
        threading.Timer(0.15, control.resume).start()
        with self.assertRaises(Interrupted), control.whole():
            control.checkpoint()

    def test_while_it_thinks_an_errand_can_be_done(self) -> None:
        control, seen = Control(), []
        control.on_resume = lambda: seen.append("back")
        with control.thinking():
            self.assertTrue(control.at_rest)
            control.hold()
            control.release()  # done before the AI has answered
        self.assertEqual((seen, control.at_rest), (["back"], False))

    def test_stop_ends_the_waiting(self) -> None:
        control, ended = Control(), []
        control.hold()

        def long() -> None:
            try:
                control.checkpoint()
            except Stopped:
                ended.append(1)

        thread = self.run_beside(long)
        self.assertTrue(until(lambda: control.at_rest))
        control.stop()
        thread.join(2)
        self.assertEqual(ended, [1])


class Kinds(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = agent_module.Agent(Settings(mode=modes.DRIVE), FakeHost(True))

    def test_what_can_be_done_beside(self) -> None:
        for words, want in (
            ("play some relaxing music", "errand"), ("open the calculator", "errand"), ("open YouTube", "errand"), ("search the web for mango recipes", "errand"), ("open Notepad and type hello", "errand"),
            ("sort my Downloads folder by type", "desk"), ("make a presentation about solar energy with 5 slides", "desk"), ("find my resume", "desk"),
            ("close Notepad", ""), ("scroll down", ""), ("send Maple a message saying hello", ""), ("book a bus from Udupi to Bangalore", ""), ("open the first result", ""), ("open Fluxcapacitor", ""),
            ("make a table of the prices on this page", ""), ("type hello", ""),
        ):  # fmt: skip
            self.assertEqual(together.kind(self.agent, words), want, words)
        self.assertEqual(together.kind(self.agent, "open YouTube", modes.GUIDE), "")

    def test_the_second_pair_of_hands_shares_the_memory_and_nothing_of_the_task(self) -> None:
        self.agent._expected, self.agent._request = 77, "book a bus"
        other = together.twin(self.agent, FakeHost(True), apart=True)
        self.assertEqual((other._expected, other._apart, other._beside), (0, True, True))
        self.assertIs(other.mind, self.agent.mind)
        other.results["R1"] = "x"
        other._made = Path("sales.xlsx")
        self.assertEqual((self.agent.results, self.agent._apart, self.agent._expected), ({}, False, 77))
        together.adopt(self.agent, other)
        self.assertEqual((self.agent.results, self.agent._made), ({"R1": "x"}, Path("sales.xlsx")))


class AtOnce(unittest.TestCase):
    """A long task counts its steps in a thread, as the worker of the app does."""

    def setUp(self) -> None:
        self.agent = agent_module.Agent(Settings(mode=modes.DRIVE), FakeHost(True))
        self.main: Control | None = Control()
        self.steps, self.on = 0, True
        self.done: list[tuple[str, str]] = []
        self.queued: list[str] = []
        self.both = together.Together(lambda: self.agent, lambda: self.main, lambda side: FakeHost(True), lambda side, result: self.done.append((side.words, result.summary)), lambda words, spoken: self.queued.append(words))

    def long_task(self) -> threading.Thread:
        def work() -> None:
            control = self.main
            assert control is not None
            with contextlib.suppress(Stopped):
                while self.on:
                    control.checkpoint()
                    self.steps += 1
                    time.sleep(0.005)

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        self.addCleanup(setattr, self, "on", False)
        self.assertTrue(until(lambda: self.steps > 2))
        return thread

    def test_music_in_the_middle_of_a_long_task(self) -> None:
        self.long_task()
        during: list[int] = []

        def run(agent: Any, words: str, control: Control, plan: Any, spoken: bool) -> RunResult:
            began = self.steps
            time.sleep(0.15)
            during.append(self.steps - began)
            agent._opened = 5
            return RunResult(f"did {words}", True)

        with mock.patch.object(agent_module.Agent, "run", run), mock.patch.object(together.winapi, "window_open", return_value=True), mock.patch.object(together.winapi, "focus_window") as focus:
            self.assertIsNotNone(self.both.take("play some relaxing music"))
            self.assertTrue(until(lambda: self.done))
            before = self.steps
            self.assertTrue(until(lambda: self.steps > before + 3))  # and the long task goes on
            side = self.both.take("type hello")  # still meant for the window of the errand
            assert side is not None
            self.assertEqual((side.kind, side.window), ("errand", 5))
            self.assertTrue(until(lambda: len(self.done) == 2))
            focus.assert_called_with(5, timeout=1.5)
        self.assertEqual(during, [0, 0])  # not one step of the long task while the errand had the screen
        self.assertEqual(self.done[0], ("play some relaxing music", "did play some relaxing music"))

    def test_two_errands_never_have_the_screen_together(self) -> None:
        self.long_task()
        now, most = [0], [0]

        def run(*_: Any) -> RunResult:
            now[0] += 1
            most[0] = max(most[0], now[0])
            time.sleep(0.05)
            now[0] -= 1
            return RunResult("ok", True)

        with mock.patch.object(agent_module.Agent, "run", run):
            for words in ("open YouTube", "open the calculator", "open Gmail"):
                self.assertIsNotNone(self.both.take(words), words)
            self.assertTrue(until(lambda: len(self.done) == 3))
        self.assertEqual(most[0], 1)

    def test_files_are_sorted_while_the_long_task_goes_on(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder) / "Downloads"
            place.mkdir()
            for name in ("a.pdf", "b.jpg"):
                (place / name).write_text(name)
            self.long_task()
            with mock.patch.object(agent_module.files, "folder", return_value=place), mock.patch.object(apps, "open_file", return_value=0), mock.patch.object(together.product, "data_dir", return_value=Path(folder)), mock.patch.object(agent_module.inputs, "release_modifiers") as release:
                before = self.steps
                self.assertEqual(getattr(self.both.take("sort my Downloads folder by type"), "kind", ""), "desk")
                self.assertTrue(until(lambda: self.done))
                self.assertTrue(until(lambda: self.steps > before + 3))
                release.assert_not_called()  # the long task may be holding Ctrl
            self.assertIn("2 files are moved", self.done[0][1])
            self.assertEqual((sorted(p.parent.name for p in place.rglob("*.*") if p.is_file()), self.both.sides), (["PDF", "Pictures"], []))

    def test_a_long_task_that_comes_to_no_safe_place(self) -> None:
        with mock.patch.object(together, "PATIENCE", 0.1), mock.patch.object(agent_module.Agent, "run") as run:
            self.both.take("open YouTube")
            self.assertTrue(until(lambda: self.queued))
            run.assert_not_called()
        self.assertEqual((self.queued, self.done), (["open YouTube"], []))
        assert self.main is not None
        self.main.checkpoint()  # it is not held any more

    def test_a_question_to_the_user_does_not_hold_it_up(self) -> None:
        self.both.asks = lambda control: control is self.main
        with mock.patch.object(agent_module.Agent, "run", return_value=RunResult("opened", True)):
            self.both.take("open YouTube")
            self.assertTrue(until(lambda: self.done))

    def test_a_task_that_begins_during_an_errand_waits(self) -> None:
        self.long_task()
        going, leave = threading.Event(), threading.Event()

        def run(*_: Any) -> RunResult:
            going.set()
            leave.wait(3)
            return RunResult("ok", True)

        with mock.patch.object(agent_module.Agent, "run", run):
            self.both.take("open YouTube")
            self.assertTrue(going.wait(3))
            new = Control()
            self.both.entering(new)
            thread = threading.Thread(target=new.checkpoint, daemon=True)
            thread.start()
            self.assertTrue(until(lambda: new.at_rest))
            leave.set()
            thread.join(3)
            self.assertFalse(thread.is_alive())

    def test_what_belongs_to_work_beside(self) -> None:
        side = together.Side("make a website for a bakery", "desk", making=True)
        self.both.sides.append(side)
        self.assertIs(self.both.belongs("make the title bigger"), side)
        self.assertEqual(side.control.take_messages(), ["make the title bigger"])
        self.assertIs(self.both.belongs("open it"), side)
        self.assertEqual(side.after, ["open it"])
        for other in ("open YouTube", "scroll down", "what is the time"):
            self.assertIsNone(self.both.belongs(other), other)
        self.assertIn("bakery", self.both.told())

    def test_stop_stops_everything(self) -> None:
        self.long_task()

        def run(agent: Any, words: str, control: Control, *_: Any) -> RunResult:
            with contextlib.suppress(Stopped):
                control.sleep(5)
            return RunResult("Stopped.", False)

        with mock.patch.object(agent_module.Agent, "run", run):
            self.both.take("open YouTube")
            self.assertTrue(until(lambda: self.both.errand))
            self.both.stop()
            self.assertTrue(until(lambda: not self.both.sides, 2))


if __name__ == "__main__":
    unittest.main()
