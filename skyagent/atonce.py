"""Learns how the loudspeaker sounds at the microphone from several seconds at once, forwards and backwards.

The filter in cancel.py learns as the sound comes in: what was said in the first second meets a filter that knows nothing yet. But a second
later all of that sound is still there. Here the way through the room is found that fits the whole of it, and then the beginning can be cleaned
as well as the end. The user may speak all the time: each moment and each tone counts less, the more of it cannot have come from the PC.
The idea is from papers on learning an echo during double talk: J. Gunther (2012), and Z. Wang et al. (2021), arXiv 2102.08551. The way itself
is taken as a few strong pieces in much silence (it begins somewhere, then it fades); where they are is learnt from the sound as well."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

SIZE, STEP = 512, 256  # samples of a look, and from one to the next
FALLS: tuple[float, ...] = (0.3, 0.1, 0.03, 0.01, 3e-3, 1e-3)  # in each round: how much of the usual loudness counts as unknown; first the loud, then the fine. In bigger steps the search is slow
TURNS, KNOWN = 14, 3  # steps of the search in each round; rounds that are left out if something was found before
SMOOTH = 160  # samples: the way is as strong as it is around there
QUIET = (3e-4) ** 2 * SIZE / 2  # what is less loud than this says nothing
PLACES, WINDOW = 800, 4000  # samples: how far a place may have moved, and how much is compared for that
FINE = 80  # samples: a move is looked for this exactly
PART = 0.2  # of a sample: less is only a mistake in measuring
MOVED = 24  # samples: less is no move, but only another wall that sounds louder
SURER = 0.12  # by how much two places have to explain the sound better than one, for each second on the shorter side of the move


def _good(count: int) -> int:
    """The next length for which the Fourier transform is quick."""
    two = 1 << (count - 1).bit_length()
    return min(size for size in (two, two // 8 * 5, two // 4 * 3) if size >= count)


def _around(np: Any, power: Any) -> Any:
    """The middle of three looks and five tones."""
    three = power.copy()
    three[1:] += power[:-1]
    three[:-1] += power[1:]
    sums = np.cumsum(np.pad(three, ((0, 0), (3, 2))), axis=1)
    return (sums[:, 5:] - sums[:, :-5]) / 15


def way(mic: Any, played: Any, long: int, start: Any = None, hole: tuple[int, int] = (0, 0)) -> tuple[Any, Any]:
    """The way from the loudspeaker to the microphone, ``long`` samples: ``mic`` is ``played`` through it, and the user, and a fan.
    ``played`` ends with ``mic`` and may begin earlier: what was played before still sounds.
    ``hole``: samples of ``mic`` between these two are not known.
    ``start``: what was found with less of the sound. And for each of its samples how far off it may be (squared)."""
    import numpy as np

    mic, played, count, early = mic.astype(np.float32), played.astype(np.float32), len(mic), len(played) - len(mic)
    size, shape = _good(early + count + long), np.sin(np.pi * (np.arange(SIZE, dtype=np.float32) + 0.5) / SIZE)
    source, nothing = np.fft.rfft(played, size), np.zeros(early, np.float32)

    def looks(sound: Any) -> Any:
        padded = np.concatenate([np.zeros(STEP, np.float32), sound, np.zeros(SIZE, np.float32)])
        return np.fft.rfft(np.lib.stride_tricks.sliding_window_view(padded, SIZE)[::STEP][: count // STEP + 2] * shape, axis=1)

    def sound(of: Any) -> Any:
        pieces = np.fft.irfft(of, axis=1) * shape
        whole = np.zeros((len(pieces) + 1) * STEP, np.float32)
        whole[:-STEP] += pieces[:, :STEP].ravel()
        whole[STEP:] += pieces[:, STEP:].ravel()
        return whole[STEP : STEP + count]

    def through(one: Any) -> Any:
        return np.fft.irfft(source * np.fft.rfft(one, size), size)[early : early + count]

    def back(rest: Any) -> Any:
        return np.fft.irfft(np.conj(source) * np.fft.rfft(np.concatenate([nothing, rest]), size), size)[:long]

    at, known = np.arange(count // STEP + 2) * STEP, np.ones(count, np.float32)
    whole = (at + STEP <= hole[0]) | (at - STEP >= hole[1]) | (hole[0] == hole[1])
    known[hole[0] : hole[1]] = 0
    loud = _around(np, np.abs(looks(played[early:])) ** 2)
    usual = np.convolve(np.pad((np.abs(looks(mic)) ** 2)[whole].mean(0), 8, "edge"), np.ones(17, np.float32) / 17, "valid")
    near = np.hanning(SMOOTH + 2)[1:-1].astype(np.float32)
    near /= near.sum()
    found = np.zeros(long, np.float32) if start is None else start.astype(np.float32)
    strong: Any = np.full(long, 10 / long, np.float32)
    falls = FALLS
    if start is not None:
        strong, falls = np.convolve(found**2, near, "same") + float((found**2).max()) * 1e-3 + 1e-9, FALLS[KNOWN:]
    for fall in falls:
        rest = (mic - through(found)) * known
        counts = SIZE / 2 / (_around(np, np.abs(looks(rest)) ** 2) + usual * fall + QUIET)  # what cannot have come from the PC counts less
        counts[~whole] = 0
        each = float((counts * loud).sum()) / (STEP + 1)
        left = back(sound(counts * looks(rest))) - found / strong
        doubt = 1 / (each + 1 / strong)
        more, ahead = np.zeros(long, np.float32), doubt * left
        good = float(left @ ahead)
        for _ in range(TURNS):  # conjugate gradients
            after = back(sound(counts * looks(through(ahead)))) + ahead / strong
            far = good / (float(ahead @ after) + 1e-30)
            more, left = more + far * ahead, left - far * after
            better = doubt * left
            good, before = float(left @ better), good
            ahead = better + good / (before + 1e-30) * ahead
        found = found + more
        strong = np.convolve(np.pad(found**2 + doubt, (SMOOTH // 2, SMOOTH - 1 - SMOOTH // 2), "edge"), near, "valid") + 1e-12
    return found, doubt


def moved(mic: Any, played: Any, most: int) -> tuple[int, float]:
    """Windows loses a few hundredths of a second of the microphone's sound at times. From which sample on is everything at another place, and
    by how many samples later does the PC's sound come from there on? (0, 0) if nothing moved. ``most``: the latest an echo begins."""
    import numpy as np

    size, reach, rows = _good(2 * WINDOW + most), most, []
    looks = range(0, len(mic) - WINDOW + 1, WINDOW // 2)
    for at in looks:
        one = np.fft.rfft(mic[at : at + WINDOW], size)
        two = np.fft.rfft(np.concatenate([np.zeros(max(0, reach - at)), played[max(0, at - reach) : at + WINDOW]]), size)
        both = np.conj(two) * one
        like = np.fft.irfft(both / (np.sqrt(np.abs(both)) * np.sqrt(np.abs(both).mean() + 1e-20) + 1e-20), size)
        like = np.concatenate([like[-reach:], like[:1]])  # place 0 is last: it comes as many samples later as it is before that, less reach
        rows.append(like / (np.sqrt((like**2).sum()) + 1e-12))
    if len(rows) < 4:
        return 0, 0
    signs = np.array(rows)
    table = np.abs(signs)
    table = np.maximum(table, np.maximum(np.roll(table, 1, 1), np.roll(table, -1, 1)))
    first = np.cumsum(table, 0)
    last = first[-1] - first
    one = first[-1].max()
    best = max(range(1, len(rows) - 2), key=lambda cut: first[cut].max() + last[cut].max())
    old, new = int(first[best].argmax()), int(last[best].argmax())
    short = min(best + 1, len(rows) - 1 - best) * WINDOW / 2 / 16000
    if abs(new - old) < MOVED or abs(new - old) > PLACES or first[best].max() + last[best].max() - one < SURER * short / (WINDOW / 2 / 16000):
        return 0, 0
    # Both sides went through the same room. So by how much one has to be moved to be most like the other tells it far better than one peak.
    one, two = signs[: best + 1].sum(0), signs[best + 1 :].sum(0)
    bits = _good(2 * len(one))
    like = np.fft.irfft(np.fft.rfft(two, bits) * np.conj(np.fft.rfft(one, bits)), bits)
    by = max(range(new - old - 3, new - old + 4), key=lambda move: like[move])
    left, here, right = (float(like[by + move]) for move in (-1, 0, 1))
    part = 0.5 * (left - right) / (left - 2 * here + right - 1e-12)
    return int(looks[best]) + WINDOW * 3 // 4, by + (part if abs(part) > PART else 0.0)


def cut(mic: Any, before: Any, after: Any, about: int) -> int:
    """From which sample on is ``mic`` more like ``after`` than like ``before``? ``about``: where that was thought to be."""
    import numpy as np

    low, high = max(0, about - WINDOW), min(len(mic), about + WINDOW)
    high -= (high - low) % FINE
    one, two = (((mic - of)[low:high].reshape(-1, FINE) ** 2).sum(1) for of in (before, after))
    better = (one - two) / (one + two + FINE * 1e-6)
    return low + FINE * int(np.argmin(np.concatenate([[0.0], np.cumsum(better)])))


__all__: Sequence[str] = ("cut", "moved", "way")
