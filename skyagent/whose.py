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
ALIKE = 0.8  # 1 is the same. The user reaches this in 1 of 100 moments, by chance
ALL, LEFT = 0.97, (3.0, 0.2)  # or: before it was cleaned it was so much like the PC, and hardly more of it is left than usual (times), and never more than this
BESIDE = 0.75, 6.0, 0.3  # the same right beside such a stretch, where less is enough
SHORT = 10  # looks: nothing shorter is taken out
MARGIN = 8  # looks beside the user's voice that are left as they are: a word may begin or end softly
LATEST = 12  # looks that the PC's sound may come later than expected: room and reader
ROOMS = 0.0, 0.15, 0.3, 0.5, 0.8  # seconds until the walls have swallowed a sound (60 dB): a cable, a small room, a big one
WHOLE = 0.3  # what is left of a sentence together: so much as it is like the PC, less so much of how loud it still is, is compared with the next line
WORD, BAR = (65, 125), (0.65, 0.5)  # looks, and what is asked of a sentence with so many: "stop" is like anything sooner than a long one, by chance
# Measured with 401 sentences of users: up to 65 looks 0.64, longer ones 0.46; and 0.61 with 76 looks in the first second, when little is taken out yet
HARDLY, LITTLE, EVENLY = 0.15, 0.36, 5.0  # nobody spoke if nowhere more than this is left of what the microphone gave; or than this, if that is not much more than elsewhere
YOUNG = 0.3  # instead of HARDLY in the first seconds: more of the PC is left as long as little is known about the room
FAINT = 0.1  # what is so much less loud than the loudest is only a fan
# Measured: 401 users up to three times quieter than the PC, once the room is known: the least is 0.17. 45 half as loud in the first seconds: 0.33
THERE = 0.003  # what is weaker than this part of the loudest does not count then: a pause, a fan
CHANGES = 50.0  # less up and down than this in both is only hiss
FLOOR = 30.0  # what is quieter than this counts as silence


def _power(np: Any, sound: Any) -> Any:
    """How loud each band is at each look."""
    looks = max(1, (len(sound) - LENGTH) // STEP + 1)
    sound = np.pad(sound, (0, max(0, looks * STEP + LENGTH - len(sound))))
    pieces = np.lib.stride_tricks.sliding_window_view(sound, LENGTH)[::STEP][:looks] * np.hanning(LENGTH)
    power = np.abs(np.fft.rfft(pieces, 512)) ** 2
    starts = np.searchsorted(np.fft.rfftfreq(512, 1 / RATE), BANDS)
    return np.add.reduceat(power[:, : starts[-1]], starts[:-1], axis=1)


def _in_a_room(np: Any, power: Any, seconds: float) -> Any:
    """The same with the echo of the walls, which gets weaker evenly."""
    if not seconds:
        return power
    stays, out, now = 10 ** (-6 * STEP / RATE / seconds), np.empty_like(power), 0.0
    for at, look in enumerate(power):
        out[at] = now = look + stays * now
    return out


def _later(np: Any, looks: Any, by: int) -> Any:
    other = np.roll(looks, by, 0)
    if by > 0:
        other[:by] = looks[0]
    elif by < 0:
        other[by:] = looks[-1]
    return other


def _around(np: Any, values: Any) -> Any:
    """The sum of each look and those around it."""
    sums = np.concatenate([np.zeros((1, *values.shape[1:])), np.cumsum(values, 0)])
    at = np.arange(len(values))
    return sums[np.minimum(len(values), at + AROUND + 1)] - sums[np.maximum(0, at - AROUND)]


def _like(np: Any, one: Any, played: Sequence[Any]) -> tuple[Any, int, int]:
    """For each look: how much this goes up and down as what was played, -1 to 1; in which room, and how many looks later."""
    count = _around(np, np.ones((len(one), 1)))
    mean, square = _around(np, one), _around(np, one * one)
    spread, tried = (square - mean**2 / count).sum(1), {}

    def compare(room: int, by: int) -> float:
        if (room, by) not in tried:
            other = _later(np, played[room], by)
            middle = _around(np, other)
            both = (_around(np, one * other) - mean * middle / count).sum(1)
            theirs = (_around(np, other * other) - middle**2 / count).sum(1)
            like = np.where(np.minimum(spread, theirs) > CHANGES, both / np.sqrt(np.maximum(spread * theirs, 1e-9)), 0.0)
            tried[room, by] = float(np.maximum(0.0, like - 0.5).sum()), like
        return tried[room, by][0]

    late = max(range(-LATEST, LATEST + 1, 2), key=lambda by: compare(0, by))
    late = max((late - 1, late, late + 1), key=lambda by: compare(0, by))
    room = max(range(len(played)), key=lambda one: compare(one, late))
    if room:
        late = max((late - 2, late - 1, late, late + 1), key=lambda by: compare(room, by))
    return tried[room, late][1], room, late


def likeness(heard: Any, played: Any) -> Any:
    """For each hundredth of a second: how much what was heard goes up and down as what was played, -1 to 1. Both in the size of the
    microphone's numbers. All 0 if the PC plays the user's own voice back ("Listen to this device"): then it comes after it."""
    import numpy as np

    out = _power(np, played)
    like, _, late = _like(np, np.log(_power(np, heard) + FLOOR), [np.log(_in_a_room(np, out, room) + FLOOR) for room in ROOMS])
    return like if late >= -2 else np.zeros(len(like))


def _is_pc(np: Any, heard: Any, out: Any, raw: Any, hardly: float = HARDLY) -> Any:
    """For each look: is it only what is left of the PC?"""
    power, played = _power(np, heard), _power(np, out)
    rooms, now = [np.log(_in_a_room(np, played, room) + FLOOR) for room in ROOMS], np.log(power + FLOOR)
    like, room, late = _like(np, now, rooms)
    pc = (like > ALIKE) & (late >= -2)
    before = None
    if raw is not None:
        before = _power(np, raw)
        whole, rest = (_around(np, one.sum(1)) for one in (before, power))
        part = np.sqrt(rest / (whole + FAINT**2 * whole.max() + FLOOR))
        most, usual = np.percentile(part, 95), np.percentile(part[whole > 0.03 * whole.max()], 10) if whole.max() else 0.0
        if late >= -2 and (most < hardly or most < LITTLE and most < EVENLY * usual):
            return np.ones(len(power), bool)
        user = np.flatnonzero(part >= hardly)
        if late >= -2 and len(user) and hardly > HARDLY:  # before the first word and after the last; later on so little is left there that a soft first sound counts more
            pc[: user[0]] = True
            pc[user[-1] + 1 :] = True
        like, room, late = _like(np, np.log(before + FLOOR), rooms)
        left = np.sqrt(_around(np, power.sum(1)) / (_around(np, before.sum(1)) + FLOOR))
        alone = (like > ALL) & (late >= -2)
        if alone.sum() >= 2 * AROUND:
            usual = float(np.percentile(left[alone], 10))  # so much of the PC is left where nobody speaks: before and after a sentence
            pc |= alone & (left < min(LEFT[1], LEFT[0] * usual))
            maybe = pc | (like > BESIDE[0]) & (left < min(BESIDE[2], BESIDE[1] * usual))
            part = np.cumsum(np.diff(maybe, prepend=False))  # each stretch of maybe has its number
            pc = maybe & np.isin(part, part[pc])
    # What is left now, all of it together: a few words say more than one sound.
    rest = np.where(pc, 0.0, power.sum(1))
    there = rest > THERE * rest.max()
    if late >= -2 and there.sum() >= SHORT:
        one = now[there] - now[there].mean(0)
        best = -1.0
        for by in range(-2, LATEST + 1):
            for other in rooms:
                two = _later(np, other, by)[there]
                two = two - two.mean(0)
                best = max(best, float((one * two).sum() / np.sqrt((one**2).sum() * (two**2).sum() + 1e-9)))
        still = 0.0 if before is None else float(np.sqrt(power[there].sum() / (before[there].sum() + FLOOR)))
        if best - WHOLE * still > np.interp(there.sum(), WORD, BAR):
            pc[:] = True
    return pc


def only_the_user(blocks: Sequence[array[int]], played: Sequence[Any], before: Sequence[Any] = (), hardly: float = HARDLY) -> list[array[int]]:
    """The same blocks, and silence where only the PC was. ``played``: what the PC played at each block (-1 to 1), None if that is not known.
    ``before``: the blocks as the microphone gave them (-1 to 1), before the PC's sound was taken out. ``hardly``: nobody spoke if nowhere more than this is left of it."""
    if not any(one is not None and len(one) and max(one.max(), -one.min()) > 1e-4 for one in played):
        return list(blocks)
    import numpy as np

    heard = np.concatenate([np.frombuffer(block, np.int16) for block in blocks])
    out = np.concatenate([np.zeros(len(block)) if one is None else one for block, one in zip(blocks, played, strict=True)])
    raw = np.concatenate([np.zeros(len(block)) if one is None else one for block, one in zip(blocks, before, strict=True)]) if len(before) else None
    is_pc = _is_pc(np, heard.astype(float), out * 32768.0, None if raw is None else raw * 32768.0, hardly)
    pc = np.concatenate([[False], is_pc, [False]])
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
