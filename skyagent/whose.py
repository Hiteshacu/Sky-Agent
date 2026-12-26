"""Whose voice is it: the user's, or what is left of the PC's own sound?

A little of what the PC plays stays in the microphone, even after it was taken out (cancel.py). It is faint, but a recogniser reads words from
it: "Next song in the morning". To compare the words is not enough: who says "stop" while a video says "stop" would not be heard. So the sound
is compared: what is left of the PC gets louder and quieter in every band of tones just as what it played did, and the user does not. That
needs no recogniser, and works for words that would be misheard as well."""

from __future__ import annotations

from array import array
from collections.abc import Sequence
from typing import Any

RATE = 16_000
STEP, LENGTH = 160, 400  # samples: a look every hundredth of a second, at 25 thousandths
BANDS = (100, 200, 300, 400, 510, 630, 770, 920, 1080, 1270, 1480, 1720, 2000, 2320, 2700, 3150, 3700, 4400, 5300, 6400, 7700)  # as wide as the ear hears them
AROUND = 15  # looks on each side that are compared together: a third of a second
ALIKE = 0.75  # 1 is the same. Measured: words of the PC 0.92 (95 of 100 above 0.78), of the user 0.28 (95 of 100 below 0.65)
SHORT = 10  # looks: nothing shorter is taken out
MARGIN = 8  # looks beside the user's voice that are left as they are: a word may begin or end softly
LATEST = 12  # looks that the PC's sound may come later than expected: room and reader
CHANGES = 50.0  # less up and down than this in both is only hiss
FLOOR = 30.0  # what is quieter than this counts as silence


def _bands(np: Any, sound: Any) -> Any:
    """How loud each band is at each look, as the ear counts it."""
    looks = max(1, (len(sound) - LENGTH) // STEP + 1)
    sound = np.pad(sound, (0, max(0, looks * STEP + LENGTH - len(sound))))
    pieces = np.lib.stride_tricks.sliding_window_view(sound, LENGTH)[::STEP][:looks] * np.hanning(LENGTH)
    power = np.abs(np.fft.rfft(pieces, 512)) ** 2
    tones = np.fft.rfftfreq(512, 1 / RATE)
    starts = np.searchsorted(tones, BANDS)
    return np.log(np.add.reduceat(power[:, : starts[-1]], starts[:-1], axis=1) + FLOOR)


def _around(np: Any, values: Any) -> Any:
    """The sum of each look and those around it."""
    sums = np.concatenate([np.zeros((1, *values.shape[1:])), np.cumsum(values, 0)])
    at = np.arange(len(values))
    return sums[np.minimum(len(values), at + AROUND + 1)] - sums[np.maximum(0, at - AROUND)]


def likeness(heard: Any, played: Any) -> Any:
    """For each hundredth of a second: how much what was heard goes up and down as what was played, -1 to 1. Both in the size of the
    microphone's numbers. All 0 if the PC plays the user's own voice back ("Listen to this device"): then it comes after it."""
    import numpy as np

    one, two = _bands(np, heard), _bands(np, played)
    count = _around(np, np.ones((len(one), 1)))
    mean, square = _around(np, one), _around(np, one * one)
    spread, tried = (square - mean**2 / count).sum(1), {}

    def compare(by: int) -> tuple[float, Any]:
        other = np.roll(two, by, 0)
        if by > 0:
            other[:by] = two[0]
        elif by < 0:
            other[by:] = two[-1]
        middle = _around(np, other)
        both = (_around(np, one * other) - mean * middle / count).sum(1)
        theirs = (_around(np, other * other) - middle**2 / count).sum(1)
        like = np.where(np.minimum(spread, theirs) > CHANGES, both / np.sqrt(np.maximum(spread * theirs, 1e-9)), 0.0)
        return float(np.maximum(0.0, like - 0.5).sum()), like

    for by in range(-LATEST, LATEST + 1, 2):
        tried[by] = compare(by)
    best = max(tried, key=lambda by: tried[by][0])
    for by in (best - 1, best + 1):
        tried[by] = compare(by)
    best = max(tried, key=lambda by: tried[by][0])
    return tried[best][1] if best >= -2 else np.zeros(len(one))


def only_the_user(blocks: Sequence[array[int]], played: Sequence[Any]) -> list[array[int]]:
    """The same blocks, and silence where only the PC was. ``played``: what the PC played at each block (-1 to 1), None if that is not known."""
    if not any(one is not None and len(one) and max(one.max(), -one.min()) > 1e-4 for one in played):
        return list(blocks)
    import numpy as np

    heard = np.concatenate([np.frombuffer(block, np.int16) for block in blocks])
    out = np.concatenate([np.zeros(len(block)) if one is None else one for block, one in zip(blocks, played, strict=True)])
    pc = np.concatenate([[False], likeness(heard.astype(float), out * 32768.0) > ALIKE, [False]])
    turns = np.flatnonzero(pc[1:] != pc[:-1])
    if not len(turns):
        return list(blocks)
    left, looks = heard.copy(), len(pc) - 2
    for first, last in zip(turns[::2], turns[1::2], strict=True):
        first = 0 if first < 2 * AROUND else first + MARGIN  # at both ends a look sees only half of what is around it
        last = looks + LENGTH if last > looks - 2 * AROUND else last - MARGIN
        if last - first >= SHORT:
            left[first * STEP : last * STEP] = 0
    ends = np.cumsum([len(block) for block in blocks])
    return [array("h", left[end - len(block) : end].tobytes()) for block, end in zip(blocks, ends, strict=True)]
