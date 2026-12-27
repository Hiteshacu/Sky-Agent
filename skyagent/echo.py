"""Music and voices from this PC's own loudspeaker are not the user.

Windows tells how loud the PC plays at this moment. How loud that arrives at the microphone is learnt all the time. What is clearly louder
is the user. If it is not clear, the music is made low for a moment: a singer gets quieter with it, and the user does not. That needs no
knowledge of the room."""

from __future__ import annotations

from collections import deque

HEARD = 0.004  # quieter than this the PC plays nothing
CLEAR = 2.6  # times as loud as the loudspeaker alone: that is somebody in the room
DOUBT = 1.2  # so much louder may be somebody
SURE = 4.0  # times as loud while Sky itself speaks: nothing can be made low then to find out
STILL = 2.0  # so much louder than the low music, while somebody speaks
SETTLE = 3  # blocks until the music has become low
TEST = 8  # blocks in which the voice has to go on then
REST, LONGEST_REST = 40, 160  # blocks until the next test after one that found nobody; each time twice as many
WINDOW = 5  # blocks that are looked at together: the way through the room takes time
ENOUGH = 30  # blocks after which the room is known
FELL, STAYED = 2.0, 1.5  # the music got that much quieter; who has not got quieter with it is that much louder beside it
MOST_LEFT = 0.1  # of the loudspeaker's sound, once the way through the room was learnt from several seconds at once
LESS = 0.6  # so much quieter than before the loudspeaker arrives now: it is being taken out better and better, and what was before counts no more


class Echo:
    """Pure logic: it gets the loudness of the microphone and of the loudspeaker, block by block."""

    def __init__(self) -> None:
        self._out: deque[float] = deque(maxlen=WINDOW + 1)
        self._in: deque[float] = deque(maxlen=WINDOW)
        self._seen: deque[float] = deque(maxlen=300)  # loudness here for one of there, 15 seconds of it
        self.ratio = self._usual_top = 0.0
        self._age = 0
        self._rest = self._misses = 0
        self._before = self._loud_before = 0.0
        self._blocks = 0
        self._sum_in = self._sum_out = 0.0

    def block(self, level: float, out: float, learn: bool) -> None:
        self._in.append(level)
        self._out.append(out)
        self._rest = max(0, self._rest - 1)
        if not (learn and self.playing and len(self._in) == WINDOW and self._mean_out > HEARD):
            return
        self._seen.append(self._now)
        self._age += 1
        if self._age % 10 == 0 or not self.ratio:
            lately = list(self._seen)[-ENOUGH:]
            if self._age > ENOUGH and sorted(lately)[len(lately) // 2] < LESS * self.ratio:
                self._seen = deque((one for one in lately if one < self.ratio), self._seen.maxlen)
            order = sorted(self._seen)
            self.ratio, self._usual_top = order[len(order) // 2], order[int(len(order) * 0.95)]

    def anew(self, levels: list[float], taken: list[float], outs: list[float]) -> None:
        """What was played is taken out far better from now on: how much of it is left, told by the same blocks once more. ``taken``: how loud
        what was taken out is. The user may speak in most of the blocks, so the quieter ones tell it, and it is never more than a part of that."""
        some = [three for three in zip(levels, taken, outs, strict=True) if three[2] > HEARD]
        self.__init__()  # type: ignore[misc]
        if len(some) >= WINDOW:
            left, whole = (sorted(one[at] / one[2] for one in some) for at in (0, 1))
            self.ratio = min(left[len(left) // 4], MOST_LEFT * whole[len(whole) // 2])
            self._usual_top, self._age = 1.6 * self.ratio, ENOUGH
            self._seen.extend([self.ratio] * ENOUGH)

    @property
    def playing(self) -> bool:
        return max(self._out, default=0.0) > HEARD

    @property
    def _mean_out(self) -> float:
        return sum(self._out) / max(1, len(self._out))

    @property
    def _now(self) -> float:
        return sum(self._in) / max(1, len(self._in)) / max(self._mean_out, HEARD)

    @property
    def known(self) -> bool:
        return self._age >= ENOUGH

    @property
    def expected(self) -> float:
        """How loud the microphone would be now with the loudspeaker alone."""
        return self.ratio * max(self._out, default=0.0) if self.playing else 0.0

    def clear(self, level: float, times: float = CLEAR) -> bool:
        return self.known and min(level, sum(self._in) / max(1, len(self._in))) > times * self.expected

    @property
    def maybe(self) -> bool:
        return not self._rest and (not self.known or self._now > max(DOUBT * self.ratio, 1.03 * self._usual_top))

    def still(self, level: float) -> bool:
        return level > STILL * self.expected

    def test(self) -> None:
        self._before, self._loud_before, self._blocks = self._now, self._mean_out, 0
        self._sum_in = self._sum_out = 0.0

    def settled(self) -> None:
        """The loud values from before count no more."""
        last = self._out[-1] if self._out else 0.0
        self._out.clear()
        self._out.append(last)

    def goes_on(self, level: float, out: float, noise: float) -> bool:
        """The music is low now: is the voice as loud as before?"""
        self._sum_in += max(0.0, level - noise)
        self._sum_out += out
        self._blocks += 1
        if self._loud_before * self._blocks > FELL * self._sum_out and self._sum_in < STAYED * self._before * self._sum_out:
            return False  # it got quieter just as the music did
        usual = min(self._before, self.ratio) if self.known else self._before
        return self._sum_in > 2.2 * usual * self._sum_out

    def was(self, somebody: bool) -> None:
        if somebody:
            self._rest = self._misses = 0
        else:
            self._rest = min(LONGEST_REST, REST * 2**self._misses)
            self._misses = min(self._misses + 1, 5)
