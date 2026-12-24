"""What the PC plays is taken out of the microphone, and the user's voice stays as it is."""

from __future__ import annotations

import unittest
from array import array

import numpy as np

import tests  # noqa: F401
from skyagent import cancel, played, voice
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


class Cancelling(unittest.TestCase):
    def run_through(self, mic: np.ndarray, far: np.ndarray, drift: float = 0.0) -> tuple[np.ndarray, cancel.Cleaner]:
        """Pieces of the played sound come first, the microphone's block a little later, as in Windows."""
        now = [0.0]
        tape = cancel.Tape()
        cleaner = cancel.Cleaner(tape, lambda: now[0], lambda s: now.__setitem__(0, now[0] + s))
        got, given = [], 0
        for n in range(len(mic) // BLOCK):
            end = int(((n + 1) * BLOCK + 600) * (1 + drift))
            piece = far[given:end]
            tape.put(piece, 50 + given / RATE / (1 + drift))
            given += len(piece)
            now[0] = 50 + ((n + 1) * BLOCK + 500) / RATE
            took = cleaner.block(whole(mic[n * BLOCK : (n + 1) * BLOCK]), now[0])
            assert took is not None
            got.append(np.frombuffer(took[0], np.int16) / 32768)
        return np.concatenate(got), cleaner

    def test_the_echo_goes_and_the_voice_stays(self) -> None:
        far, user = sounds(12, 1), sounds(12, 2) * 0.3
        user[: 6 * RATE] = 0
        echo = through(far)
        got, _ = self.run_through(echo + user, far)
        self.assertLess(rms(got[4 * RATE : 6 * RATE]), 0.1 * rms(echo[4 * RATE : 6 * RATE]))
        self.assertLess(rms((got - user[: len(got)])[7 * RATE :]), 0.4 * rms(user[7 * RATE :]))

    def test_two_clocks(self) -> None:
        slow = sounds(20, 3)
        echo = through(slow)
        n = int(len(slow) * 1.0001) - 40  # the loudspeaker's clock counts 100 millionths more
        pad = np.concatenate([np.zeros(32), slow, np.zeros(32)])
        far = np.concatenate([cancel.between(np, pad, 32 + np.arange(i, min(i + 4000, n)) / 1.0001) for i in range(0, n, 4000)])
        got, cleaner = self.run_through(echo[: 19 * RATE], far, 1e-4)
        self.assertAlmostEqual(cleaner.canceller.apart * 1e6, 100, delta=25)
        self.assertLess(rms(got[-3 * RATE :]), 0.2 * rms(echo[16 * RATE : 19 * RATE]))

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
