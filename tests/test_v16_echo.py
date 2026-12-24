"""What the PC plays itself is not the user, and the user is heard over it."""

from __future__ import annotations

import random
import unittest
from array import array

import tests  # noqa: F401
from skyagent import sayings, sound, voice
from skyagent.voice import BLOCK


def block(level: float) -> array[int]:
    return array("h", [int(level), -int(level)] * (BLOCK // 2))


class Room:
    """A loudspeaker with a singer in it, a microphone, and perhaps somebody who speaks."""

    def __init__(self, loud: float = 1000.0) -> None:
        self.cutter = voice.Segmenter(lambda b: max(b) > 60)
        self.loud, self.low, self.chance = loud, 1.0, random.Random(3)
        self.lowered = 0

    def go(self, blocks: int, user: float = 0.0, plays: float = 0.3) -> list[array[int]]:
        got = []
        for _ in range(blocks):
            out = plays * self.chance.uniform(0.8, 1.2) * self.low
            took = self.cutter.feed(block((user**2 + (out / 0.3 * self.loud) ** 2) ** 0.5 + 20), out)
            if self.cutter.wants_quiet and self.low == 1.0:
                self.lowered += 1
            self.low = sound.LOW if self.cutter.wants_quiet else 1.0
            if took is not None:
                got.append(took)
        return got


class Echoes(unittest.TestCase):
    def test_a_singer_is_not_the_user(self) -> None:
        room = Room()
        self.assertEqual(room.go(1200), [])  # a whole minute
        self.assertLess(room.lowered, 8)
        self.assertEqual(room.low, 1.0)

    def test_the_user_is_heard_over_it_and_the_music_comes_back(self) -> None:
        for user in (1200.0, 3000.0, 4500.0):
            room = Room()
            room.go(200)
            got = room.go(40, user) + room.go(30)
            self.assertEqual(len(got), 1, user)
            self.assertLess(len(got[0]) / voice.SAMPLE_RATE, 3.5)  # it ends when the user ends, and not with the song
            self.assertEqual(room.low, sound.LOW)  # still low: what comes next is heard from its first word
            room.go(voice.KEEP_LOW + 5)
            self.assertEqual(room.low, 1.0)

    def test_with_headphones_the_music_stays_as_it_is(self) -> None:
        room = Room(loud=0.0)
        room.go(100)
        self.assertEqual((len(room.go(30, 1000) + room.go(30)), room.lowered), (1, 0))

    def test_without_music_all_is_as_before(self) -> None:
        room = Room(loud=0.0)
        room.go(60, plays=0.0)
        self.assertEqual((len(room.go(30, 1000, plays=0.0) + room.go(30, plays=0.0)), room.lowered), (1, 0))

    def test_stop_gives_the_music_back_at_once(self) -> None:
        room = Room()
        room.go(200)
        room.go(20, 3000)
        self.assertTrue(room.cutter.wants_quiet)
        room.cutter.forget()
        self.assertFalse(room.cutter.wants_quiet)

    def test_the_words_before_it_was_sure_are_kept(self) -> None:
        room = Room()
        room.go(200)
        got = room.go(30, 2000) + room.go(30)
        self.assertGreaterEqual(len(got[0]), 30 * BLOCK)


class Websites(unittest.TestCase):
    def test_the_word_website_first(self) -> None:
        self.assertEqual(sayings.spread("open the website example.com"), "open example.com")
        self.assertEqual(sayings.spread("go to the website of Wikipedia"), "open Wikipedia")
        self.assertEqual(sayings.spread("open the page Maple Leaf"), "")


if __name__ == "__main__":
    unittest.main()
