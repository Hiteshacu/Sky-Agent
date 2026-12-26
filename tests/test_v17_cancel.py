"""What the PC plays is taken out of the microphone, and the user's voice stays as it is."""

from __future__ import annotations

import copy
import random
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from array import array
from collections import deque

import numpy as np

import tests  # noqa: F401
from skyagent import cancel, echo, played, voice
from skyagent.voice import BLOCK

RATE = cancel.RATE


def rms(x: np.ndarray) -> float:
    return float(np.sqrt((x**2).mean()) + 1e-12)


def sounds(seconds: int, seed: int) -> np.ndarray:
    """Something like speech: noise that comes and goes."""
    chance = np.random.default_rng(seed)
    noise = np.convolve(chance.standard_normal(seconds * RATE), np.ones(4) / 2, "same")
    return noise * np.repeat(chance.uniform(0.1, 1.0, seconds * 5), RATE // 5) * 0.1


def through(out: np.ndarray, late: int = 1600) -> np.ndarray:
    room = np.random.default_rng(9).standard_normal(1600) * np.exp(-np.arange(1600) / 300) * 0.1
    return np.concatenate([np.zeros(late), np.convolve(out, room)])[: len(out)]


def whole(x: np.ndarray) -> array[int]:
    return array("h", np.clip(x * 32768, -32768, 32767).astype(np.int16).tobytes())


def twin(one: cancel.Canceller) -> cancel.Canceller:
    other = copy.copy(one)
    for name, value in vars(one).items():
        if isinstance(value, np.ndarray):
            setattr(other, name, value.copy())
    return other


class Machine:
    """The two sound streams as Windows gives them, as measured: what plays comes in pieces of 10 ms, 10 to 18 ms late and now and then 33,
    with a time that is up to 3 ms wrong, and not at all when nothing has played for a second; a block of the microphone comes 15 to 27 ms late."""

    def __init__(self, drift: float = 0.0, seed: int = 1, known: cancel.Canceller | None = None) -> None:
        self.quiet = 0
        self.clock, self.drift, self.chance = 0.0, drift, random.Random(seed)
        self.tape = cancel.Tape()
        self.cleaner = cancel.Cleaner(self.tape, lambda: self.clock, self.sleep, known)
        self.rest, self.played, self.coming = np.zeros(0), 0, deque[tuple[float, float, np.ndarray]]()

    def sleep(self, seconds: float) -> None:
        self.clock += seconds
        while self.coming and self.coming[0][0] <= self.clock:
            _, when, piece = self.coming.popleft()
            self.tape.put(piece, when)

    def play(self, sound: np.ndarray) -> None:
        """More of what the loudspeaker plays, at its own clock."""
        self.rest = np.concatenate([self.rest, sound])
        while len(self.rest) >= 160:
            piece, self.rest = self.rest[:160], self.rest[160:]
            when = 50 + self.played / RATE / (1 + self.drift)
            self.played += 160
            self.quiet = 0 if piece.any() else self.quiet + 1
            if self.quiet < 100:  # a program keeps its stream open in a pause, and closes it later
                late = 0.033 if self.chance.random() < 0.01 else self.chance.uniform(0.010, 0.018)
                comes = max(when + 0.010 + late, self.coming[-1][0] if self.coming else 0.0)
                self.coming.append((comes, when + max(-0.003, min(0.003, self.chance.gauss(0, 0.0006))), piece))

    def hear(self, block: array, n: int) -> tuple[array, float] | None:
        arrived = 50 + (n + 1) * BLOCK / RATE + 0.015 + self.chance.choice([0.0, 0.0, 0.002, 0.004, 0.012])
        self.sleep(max(0.0, arrived - self.clock))
        return self.cleaner.block(block, arrived)


class Cancelling(unittest.TestCase):
    def run_through(self, mic: np.ndarray, far: np.ndarray, drift: float = 0.0, known: cancel.Canceller | None = None, seed: int = 1) -> tuple[np.ndarray, cancel.Cleaner]:
        machine, got = Machine(drift, seed, known), []
        machine.play(far)
        for n in range(len(mic) // BLOCK):
            took = machine.hear(whole(mic[n * BLOCK : (n + 1) * BLOCK]), n)
            got.append(np.frombuffer(took[0] if took else whole(mic[n * BLOCK : (n + 1) * BLOCK]), np.int16) / 32768)
        return np.concatenate(got), machine.cleaner

    def test_an_echo_without_any_way_through_a_room(self) -> None:
        """A virtual cable, a headset with a loose ear piece: the microphone has it at once, before the tape has it."""
        far = sounds(12, 1)
        got, _ = self.run_through(far * 0.3, far)
        self.assertLess(rms(got[6 * RATE :]), 0.1 * rms(far[6 * RATE :] * 0.3))

    def test_it_learns_within_a_few_seconds(self) -> None:
        """The first command after the first start was lost: after 20 seconds much of the echo was still there. The place of the echo is found first."""
        far = sounds(6, 1)
        for late in (0, 330, 1600, 3000):
            echo = through(far, late)
            got, cleaner = self.run_through(echo, far)
            self.assertIsNotNone(cleaner.canceller.late)
            self.assertLess(rms(got[3 * RATE : 5 * RATE]), 0.1 * rms(echo[3 * RATE : 5 * RATE]), str(late))

    def test_what_was_heard_before_the_place_was_known_is_cleaned_once_more(self) -> None:
        """On real Windows the echo comes 20 to 30 ms later from about the third second on, and a second went by until that was noticed."""
        far, user, at, late = sounds(6, 1), sounds(6, 9) * 0.3, int(2.3 * RATE), 484
        for voice_ in (np.zeros(len(far)), user):
            echo = through(far)
            mic = np.concatenate([echo[:at], np.zeros(late), echo[at:]])[: len(far)] + voice_
            machine, got, first = Machine(), [], []
            machine.play(far)
            for n in range(len(mic) // BLOCK):
                took = machine.hear(whole(mic[n * BLOCK : (n + 1) * BLOCK]), n)
                mended = machine.cleaner.mended
                if mended:
                    self.assertLessEqual(len(mended), len(got))
                    got[-len(mended) :] = [np.frombuffer(block, np.int16) / 32768 for block, _ in mended]
                got.append(np.frombuffer(took[0], np.int16) / 32768 if took else mic[n * BLOCK : (n + 1) * BLOCK])
                first.append(got[-1])
            span = slice(at + late, at + late + RATE // 2)
            left, before = (rms((np.concatenate(one) - voice_[: len(got) * BLOCK])[span]) for one in (got, first))
            self.assertLess(left, 0.35 * before)
            self.assertLess(left, 0.2 * rms(echo[span]))

    def test_no_loss_is_looked_for_before_the_place_is_known(self) -> None:
        """On a real Windows the reader jumped by 30 ms in the third second, though nothing was lost: it compared with what was learnt too early."""
        known: list[bool] = []
        place = cancel.Cleaner._place

        def seen(one: cancel.Cleaner, way: object = None, better: float = -1.0) -> float | None:
            known.append(one.canceller.late is not None and one.canceller.steps >= one.canceller.sure_from and one._sure[0][2] >= one.canceller.sure_from)
            return place(one, way, better)

        far = sounds(6, 1)
        with mock.patch.object(cancel.Cleaner, "_place", seen):
            self.run_through(through(far), far)
        self.assertTrue(known and all(known), known)

    def test_with_headphones_no_place_is_believed(self) -> None:
        for seed in range(3):
            far, user = sounds(8, 40 + seed), sounds(8, 50 + seed) * 0.5
            _, cleaner = self.run_through(user, far)
            self.assertIsNone(cleaner.canceller.late)

    def test_the_echo_goes_and_the_voice_stays(self) -> None:
        far, user = sounds(12, 1), sounds(12, 2) * 0.3
        user[: 6 * RATE] = 0
        echo = through(far)
        got, _ = self.run_through(echo + user, far)
        self.assertLess(rms(got[4 * RATE : 6 * RATE]), 0.1 * rms(echo[4 * RATE : 6 * RATE]))
        self.assertLess(rms((got - user[: len(got)])[7 * RATE :]), 0.4 * rms(user[7 * RATE :]))

    def test_a_microphone_that_is_quite_silent_in_every_pause(self) -> None:
        """A virtual cable, or a noise gate: not even hiss between the words."""
        far = sounds(16, 1)
        for start in range(3, 16, 2):
            far[start * RATE : start * RATE + RATE // 2] = 0
        echo = np.concatenate([np.zeros(762), far * 0.68])[: len(far)]
        got, _ = self.run_through(echo, far)
        self.assertLess(rms(got[8 * RATE :]), 0.1 * rms(echo[8 * RATE :]))

    def test_two_clocks(self) -> None:
        slow = sounds(20, 3)
        echo = through(slow)
        n = int(len(slow) * 1.0001) - 40  # the loudspeaker's clock counts 100 millionths more
        pad = np.concatenate([np.zeros(32), slow, np.zeros(32)])
        far = np.concatenate([cancel.between(np, pad, 32 + np.arange(i, min(i + 4000, n)) / 1.0001) for i in range(0, n, 4000)])
        got, cleaner = self.run_through(echo[: 19 * RATE], far, 1e-4)
        self.assertAlmostEqual(cleaner.canceller.apart * 1e6, 100, delta=25)
        self.assertLess(rms(got[-3 * RATE :]), 0.2 * rms(echo[16 * RATE : 19 * RATE]))

    def test_what_was_learnt_is_there_the_next_time(self) -> None:
        """The microphone was off. Now music plays already, and the microphone's delay is another one."""
        far = sounds(20, 1)
        _, cleaner = self.run_through(through(far), far)
        for late, seed in ((1600, 2), (1130, 3), (2130, 4)):
            known = twin(cleaner.canceller)
            far = sounds(8, 10 + seed)
            echo = through(far, late)
            got, again = self.run_through(echo[2 * RATE :], far[2 * RATE :], known=known, seed=seed)
            self.assertIs(again.canceller, known)
            left = rms(got[int(1.5 * RATE) : 4 * RATE]) / rms(echo[int(3.5 * RATE) : 6 * RATE])
            self.assertLess(left, 0.1, f"{late}")

    def test_a_piece_of_the_microphone_was_lost(self) -> None:
        """As seen on a real Windows: 29 ms were gone after 10 seconds. Without looking for the place it took half a minute."""
        far = sounds(17, 1)
        echo = through(far, 2400)
        for lost in (466, 1200):
            mic = np.concatenate([echo[: 10 * RATE], echo[10 * RATE + lost :]])
            got, cleaner = self.run_through(mic, far)
            self.assertFalse(cleaner._again)
            self.assertLess(rms(got[14 * RATE : 16 * RATE]), 0.1 * rms(mic[14 * RATE : 16 * RATE]), str(lost))

    def test_a_loud_user_does_not_make_it_look_for_another_place(self) -> None:
        far, user = sounds(20, 1), sounds(20, 2)
        user[: 8 * RATE] = 0
        echo = through(far)
        looked = mock.Mock()
        with mock.patch.object(cancel.Cleaner, "_move", looked):
            self.run_through(echo + user * 4 * rms(echo) / rms(user[8 * RATE :]), far)
        looked.assert_not_called()

    def test_it_is_kept_until_the_next_start(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file, one, two = Path(folder) / "room.npz", cancel.Canceller(), cancel.Canceller()
            one.save(file)
            self.assertFalse(file.exists(), "nothing was learnt yet")
            two.load(file)
            self.assertFalse(two.again())
            one.way[0, 5], one.apart, one.steps = 0.5 + 0.2j, 1e-5, cancel.LEARNT
            one.save(file)
            two.load(file)
            self.assertTrue(two.again())
            self.assertEqual((two.way[0, 5], two.apart), (0.5 + 0.2j, 1e-5))
            for broken in (b"", b"PK\x03\x04 broken", file.read_bytes()[:300]):
                file.write_bytes(broken)
                three = cancel.Canceller()
                three.load(file)
                self.assertFalse(three.again())

    def test_another_loudspeaker_is_learnt_anew(self) -> None:
        far = sounds(12, 1)
        _, cleaner = self.run_through(through(far), far)
        far = sounds(16, 21)
        other = np.random.default_rng(77).standard_normal(2400) * np.exp(-np.arange(2400) / 500) * 0.08
        echo = np.concatenate([np.zeros(900), np.convolve(far, other)])[: len(far)]
        got, _ = self.run_through(echo, far, known=cleaner.canceller)
        self.assertLess(rms(got[11 * RATE :]), 0.15 * rms(echo[11 * RATE : len(got)]))
        user = sounds(12, 23) * 0.3  # headphones now: nothing is taken off the user
        got, _ = self.run_through(user, far[: 12 * RATE], known=cleaner.canceller)
        self.assertLess(rms((got - user[: len(got)])[6 * RATE :]), 0.25 * rms(user[6 * RATE :]))

    def test_with_headphones_nothing_is_changed(self) -> None:
        far, user = sounds(8, 4), sounds(8, 5) * 0.3
        got, _ = self.run_through(user, far)
        self.assertLess(rms((got - user[: len(got)])[2 * RATE :]), 0.25 * rms(user[2 * RATE :]))

    def test_silence_costs_nothing(self) -> None:
        quiet = np.zeros(3 * RATE)
        user = sounds(3, 6)
        got, cleaner = self.run_through(user, quiet)
        self.assertLess(cleaner.canceller.steps, 60)
        self.assertLess(rms((got - user[: len(got)])[2 * RATE :]), 1e-4)


class Tapes(unittest.TestCase):
    def test_a_pause_is_silence_on_the_tape(self) -> None:
        tape = cancel.Tape()
        tape.put(np.ones(1600), 10.0)
        tape.put(np.ones(1600), 10.5)
        self.assertEqual(tape.end, 1600 + 6400 + 1600)
        self.assertAlmostEqual(tape.place(10.5), 8000, delta=1)

    def test_it_never_grows_without_end(self) -> None:
        tape = cancel.Tape()
        for i in range(400):
            tape.put(np.ones(1600), 10 + i / 10)
        self.assertLessEqual(len(tape.sound), 2 * cancel.LONG)
        self.assertEqual(tape.end, 400 * 1600)

    def test_what_is_not_there_is_silence(self) -> None:
        tape = cancel.Tape()
        tape.at = 5.0
        self.assertFalse(tape.take(800).any())


class Conversion(unittest.TestCase):
    def test_any_loudspeaker(self) -> None:
        for rate, channels, bits, is_float in ((48000, 2, 32, True), (44100, 2, 16, False), (96000, 6, 32, True), (16000, 1, 16, False)):
            tone = np.sin(2 * np.pi * 500 * np.arange(rate) / rate) * 0.5
            many = np.repeat(tone[:, None], channels, 1)
            data = many.astype("<f4") if is_float else (many * 32767).astype("<i2")
            down = played.Down(rate, channels, bits, is_float)
            got = np.concatenate([down(data[i : i + rate // 100].tobytes(), len(data[i : i + rate // 100])) for i in range(0, rate, rate // 100)])
            self.assertAlmostEqual(len(got) / RATE, 1.0, delta=0.01)
            self.assertAlmostEqual(rms(got[2000:-2000]), 0.5 / 2**0.5, delta=0.01)

    def test_an_unknown_kind_of_sound_is_refused(self) -> None:
        self.assertFalse(played.Down(48000, 2, 24, False).possible)


class LessAndLess(unittest.TestCase):
    def test_the_guard_follows_an_echo_that_is_taken_out_better_and_better(self) -> None:
        guard = echo.Echo()
        for level, blocks in ((2000, 200), (300, 60)):
            for _ in range(blocks):
                guard.block(level, 0.2, learn=True)
        self.assertLess(guard.expected, 1.2 * 300)
        for _ in range(echo.WINDOW):
            guard.block(1200, 0.2, learn=False)
        self.assertTrue(guard.maybe)

    def test_what_gets_quieter_with_the_music_is_the_music(self) -> None:
        """What was left of the PC's voice was three times as loud as usual at the start of a sentence, and was taken for the user."""
        for stays, somebody in ((False, False), (True, True)):
            guard = echo.Echo()
            for _ in range(60):
                guard.block(70, 0.7, learn=True)
            for _ in range(echo.WINDOW):
                guard.block(210, 0.7, learn=False)
            guard.test()
            guard.settled()
            self.assertEqual(any([guard.goes_on(210 if stays else 40, 0.7 * 0.18, 0.0) for _ in range(echo.TEST)]), somebody)

    def test_a_quiet_moment_changes_nothing(self) -> None:
        guard = echo.Echo()
        for n in range(260):
            guard.block(2000 if n < 240 else 200, 0.2, learn=True)
        self.assertGreater(guard.expected, 1900)


class ItsOwnVoice(unittest.TestCase):
    def feed(self, user: float) -> int:
        cutter = voice.Segmenter(lambda b: max(b) > 60)
        block = lambda level: array("h", [int(level), -int(level)] * (BLOCK // 2))  # noqa: E731
        started = 0
        for n in range(200):
            mine = 100 * (1 + 0.4 * (n % 3))  # what is left of Sky's own voice
            cutter.feed(block(mine + (user if 120 < n < 160 else 0)), 0.3, True)
            started = max(started, int(cutter.heard))
        return started

    def test_sky_does_not_interrupt_itself_and_the_user_can(self) -> None:
        self.assertEqual(self.feed(0), 0)
        self.assertEqual(self.feed(150), 0)  # not clear enough
        self.assertEqual(self.feed(2000), 1)


if __name__ == "__main__":
    unittest.main()
