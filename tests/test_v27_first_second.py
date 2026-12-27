"""The very first second: nothing is known about the room yet, and the first words are still heard rightly."""

from __future__ import annotations

import unittest
from array import array
from unittest import mock

import numpy as np

import tests  # noqa: F401
from skyagent import atonce, cancel, echo, voice, whose
from skyagent.voice import BLOCK
from tests.test_v17_cancel import Machine, rms, sounds, through, whole
from tests.test_v26_whose import blocks, pieces, talk

RATE, LONG = cancel.RATE, 8000


def decibel(before: np.ndarray, after: np.ndarray) -> float:
    return 20 * float(np.log10(rms(before) / rms(after)))


class AtOnce(unittest.TestCase):
    def left(self, way: np.ndarray, far: np.ndarray) -> np.ndarray:
        return np.convolve(far, way)[: len(far)]

    def test_one_second_is_enough_to_clean_that_second(self) -> None:
        for seed in range(3):
            far = sounds(1, seed)
            pc = through(far, 1200)
            way, _ = atonce.way(pc, far, LONG)
            self.assertGreater(decibel(pc, pc - self.left(way, far)), 20, str(seed))

    def test_the_user_may_speak_all_the_time(self) -> None:
        for seed in range(3):
            far, user = sounds(2, seed), sounds(2, 30 + seed)
            pc = through(far, 1200)
            user *= rms(pc) / rms(user)
            way, _ = atonce.way(pc + user, far, LONG)
            self.assertGreater(decibel(pc, pc - self.left(way, far)), 8, str(seed))

    def test_headphones_and_a_room_are_far_apart(self) -> None:
        """There is always a way that fits a little. How far off it may be tells whether it is one."""
        for seed in range(4):
            far, user = sounds(1, seed), sounds(1, 60 + seed)
            for mic, room in ((user, False), (through(far, 900) + 0.5 * user, True)):
                way, doubt = atonce.way(mic, far, LONG)
                self.assertEqual(float((way**2 / doubt).max()) > cancel.TWICE, room, str(seed))

    def test_a_lost_piece_is_found_to_the_sample(self) -> None:
        """Windows loses 20 or 30 ms of the microphone's sound at times. One sample off is enough to clean nothing."""
        far = sounds(3, 5)
        pc = through(far, 1000)
        for at, by in ((RATE, 484), (2 * RATE, -331)):
            other = np.concatenate([np.zeros(max(0, by)), pc[max(0, -by) :], np.zeros(max(0, -by))])[: len(pc)]
            _, got = atonce.moved(np.concatenate([pc[:at], other[at:]]), far, 2000)
            self.assertAlmostEqual(got, by, delta=0.5)
        self.assertEqual(atonce.moved(pc, far, 2000)[1], 0)

    def test_the_moment_of_the_loss(self) -> None:
        before, after = sounds(2, 6), sounds(2, 7)
        at = 17000
        mic = np.concatenate([before[:at], after[at:]])
        self.assertLessEqual(abs(atonce.cut(mic, before, after, 15000) - at), 2 * atonce.FINE)


class FirstSecond(unittest.TestCase):
    def run_through(self, mic: np.ndarray, far: np.ndarray) -> tuple[np.ndarray, cancel.Cleaner, list[bool]]:
        machine, got, anew = Machine(), [], []
        machine.play(far)
        for n in range(len(mic) // BLOCK):
            took = machine.hear(whole(mic[n * BLOCK : (n + 1) * BLOCK]), n)
            mended = machine.cleaner.mended
            if mended:
                got[-len(mended) :] = [np.frombuffer(block, np.int16) / 32768 for block, _ in mended]
            anew.append(machine.cleaner.anew)
            got.append(np.frombuffer(took[0], np.int16) / 32768 if took else mic[n * BLOCK : (n + 1) * BLOCK])
        return np.concatenate(got), machine.cleaner, anew

    def test_the_first_second_is_cleaned_as_well(self) -> None:
        far = sounds(3, 1)
        pc = through(far)
        got, _, anew = self.run_through(pc, far)
        self.assertGreater(decibel(pc[:RATE], got[:RATE]), 20)
        self.assertTrue(any(anew[: 2 * RATE // BLOCK]))

    def test_with_a_user_in_it_and_a_loss_at_once(self) -> None:
        far, user, at, late = sounds(4, 1), sounds(4, 9), int(1.4 * RATE), 484
        pc = through(far)
        pc = np.concatenate([pc[:at], np.zeros(late), pc[at:]])[: len(far)]
        user *= 0.5 * rms(pc) / rms(user)
        user[int(1.2 * RATE) :] = 0
        got, _, _ = self.run_through(pc + user, far)
        self.assertGreater(decibel(pc[:RATE], (got - user[: len(got)])[:RATE]), 8)
        self.assertGreater(decibel(pc[2 * RATE : 3 * RATE], got[2 * RATE : 3 * RATE]), 15)

    def test_headphones(self) -> None:
        far, user = sounds(4, 2), sounds(4, 70) * 0.5
        got, _, anew = self.run_through(user, far)
        self.assertGreater(decibel(user, got - user[: len(got)]), 15)
        self.assertEqual(sum(anew), 1)  # it is known that these are headphones, and the first words are decided once more

    def test_a_weak_finding_counts_when_it_stands_at_the_same_place_twice(self) -> None:
        """Many weak echoes and a user who speaks all the time look like chance at first. But chance is at another place each time."""
        far = sounds(2, 3)
        for places, found in (([1200] * 9, True), (range(1000, 5500, 500), False)):
            ways = []
            for place in places:
                way = np.zeros(LONG)
                way[place] = 0.3
                ways.append((way, np.full(LONG, 0.09 / 5000)))
            with mock.patch.object(atonce, "way", side_effect=ways), mock.patch.object(atonce, "moved", return_value=(0, 0.0)):
                _, _, anew = self.run_through(0.3 * through(far, 1200), far)
            self.assertEqual(any(anew), found)


class DecidedAnew(unittest.TestCase):
    """What was decided about the first blocks was decided with the PC's sound in them."""

    def one(self, level: int) -> array[int]:
        return array("h", [level] * BLOCK)

    def cutter(self) -> voice.Segmenter:
        return voice.Segmenter(lambda block: max(block) > 60)

    def test_what_was_only_the_pc_is_no_sentence_any_more(self) -> None:
        cutter = self.cutter()
        for _ in range(12):
            cutter.feed(self.one(3000), 0.3)
        self.assertTrue(cutter.active)
        cutter.mend([(self.one(5), None)] * 12, anew=True)
        self.assertFalse(cutter.active)
        self.assertIsNone(cutter.feed(self.one(5), 0.3))

    def test_a_command_that_was_over_before_is_found_afterwards(self) -> None:
        """Nobody could tell the "stop" from the talk around it; now it stands alone, with quiet behind it."""
        cutter = self.cutter()
        for _ in range(32):
            self.assertIsNone(cutter.feed(self.one(3000), 0.3))
        clean = [(self.one(1500 if 5 <= n < 13 else 5), None) for n in range(32)]
        cutter.mend(clean, anew=True)
        said = cutter.feed(self.one(5), 0.3)
        self.assertIsNotNone(said)
        self.assertEqual(sum(1 for one in said or [] if one == 1500), 8 * BLOCK)

    def test_what_was_given_away_is_not_given_twice(self) -> None:
        cutter, clean, given = self.cutter(), [], 0
        for n in range(40):
            block = self.one(1500 if 4 <= n < 12 else 5)
            clean.append((block, None))
            given += cutter.feed(block, 0.0) is not None
        self.assertEqual(given, 1)
        cutter.mend(clean, anew=True)
        self.assertIsNone(cutter.feed(self.one(5), 0.0))

    def test_the_guard_knows_at_once_how_little_is_left(self) -> None:
        guard = echo.Echo()
        guard.anew([30.0] * 6 + [1500.0] * 14, [3000.0] * 20, [0.3] * 20)
        self.assertLess(guard.ratio * 0.3, 0.11 * 3000)
        self.assertGreater(guard.ratio, 0)


class Whose(unittest.TestCase):
    def test_nobody_spoke_if_hardly_anything_is_left(self) -> None:
        for seed in range(4):
            before = talk(2, seed, 0.2)
            rest = blocks(before * 32768 * 0.1 + talk(2, 90 + seed, 0.2) * 32768 * 0.03)
            self.assertEqual(rms_of(whose.only_the_user(rest, pieces(before), pieces(before))), 0, str(seed))

    def test_a_user_half_as_loud_stays_in_the_first_seconds(self) -> None:
        for seed in range(4):
            out, user = talk(2, seed, 0.2), talk(2, 90 + seed, 0.1)
            user[: RATE // 2] = 0
            heard = blocks((user + out * 0.03) * 32768)
            got = whose.only_the_user(heard, pieces(out), pieces(out + user), whose.YOUNG)
            self.assertGreater(rms_of(got), 0.95 * rms_of(heard), str(seed))


def rms_of(what: list[array[int]]) -> float:
    return rms(np.concatenate([np.frombuffer(one, np.int16) for one in what]).astype(float)) if any(map(any, what)) else 0.0


if __name__ == "__main__":
    unittest.main()
