"""Only the user's words reach the recogniser, not what is left of the PC's own sound."""

from __future__ import annotations

import unittest
from array import array

import numpy as np

import tests  # noqa: F401
from skyagent import voice, whose
from skyagent.voice import BLOCK

RATE = whose.RATE


def talk(seconds: float, seed: int, loud: float) -> np.ndarray:
    """Something like speech: many bands of noise, and each gets louder and quieter by itself, several times a second."""
    chance = np.random.default_rng(seed)
    n = int(seconds * RATE)
    tones, whole = np.fft.rfftfreq(n, 1 / RATE), np.zeros(n)
    for low, high in zip(whose.BANDS[::3], whose.BANDS[3::3], strict=False):
        noise = np.fft.rfft(chance.standard_normal(n))
        noise[(tones < low) | (tones >= high)] = 0
        ups = np.interp(np.arange(n), np.arange(0, n + 1600, 1600), 10 ** chance.uniform(-1.5, 0, n // 1600 + (2 if n % 1600 else 1)))
        whole += np.fft.irfft(noise, n) * ups
    return whole * loud / np.sqrt((whole**2).mean())


def blocks(sound: np.ndarray) -> list[array[int]]:
    whole = np.clip(sound, -32768, 32767).astype(np.int16)
    return [array("h", whole[i : i + BLOCK].tobytes()) for i in range(0, len(whole) // BLOCK * BLOCK, BLOCK)]


def pieces(sound: np.ndarray) -> list[np.ndarray]:
    return [sound[i : i + BLOCK] for i in range(0, len(sound) // BLOCK * BLOCK, BLOCK)]


def rms(what: list[array[int]], start: float = 0, end: float = 99) -> float:
    whole = np.concatenate([np.frombuffer(one, np.int16) for one in what]).astype(float)[int(start * RATE) : int(end * RATE)]
    return float(np.sqrt((whole**2).mean()))


class Whose(unittest.TestCase):
    def test_what_is_left_of_the_pc_is_made_silent(self) -> None:
        for seed in range(4):
            out = talk(2, seed, 0.2)
            left = np.concatenate([np.zeros(500), out])[: len(out)] * 32768 * 0.01
            left = np.convolve(left, [0.6, 0.3, 0, 0.1])[: len(out)]  # it does not sound quite the same any more
            self.assertLess(rms(whose.only_the_user(blocks(left), pieces(out))), 0.2 * rms(blocks(left)), str(seed))

    def test_the_user_is_never_touched(self) -> None:
        """Also not while the PC talks as loud, and a little of it is left."""
        for seed in range(6):
            out, user = talk(2, seed, 0.2), talk(2, 100 + seed, 1500)
            heard = blocks(user + np.concatenate([np.zeros(500), out])[: len(out)] * 32768 * 0.01)
            self.assertEqual(whose.only_the_user(heard, pieces(out)), heard, str(seed))

    def test_the_words_of_the_pc_behind_a_command_go_and_the_command_stays(self) -> None:
        for seed in range(4):
            out, user = talk(3, seed, 0.2), talk(3, 50 + seed, 1500)
            user[int(1.5 * RATE) :] = 0
            heard = blocks(user + np.concatenate([np.zeros(500), out])[: len(out)] * 32768 * 0.01)
            got = whose.only_the_user(heard, pieces(out))
            self.assertAlmostEqual(rms(got, 0, 1.3) / rms(heard, 0, 1.3), 1, delta=0.02)
            self.assertLess(rms(got, 2, 3), 0.2 * rms(heard, 2, 3), str(seed))

    def test_a_rest_that_sounds_different_is_still_the_pc(self) -> None:
        """Right after the start the filter is bad: what is left has other tones than what was played. But before it was cleaned it was the PC."""
        for seed in range(4):
            out = talk(3, seed, 0.2)
            rest = talk(3, 200 + seed, 0.2 * 0.05) * 32768
            heard, before = blocks(rest), pieces(out * 0.7)
            self.assertEqual(whose.only_the_user(heard, pieces(out)), heard, str(seed))
            self.assertLess(rms(whose.only_the_user(heard, pieces(out), before)), 0.3 * rms(heard), str(seed))

    def test_a_short_word_is_not_the_pc_by_chance(self) -> None:
        """A third of a second is a little like anything. "Stop" has to reach the recogniser."""
        for seed in range(40):
            out, user = talk(1, seed, 0.2), np.zeros(RATE)
            user[4800:10400] = talk(0.35, 200 + seed, 1500)
            heard = blocks(user + out * 32768 * 0.005)
            self.assertGreater(rms(whose.only_the_user(heard, pieces(out), pieces(out + user / 32768))), 0.9 * rms(heard), str(seed))

    def test_in_a_room_with_much_echo(self) -> None:
        """The walls smear what was played, so what is left is less like it. All of it together still tells whose it is, and the user stays."""
        for seed in range(4):
            chance, out = np.random.default_rng(seed), talk(3, seed, 0.2)
            wall = chance.standard_normal(6400) * np.exp(-np.arange(6400) / RATE * 15)
            far = np.fft.irfft(np.fft.rfft(out, 1 << 16) * np.fft.rfft(wall / np.sqrt((wall**2).sum()), 1 << 16))[: len(out)]
            left = blocks(far * 32768 * 0.15 + chance.standard_normal(len(out)) * 25)
            before = pieces(far)
            self.assertLess(rms(whose.only_the_user(left, pieces(out), before)), 0.3 * rms(left), str(seed))
            user = talk(3, 60 + seed, 0.2 * 0.5)
            both = blocks((user + far * 0.15) * 32768)
            self.assertGreater(rms(whose.only_the_user(both, pieces(out), pieces(far + user))), 0.95 * rms(both), str(seed))

    def test_a_quiet_user_stays_though_the_pc_is_much_louder(self) -> None:
        for seed in range(4):
            out, user = talk(3, seed, 0.2), talk(3, 50 + seed, 0.2 * 0.3) * 32768
            user[: RATE // 2] = user[2 * RATE :] = 0
            heard = blocks(user + out * 32768 * 0.02)
            before = pieces(user / 32768 + out)
            got = whose.only_the_user(heard, pieces(out), before)
            self.assertAlmostEqual(rms(got, 0.6, 1.9) / rms(heard, 0.6, 1.9), 1, delta=0.02)

    def test_a_pc_that_plays_the_users_own_voice_back(self) -> None:
        """"Listen to this device", or a call that comes back: it is the user, though the two sound the same."""
        user = talk(2, 1, 1500)
        for late in (800, 1600):
            back = np.concatenate([np.zeros(late), user])[: len(user)] / 32768
            self.assertEqual(whose.only_the_user(blocks(user), pieces(back)), blocks(user), str(late))

    def test_nothing_plays(self) -> None:
        heard = blocks(talk(1, 3, 1000))
        self.assertEqual(whose.only_the_user(heard, [None] * len(heard)), heard)
        self.assertEqual(whose.only_the_user(heard, [np.zeros(BLOCK)] * len(heard)), heard)


class InTheListener(unittest.TestCase):
    def test_blocks_that_were_cleaned_better_take_the_place_of_the_old_ones(self) -> None:
        one = lambda level: array("h", [level] * BLOCK)  # noqa: E731
        for start in (6, 0):  # before anybody speaks, and in the middle of a sentence
            cutter = voice.Segmenter(lambda block: max(block) > 60)
            for n in range(8):
                cutter.feed(one(200 + n if n >= start else 5), 0.0, False, (n, n))
            self.assertEqual(cutter.active, start == 0)
            cutter.mend([(one(100 + n), (50 + n, 0)) for n in range(5, 8)])
            kept = cutter._blocks if cutter.active else list(cutter._recent)
            about = cutter._played if cutter.active else [what for what, _ in cutter._before]
            self.assertEqual([block[0] for block in kept][-3:], [105, 106, 107])
            self.assertEqual(about[-4:], [(4, 4), (55, 0), (56, 0), (57, 0)])
            cutter.mend([(one(1), (0, 0))] * 60)  # more than there are
            self.assertEqual(len(kept), len(cutter._blocks if cutter.active else cutter._recent))

    def hear(self, mic: np.ndarray, out: np.ndarray, know: bool = True) -> list[array[int]]:
        cutter, got = voice.Segmenter(lambda block: max(block) > 60), []
        for block, piece in zip(blocks(mic), pieces(out), strict=True):
            took = cutter.feed(block, 0.0, False, (piece, np.frombuffer(block, np.int16) / 32768) if know else None)
            got += [took] if took is not None else []
        return got

    def test_a_sentence_of_the_pc_is_no_sentence(self) -> None:
        out = np.concatenate([np.zeros(RATE), talk(2, 5, 0.2), np.zeros(RATE)])
        left = np.concatenate([np.zeros(300), out])[: len(out)] * 32768 * 0.03
        self.assertEqual(len(self.hear(left, out, know=False)), 1)
        self.assertEqual(self.hear(left, out), [])

    def test_a_command_is_heard_as_before(self) -> None:
        out = talk(4, 6, 0.2)
        mic = np.concatenate([np.zeros(RATE), talk(1, 7, 2000), np.zeros(2 * RATE)])
        self.assertEqual(self.hear(mic, out), self.hear(mic, out, know=False))
        self.assertEqual(len(self.hear(mic, out)), 1)


if __name__ == "__main__":
    unittest.main()
