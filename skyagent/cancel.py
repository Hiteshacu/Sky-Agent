"""Takes what this PC plays itself out of the microphone, and leaves the user's voice as it is.

The programs for phone calls also turn the user down while both speak, which is bad for recognising words. Here nothing is turned down: it is
learnt how the loudspeaker sounds at the microphone (the way through the room), and exactly that is taken off. A Kalman filter in pieces of the
spectrum, after G. Enzner and P. Vary (2006) and F. Kuech et al. (2014): it learns fast, and hardly at all while the user speaks."""

from __future__ import annotations

import os
import threading
import time
import zipfile
from array import array
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import atonce

RATE = 16_000
HOP = 400  # samples; 25 ms
PARTS = 20  # pieces of HOP: half a second for the way through the programs, the air and the room
KEEPS = 0.9995  # how little the room changes from one step to the next
NEAR = 16  # samples on each side that a sound between two samples is worked out from
TRUST = 0.985  # how long it is remembered whether the guesses were good: 2 s
OTHER = 2.0  # how much what is no echo slows the learning down
LOOK = 40  # steps (1 s) after which it is looked at whether the two sound devices run equally fast
WAIT, STILL = 0.15, 0.2  # seconds: so long is waited for what was played; Windows gives nothing for longer than this only if nothing plays
GAP, LONG = 400, 7 * RATE  # samples: a pause in what is played is longer than this; so much of the tape is kept
HISS = 3e-4  # what is less loud than this says nothing (1 is the loudest)
SLIP = 80  # samples (5 ms); the time that Windows tells is not wrong by more
FAR, PIECE, LATER, TRIES = 1500, 10, 2, 60  # when the place is not known: how far off it may be (94 ms), blocks that are compared, blocks after them, blocks until it gives up
BETTER = 0.15  # so much more alike must the sound be at another place (1 is the same) before that is believed
LEARNT = 400  # steps (10 s) after which it is worth keeping what was learnt
MENDED, WHEN, SHORT = 100, (0, 10, 20), 160  # blocks (5 s) that are kept to be cleaned once more; when, after the place was another one; samples that are looked at together
LEARN = (12, 18, 26, 36, 50, 70, 100)  # blocks with sound after which the way through the room is learnt from all of them at once (atonce.py)
BUSY = 2.0  # so many times as long as that took it goes on listening before the next time
NOTHING = 100  # and with less than this after 1.3 s nothing of the PC reaches the microphone. So 113 of 120 times with headphones, and in none of 120 rooms and 60 with a weak echo
PLAIN, TWICE = 2e4, 2e3  # the strongest place of the way, squared, against how far off it may be; less is only chance, unless it was at the same place the time before
# Measured with 0.6, 0.9, 1.3, 1.8 and 2.5 s of sound. 160 rooms with many weak echoes and a user who speaks all the time: found in 35, 109, 131, 140 and
# 155 (without the second number 35, 55, 84, 105 and 129). 240 times with headphones: "found" in 0, 0, 0, 0 and 1
MOST = 400e-6  # two clocks are never further apart than this


def between(np: Any, sound: Any, spots: Any) -> Any:
    """The sound at spots between its samples."""
    whole = np.floor(spots).astype(int)
    reach = np.arange(1 - NEAR, NEAR + 1)
    away = (spots - whole)[:, None] - reach
    return (sound[whole[:, None] + reach] * np.sinc(away) * np.cos(np.pi * away / (2 * NEAR)) ** 2).sum(1)


class Tape:
    """What was played, put on at the loudspeaker's clock and read at the microphone's: two sound devices never count quite equally fast.
    Places on the tape are numbers of samples since it was begun."""

    def __init__(self) -> None:
        import numpy

        self.np: Any = numpy
        self.sound = numpy.zeros(2 * NEAR)
        self.base = -2 * NEAR  # the place of the first sample that is kept
        self.at: float | None = None  # where the next piece begins, between two samples too
        self.until = 0.0  # the moment when its end was played
        self.began: int | None = None  # the place where something is played again after a gap, until the reader has got there
        self.lock = threading.Lock()

    @property
    def end(self) -> int:
        return self.base + len(self.sound)

    def put(self, sound: Any, when: float) -> None:
        """``when``: the moment of its first sample. Windows gives nothing while nothing plays; that gap is silence."""
        np = self.np
        with self.lock:
            gap = int((when - self.until) * RATE) if self.until else 0
            if gap > GAP:
                self.sound = np.concatenate([self.sound, np.zeros(min(gap, LONG))])
                self.base += max(0, gap - LONG)
                self.began = self.end
            self.sound = np.concatenate([self.sound, sound])
            if len(self.sound) > 2 * LONG:
                self.base += len(self.sound) - LONG
                self.sound = self.sound[-LONG:].copy()
            told, counted = when + len(sound) / RATE, self.until + len(sound) / RATE  # the first is right in the long run, the second is even
            self.until = told if gap > GAP or not self.until or abs(told - counted) > GAP / RATE else counted + 0.05 * (told - counted)

    def place(self, when: float) -> float:
        """The place that was played at this moment."""
        return self.end + (when - self.until) * RATE

    def take(self, count: int, apart: float = 0.0) -> Any:
        """The next piece."""
        at = float(self.at or 0.0)
        self.at = at + count * (1 + apart)
        return self.read(at, count, apart)

    def read(self, at: float, count: int, apart: float = 0.0) -> Any:
        """What was played from this place on. What is not there is silence."""
        np = self.np
        with self.lock:
            spots = at + np.arange(count) * (1 + apart)
            first = int(at) - NEAR
            last = int(at + count * (1 + apart)) + NEAR + 2
            a, b = min(max(first, self.base), last), max(min(last, self.end), first)
            part = self.sound[a - self.base : b - self.base] if b > a else np.zeros(0)
        if not part.any():
            return np.zeros(count)
        return between(np, np.concatenate([np.zeros(a - first), part, np.zeros(last - b)]), spots - first)


class Canceller:
    """Gets the microphone and what was played in the same moment, in pieces of any length that is a multiple of HOP."""

    gain = 0.6

    def __init__(self, parts: int = PARTS, hop: int = HOP) -> None:
        import numpy

        self.np: Any = numpy
        self.hop, self.parts = hop, parts
        self.reset()

    def reset(self) -> None:
        np, bins = self.np, self.hop + 1
        self.way = np.zeros((self.parts, bins), complex)
        self.doubt = np.ones((self.parts, bins))
        self.played = np.zeros((self.parts, bins), complex)
        self.other = np.zeros(bins)
        self.fits = self.weighs = 0.0
        self.last = np.zeros(self.hop)
        self.steps = 0
        self.before = self.way.copy()
        self.late: int | None = None  # samples after which the echo comes; None as long as that is not known
        self.sure_from = LEARNT  # steps after which what was learnt can tell places
        self.apart = 0.0  # how much faster the loudspeaker's clock runs than the microphone's

    def save(self, file: Path) -> None:
        """What was learnt, for the next start of the program: how a loudspeaker sounds at a microphone. No sound that was played or said."""
        if self.steps >= LEARNT:
            new = file.with_suffix(".new")
            with new.open("wb") as out:
                self.np.savez(out, way=self.way, doubt=self.doubt, apart=self.apart)
            os.replace(new, file)

    def load(self, file: Path) -> None:
        """Nothing happens if there is no file, or not a right one."""
        np = self.np
        try:
            with np.load(file, allow_pickle=False) as kept:
                way, doubt, apart = kept["way"], kept["doubt"], float(kept["apart"])
        except (OSError, ValueError, KeyError, TypeError, EOFError, zipfile.BadZipFile):
            return
        if way.shape == self.way.shape and doubt.shape == self.doubt.shape and np.isfinite(way).all() and np.isfinite(doubt).all() and (doubt > 0).all() and abs(apart) <= MOST:
            self.way, self.doubt, self.apart, self.steps = way.astype(complex), doubt.astype(float), apart, LEARNT
            self.late = self.sure_from = 0  # nothing has to be looked for

    def again(self) -> bool:
        """The microphone was off for a while. True if what was learnt about the room is worth trying."""
        if self.steps < LEARNT:
            self.reset()
            return False
        self.pause()
        return True

    def pause(self) -> None:
        """What was learnt stays, what was heard lately does not count any more."""
        self.played[:] = 0
        self.last = self.np.zeros(self.hop)
        self.other = self.np.zeros(self.hop + 1)
        self.fits = self.weighs = 0.0
        self.before = self.way.copy()

    def clean(self, near: array[int], far: Any) -> array[int]:
        """``far``: what was played, -1 to 1."""
        np = self.np
        mic = np.frombuffer(near, np.int16).astype(float) / 32768
        got = [self._step(mic[i : i + self.hop], far[i : i + self.hop]) for i in range(0, len(mic), self.hop)]
        return array("h", np.clip(np.concatenate(got) * 32768, -32768, 32767).astype(np.int16).tobytes())

    def slipped(self, mic: Any, before: Any, most: int = SLIP, way: Any = None, better: float = -1.0) -> float | None:
        """By how many samples the echo now comes later than what was learnt says; None if that cannot be told. ``before``: what was played
        until the end of this piece and ``most`` samples more, beginning so early that the whole way through the room is in it. ``way``: what was learnt until an earlier moment.
        ``better``: by how much the new place has to be more like it than the old one."""
        np, size = self.np, 1 << 15
        way = np.fft.irfft(self.way if way is None else way, axis=1)[:, : self.hop].reshape(-1)
        guess = np.fft.irfft(np.fft.rfft(way, size) * np.fft.rfft(before, size), size)[len(before) - len(mic) - 2 * most - 1 : len(before)]
        loud = float(mic @ mic)
        guess, mic = guess[1:] - 0.9 * guess[:-1], np.append(mic[0], mic[1:] - 0.9 * mic[:-1])  # the high tones tell places better than the deep ones
        like = np.fft.irfft(np.fft.rfft(guess, size) * np.conj(np.fft.rfft(mic, size)), size)[: 2 * most + 1]
        power = np.concatenate([[0.0], np.cumsum(guess**2)])
        like = like / np.sqrt((power[len(mic) :][: len(like)] - power[: len(like)]) * float(mic @ mic) + 1e-12)
        best = int(like.argmax())
        if not 0 < best < 2 * most or loud < len(mic) * HISS**2 or like[best] < 0.5 or like[best] - like[most] < better:
            return None
        a, b, c = like[best - 1 : best + 2]
        return most - best - float((a - c) / (2 * (a - 2 * b + c)))

    def once_more(self, mic: Any, before: Any, was: Any) -> tuple[Any, int]:
        """Something that was heard earlier, cleaned with what is known now. ``before``: what was played until its end, PARTS pieces more than
        ``mic``. ``was``: how it was cleaned then. The user is in both, so of each piece the one with less in it is the better one.
        Also from which sample on the place that is known now is the right one: a sound gets lost at one moment."""
        np, hop = self.np, self.hop
        way = np.fft.irfft(self.way, axis=1)[:, :hop].reshape(-1)
        size = 1 << (len(before) + len(way)).bit_length()
        rest = mic - np.fft.irfft(np.fft.rfft(way, size) * np.fft.rfft(before, size), size)[len(before) - len(mic) : len(before)]
        new, old, plain = ((one.reshape(-1, SHORT) ** 2).sum(1) for one in (rest, was, mic))
        got = np.where(np.repeat(new < old, SHORT), rest, was)
        got = np.where(np.repeat(plain < 0.1 * np.minimum(new, old), SHORT), mic, got)  # the microphone gave nothing for a moment
        return got, int(np.concatenate([[0.0], np.cumsum(old - new)]).argmin()) * SHORT

    def adopt(self, way: Any, doubt: Any, fits: float, weighs: float) -> None:
        """What was learnt from the last seconds at once (atonce.py) instead of what was learnt step by step."""
        np = self.np
        self.way = np.fft.rfft(way.astype(float).reshape(self.parts, self.hop), 2 * self.hop, axis=1)
        self.doubt = np.repeat(doubt.astype(float).reshape(self.parts, self.hop).sum(1)[:, None], self.hop + 1, 1) + 1e-9
        self.before, self.late = self.way.copy(), int(np.abs(way).argmax())
        self.fits, self.weighs = fits, weighs
        self.sure_from = self.steps

    def forget(self) -> None:
        """What was learnt was only chance."""
        self.way[:], self.before[:], self.doubt[:] = 0, 0, 1
        self.fits = self.weighs = 0.0
        self.late = None

    def recall(self, before: Any) -> None:
        """What was played lately, read once more from another place."""
        np, hop = self.np, self.hop
        for part in range(self.parts):
            end = len(before) - part * hop
            self.played[part] = np.fft.rfft(before[end - 2 * hop : end])
        self.last = before[-hop:].copy()

    def _compare(self) -> None:
        """If what was learnt slides along by itself, it is the clocks and not the room."""
        np = self.np
        both = (self.way * np.conj(self.before)).sum(0)
        self.before = self.way.copy()
        turn = 2 * np.pi * np.arange(self.hop + 1) / (2 * self.hop)
        size, low = np.abs(both), turn < 1.6
        if size.sum() < 1e-9:
            return
        weight = size * low
        slid = -float((weight * turn * np.angle(both)).sum() / ((weight * turn**2).sum() + 1e-12))  # samples later than a second ago
        if abs(slid) > 0.02:
            self.doubt += (abs(slid) * turn) ** 2 * np.abs(self.way) ** 2  # what slid away has to be learnt again
        self.apart = float(np.clip(self.apart - self.gain * slid / (LOOK * self.hop), -MOST, MOST))

    def _step(self, mic: Any, out: Any) -> Any:
        np, hop = self.np, self.hop
        self.played = np.roll(self.played, 1, axis=0)
        self.played[0] = np.fft.rfft(np.concatenate([self.last, out]))
        self.last = out
        power = np.abs(self.played) ** 2
        guess = np.fft.irfft((self.way * self.played).sum(0))[hop:]
        rest = mic - guess
        error = np.fft.rfft(np.concatenate([np.zeros(hop), rest]))
        self.other = 0.8 * self.other + 0.2 * np.abs(error) ** 2  # the user, the fan, and what is not learnt yet
        gain = self.doubt / ((power * self.doubt).sum(0) + OTHER * self.other + 1e-6)
        step = np.fft.irfft(gain * np.conj(self.played) * error, axis=1)
        step[:, hop:] = 0
        self.way = KEEPS * (self.way + np.fft.rfft(step, axis=1))
        self.doubt = KEEPS**2 * np.maximum(1 - 0.5 * gain * power, 0.0) * self.doubt + (1 - KEEPS**2) * np.abs(self.way) ** 2 + 1e-9
        self.steps += 1
        if self.steps % LOOK == 0 and self.steps > 2 * LOOK:
            self._compare()
        # Was the guess, made before this moment was known, really in the microphone? With headphones it is not, and nothing is taken off.
        # Every step counts about the same. A microphone with a noise gate is quite silent at times, and that must not outweigh all others.
        size = float(mic @ mic) + float(guess @ guess) + hop * HISS**2
        self.fits = TRUST * self.fits + float(mic @ guess) / size
        self.weighs = TRUST * self.weighs + float(guess @ guess) / size
        return mic - min(1.0, max(0.0, self.fits / (self.weighs + 1e-3))) * guess


class Cleaner:
    """The microphone without the loudspeaker, block by block as it comes in."""

    def __init__(self, tape: Tape, now: Callable[[], float] = time.perf_counter, sleep: Callable[[float], object] = time.sleep, known: Canceller | None = None) -> None:
        """``known``: what was learnt the last time the microphone was on."""
        self.tape, self.now, self.sleep = tape, now, sleep
        self.canceller = known or Canceller()
        self._again = self.canceller.again()  # is still looking for the place where what was learnt fits
        self._lately: deque[Any] = deque(maxlen=PIECE + LATER)  # the newest blocks of the microphone, while something plays
        self._tries = 0
        self._sure: deque[tuple[Any, Any, int]] = deque(maxlen=3)  # what was learnt until half a second, a second and one and a half ago
        self._off: deque[float] = deque(maxlen=40)
        self._still = 0
        self.known: tuple[Any, Any] | None = None  # what was played during the last block, and what the microphone gave
        self.mended: list[tuple[array[int], tuple[Any, Any]]] = []  # the blocks before the last one, cleaned once more, and the same about them
        self.anew = False  # the way through the room was learnt just now: what was decided about them before does not count
        self._heard: deque[tuple[Any, Any, Any]] = deque(maxlen=MENDED)  # the newest blocks before and after they were cleaned, and what was played
        self._since = 1000  # blocks since the echo came from another place than before
        self._new = 0  # blocks with sound since it began to learn about this room
        self._took = 0.0  # seconds that took the last time
        self._learnt = 0  # how many there were when that was learnt the last time
        self._began = 0.0  # the place of the last block on the tape
        self._straight = 0  # blocks since the clocks of the two sounds were set against each other the last time
        self._when = 0  # so many of them until it learns from all of them at once; 0: enough is known
        self._by = 0.0  # by how much the place had changed within that sound
        self._moved_ago = 0  # and how many samples ago that was
        self._way: Any = None  # what was learnt from all of them at once
        self._seen: int | None = None  # the strongest place in it
        self._alone = False  # nothing of the PC reaches the microphone

    def block(self, near: array[int], arrived: float) -> tuple[array[int], float] | None:
        """The clean block and how loud the PC plays (0 to 1); None if it is not known what the PC plays. ``arrived``: when it came in."""
        np, tape = self.canceller.np, self.tape
        self.mended, self.anew = [], False
        if not tape.until:
            return None
        self._in_time(len(near), arrived)
        # Windows gives what it plays 10 to 30 ms later than the microphone gives its block. That is waited for: whoever reads
        # further back instead reads what was played before the echo was made, and from that nothing can be told.
        for _ in range(int(WAIT / 0.004)):
            now = self.now()
            if tape.end >= float(tape.at or 0.0) + len(near) + NEAR + 2 or now > arrived + WAIT or now - tape.until > STILL:
                break
            self.sleep(0.004)
        if self._again:
            self._find()
        elif tape.began is not None and float(tape.at or 0.0) + len(near) > tape.began + HOP:
            self._line_up(np.frombuffer(near, np.int16) / 32768)
        else:
            self._watch()
        self._began = began = float(tape.at or 0.0)
        far = tape.take(len(near), self.canceller.apart)
        self._still = 0 if far.any() else self._still + 1
        tens = np.abs(far[: len(far) // 160 * 160]).reshape(-1, 160).max(1)
        loud = float(np.sqrt(np.mean(tens**2)))
        self._raw = np.frombuffer(near, np.int16) / 32768
        self._lately.append(self._raw)
        clean = near if self._again or self._still > 20 else self.canceller.clean(near, far)
        if self._since in WHEN and self._heard:
            if self._when:
                self._when = min(self._when, self._new + 1)  # learnt from all of it at once, which also tells from which moment on the place was another one
            else:
                self._mend(began)
        self._since += 1
        self._straight += 1
        self._moved_ago += len(near)
        self.known = far, self._raw
        self._heard.append((self._raw, np.frombuffer(clean, np.int16) / 32768, far))
        if self.canceller.steps == len(near) // HOP and not self._again:  # it has just begun, or begins anew
            self._new, self._learnt, self._when, self._way, self._by, self._seen, self._alone = 0, 0, LEARN[0], None, 0.0, None, False
        self._new += bool(far.any())
        if self._when and self._new >= self._when and far.any():
            alone = self._alone
            if self._learn(began):
                clean = self.mended.pop()[0]
                self.anew = self._new < LEARN[2] or self._alone and not alone  # with headphones a word was taken for the PC's until now
            late = self._new + BUSY * self._took / (len(near) / RATE)  # on a slow PC less often
            self._when = next((when for when in LEARN if when > late), 0 if self.canceller.late is not None else 2 * self._new)
        return clean, loud

    def _learn(self, began: float, ended: bool = False) -> bool:
        """In the first seconds little is known about the room, but all of the sound is still there. So the way through the room is learnt from
        all of it at once, and all of it is cleaned with that. False if that did not go well. ``began``: the place of the last block on the tape. ``ended``: only a
        sentence has ended, and it is not the time to decide about headphones."""
        one, size, started = self.canceller, len(self._heard[-1][0]), time.perf_counter()
        np, long, step = one.np, PARTS * HOP, 1 + one.apart
        heard = [three for three in self._heard if len(three[0]) == size][-min(self._new + 10, self._straight) :]
        if len(heard) < LEARN[0]:
            return False
        mic, count = np.concatenate([three[0] for three in heard]), len(heard) * size
        # As the place is now. What was played before the first block still sounds in the room.
        start = began - (count - size + long) * step
        old = new = self.tape.read(start, long + count, one.apart)
        since, by = atonce.moved(mic, new[long:], 2 * FAR)
        if not by and self._by and self._moved_ago < count - long // 2:  # that was found before; now it is too near the beginning to be seen
            since, by = count - self._moved_ago, self._by
        if by:
            old = self.tape.read(start + by, long + count, one.apart)  # the microphone lost something: as if the PC's sound before it had come later as well
        way: Any = self._way if abs(by - self._by) < 1 else None
        doubt: Any = None
        self._by = by
        for _ in range(2 if by else 1):
            both, sounds, hole = mic, new, (0, 0)
            if by:  # two pieces, each with what still sounded when it began
                hole = since, since + long
                both, sounds = np.concatenate([mic[:since], np.zeros(long), mic[since:]]), np.concatenate([old[: long + since], new[since:]])
            way, doubt = atonce.way(both, sounds[min(long, int(np.argmax(sounds != 0))) :], long, way, hole)
            bits = 1 << (long + count + long).bit_length()
            guess, before = (np.fft.irfft(np.fft.rfft(way, bits) * np.fft.rfft(of, bits), bits)[long : long + count] for of in (new, old))
            if by:
                about, since = since, atonce.cut(mic, before, guess, since)
                guess = np.concatenate([before[:since], guess[since:]])
                if abs(about - since) <= SLIP:
                    break
        self._moved_ago = count - since
        far = np.concatenate([old[long : long + since], new[long + since :]])
        fits, weighs = 0.0, 0.0
        for a, b in zip(mic.reshape(-1, HOP), guess.reshape(-1, HOP), strict=True):
            loud = float(a @ a) + float(b @ b) + HOP * HISS**2
            fits, weighs = TRUST * fits + float(a @ b) / loud, TRUST * weighs + float(b @ b) / loud
        self._learnt, self._took = self._new, time.perf_counter() - started
        self._sure.clear()
        plain, where = float((way**2 / doubt).max()), int((way**2 / doubt).argmax())
        found, self._seen = plain > PLAIN or plain > TWICE and self._seen is not None and abs(self._seen - where) <= 2, where if plain > TWICE else None
        if not found:  # headphones, or too little was heard yet
            alone = not ended and not self._alone and plain < NOTHING and self._new >= LEARN[2]
            if self._way is None and not alone:
                return False
            self._alone = self._alone or alone
            self._way, fits = None, 0.0  # it was chance, and is taken back
            one.forget()
        else:
            self._way = way
            one.adopt(way, doubt, fits, weighs)
            self._sure.append((one.way.copy(), one.doubt.copy(), one.steps))
        rest = mic - min(1.0, fits / (weighs + 1e-3)) * guess
        new, plain = ((some.reshape(-1, SHORT) ** 2).sum(1) for some in (rest, mic))
        rest = np.where(np.repeat(plain < 0.1 * new, SHORT), mic, rest)  # the microphone gave nothing for a moment
        self._heard.clear()
        self.mended = []
        for i in range(0, len(mic), size):
            a = slice(i, i + size)
            self._heard.append((mic[a], rest[a], far[a]))
            self.mended.append((array("h", np.clip(rest[a] * 32768, -32768, 32767).astype(np.int16).tobytes()), (far[a], mic[a])))
        self.known = self.mended[-1][1]
        return True

    @property
    def young(self) -> bool:
        """Is little known yet about the room?"""
        return bool(self._when)

    def better(self) -> list[tuple[array[int], tuple[Any, Any]]]:
        """A sentence has ended. If that was in the first seconds: all blocks once more, cleaned with what all of them tell. Else nothing."""
        if not self._when or self._new < max(LEARN[0], self._learnt + 2) or not self._heard or not self._learn(self._began, True):
            return []
        got, self.mended = self.mended, []
        return got

    def _mend(self, began: float) -> None:
        """The place of the echo was not known, or it was another one than before, and a second or two went by until that was noticed. Until then
        the PC was heard as if somebody spoke. ``began``: the place on the tape of the block that comes after those."""
        np, one = self.canceller.np, self.canceller
        size = len(self._heard[-1][0])
        while len(self._heard[0][0]) != size:
            self._heard.popleft()
        mic, was, then = (np.concatenate(both) for both in zip(*self._heard, strict=True))
        long, step = PARTS * HOP, 1 + one.apart
        far = self.tape.read(began - (long + len(mic)) * step, long + len(mic), one.apart)
        new, since = one.once_more(mic, far, was)
        far = np.concatenate([then[:since], far[long + since :]])
        self._heard.clear()
        for i in range(0, len(mic), size):
            a = slice(i, i + size)
            self._heard.append((mic[a], new[a], far[a]))
            self.mended.append((array("h", np.clip(new[a] * 32768, -32768, 32767).astype(np.int16).tobytes()), (far[a], mic[a])))

    def _place(self, way: Any = None, better: float = -1.0) -> float | None:
        """By how much the echo in the last half second came later than expected; None if that cannot be told."""
        tape, np, long = self.tape, self.canceller.np, (PARTS + 1) * HOP
        mic = np.concatenate(list(self._lately)[:PIECE])
        start = float(tape.at or 0.0) - sum(map(len, self._lately))
        return self.canceller.slipped(mic, tape.read(start - long - FAR, long + len(mic) + 2 * FAR, 0.0), FAR, way, better)

    def _move(self, late: float) -> None:
        tape, long = self.tape, (PARTS + 1) * HOP
        tape.at = float(tape.at or 0.0) - late
        self.canceller.recall(tape.read(tape.at - long, long, 0.0))
        tape.began = None
        self._since, self._way, self._seen = 0, None, None

    def _watch(self) -> None:
        """Windows sometimes loses a few hundredths of a second of a sound. Then all that was learnt stands in the wrong place, and learning
        it anew takes long. So twice a second the place is compared, with what was learnt before the loss. Who has hardly learnt anything
        yet sees losses where there are none."""
        one = self.canceller
        if self._sure and one.steps < self._sure[-1][2]:  # it was made to begin anew
            self._sure.clear()
        if self._still or one.steps < one.sure_from or len(self._lately) < PIECE + LATER or self._sure and one.steps < self._sure[-1][2] + LOOK // 2:
            return
        late = self._place(self._sure[0][0], BETTER) if self._sure else None
        if late is not None and abs(late) > 8 and self._when:
            self._when = min(self._when, self._new + 1)  # little is known yet: whether that is so is told by all of the sound
            self._sure.clear()
        elif late is not None and abs(late) > 8:
            one.way, one.doubt, _ = self._sure[0]
            one.pause()
            self._move(late)
            self._sure.clear()
            self._lately.clear()
        else:
            self._sure.append((one.way.copy(), one.doubt.copy(), one.steps))

    def _find(self) -> None:
        """The microphone is on again. Its delay is another one than the last time; the echo tells which. If what was learnt does not fit
        any more (another loudspeaker, a headset), everything is learnt anew."""
        if self._still or len(self._lately) < PIECE + LATER:
            return
        self._tries += 1
        late = self._place()
        if late is not None:
            self._move(late)
        elif self._tries > TRIES:
            self.canceller.reset()
        else:
            return
        self._again = False
        self._lately.clear()

    def _line_up(self, mic: Any) -> None:
        """After a gap: the times that Windows tells are wrong by a few thousandths of a second, but the echo itself tells where it is."""
        tape, one = self.tape, self.canceller
        at, long = float(tape.at or 0.0), (PARTS + 1) * HOP
        late = one.slipped(mic, tape.read(at - long - SLIP, long + len(mic) + 2 * SLIP, 0.0))
        if late is not None:
            tape.at = at - late
            one.recall(tape.read(at - late - long, long, 0.0))
            self._straight, self._by = 0, 0.0
        if late is not None or at > float(tape.began or 0) + RATE:
            tape.began = None

    def _in_time(self, count: int, arrived: float) -> None:
        """A block is as old as the newest that ever came in just in time; the others were only held up."""
        tape = self.tape
        want = tape.place(arrived) - count
        if tape.at is None:
            tape.at = want
        self._off.append(tape.at - want)
        off = max(self._off)
        if len(self._off) == 10 and off > 0.001 * RATE and (self._again or not self.canceller.steps):
            tape.at -= off
        elif len(self._off) == 40 and (abs(off) > 0.1 * RATE or (off < -0.005 * RATE and self._still > 20)):  # a little ahead does no harm
            if abs(off) > 0.1 * RATE:  # blocks were lost, or the PC slept
                self.canceller.reset()
            tape.at -= off
        else:
            return
        self._off.clear()
