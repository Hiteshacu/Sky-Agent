"""The PC's own sound taken out of a real microphone stream, on real Windows with a real (or virtual) sound card:

    python practice/real_sound.py [--lower] [--room] [--starts]

--lower: the PC's voice gets quiet for a moment when Sky asks for it, as other programs do in daily use. Without it nothing gets quieter, which is harder.
--room: the microphone hears it as in a room, with the echo of the walls and a fan. A virtual cable has no walls, and is easier.
--starts: nobody speaks at all. The listening begins anew again and again, as for the first time, and each piece of the PC's voice that is
taken for the user is explained: when it was, how loud, and how much it is like what was played.
A Windows voice talks out of the loudspeaker all the time, and the microphone hears it: here through a virtual cable, on a desk through the
air. Another Windows voice gives commands; they are added to the microphone's blocks, because nobody sits in front of this PC. Everything else is
real: what Windows plays, both clocks, the timing, the listener, the recognition. Needs a loudspeaker and a microphone that hears it."""

import sys
import tempfile
import threading
import time
import wave
from array import array
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from skyagent import cancel, ears, instant, played, sound, voice, whose  # noqa: E402

SAY = ["open the calculator", "what time is it", "take a screenshot", "scroll down", "open the settings", "next song", "make it louder", "open my downloads folder"]
TALK = "The first people who came to this valley built their houses near the river. In the morning they went down to the water. " \
       "You can open the door and close the window when the summer is over. My father used to say that every new day is a gift. "


def said(text: str, which: int) -> np.ndarray:
    """What one of the voices of Windows says, 16,000 samples a second."""
    import comtypes.client

    path = Path(tempfile.gettempdir()) / f"sky-said-{which}.wav"
    stream, speaker = comtypes.client.CreateObject("SAPI.SpFileStream"), comtypes.client.CreateObject("SAPI.SpVoice")
    stream.Format.Type = 18  # 16 kHz, 16 bit, mono
    stream.Open(str(path), 3)
    voices = speaker.GetVoices()
    speaker.Voice = voices.Item(which % voices.Count)
    speaker.AudioOutputStream = stream
    speaker.Speak(text)
    stream.Close()
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(float)


class Room:
    """What a cable gives, as it would sound in a room: straight from the loudspeaker, then from the walls for 0.4 seconds, always weaker."""

    def __init__(self, seed: int = 2) -> None:
        self.chance = np.random.default_rng(seed)
        n = int(0.4 * cancel.RATE)
        way = self.chance.standard_normal(n) * np.exp(-np.arange(n) / cancel.RATE * 15)
        way[0] = np.sqrt((way[1:] ** 2).sum()) * 1.5
        self.way = way / np.sqrt((way**2).sum())
        self.rest = np.zeros(n - 1)

    def __call__(self, near: array) -> array:
        heard = np.convolve(np.frombuffer(near, np.int16).astype(float), self.way)
        heard[: len(self.rest)] += self.rest
        self.rest = heard[len(near) :]
        return array("h", np.clip(heard[: len(near)] + 25 * self.chance.standard_normal(len(near)), -32768, 32767).astype(np.int16).tobytes())


def rms(x: Any) -> float:
    return float(np.sqrt(np.mean(np.square(np.asarray(x, float)))) + 1e-9)


def timing(pieces: list[tuple[float, float, np.ndarray]], blocks: list[tuple[float, float, np.ndarray]]) -> None:
    """How the two streams really came in: steps, gaps, and by how much the microphone is behind the tape."""
    def spread(x: Any) -> str:
        return " ".join(f"{v:.1f}" for v in np.percentile(np.asarray(x) * 1000, [0, 5, 50, 95, 100]))

    when, sizes = np.array([p[0] for p in pieces]), np.array([len(p[2]) for p in pieces])
    came, arrived = np.array([p[1] for p in pieces]), np.array([b[0] for b in blocks])
    ends = when + sizes / cancel.RATE
    print(f"tape: {len(pieces)} pieces, {sizes.sum() / cancel.RATE:.1f} s of sound in {ends[-1] - when[0]:.1f} s; step ms {spread(np.diff(when))}; jump between pieces ms {spread(when[1:] - ends[:-1])}; late ms {spread(came - ends)}")
    print(f"microphone: {len(blocks)} blocks, {len(blocks) * voice.BLOCK / cancel.RATE:.1f} s of sound in {arrived[-1] - arrived[0]:.1f} s; step ms {spread(np.diff(arrived))}")
    whole = np.zeros(int((ends[-1] - when[0] + 2) * cancel.RATE))
    for w, (_, _, piece) in zip(when, pieces, strict=True):
        at = int(round((w - when[0]) * cancel.RATE))
        whole[at : at + len(piece)] = piece
    joined, room = np.concatenate([p[2] for p in pieces]), 12000
    for tape, how in ((whole, "by its times"), (joined, "joined")):
        found = []
        for k in range(20, len(blocks) - 40, max(1, len(blocks) // 14)):
            near = np.concatenate([b[2] for b in blocks[k : k + 30]]).astype(float)
            at = int((arrived[k] - when[0]) * cancel.RATE) - voice.BLOCK
            far = tape[max(0, at - room) : at + len(near) + room]
            if at < room or len(far) < len(near) + 2 * room or rms(near) < 20 or rms(far) < 1e-4:
                continue
            size = 1 << 18
            like = np.fft.irfft(np.fft.rfft(far, size) * np.conj(np.fft.rfft(near, size)), size)[: 2 * room + 1]
            best = int(np.abs(like).argmax())
            part = far[best : best + len(near)]
            found.append(f"{(room - best) / 16:.1f}/{like[best] / np.linalg.norm(part) / np.linalg.norm(near):.3f}")
        print(f"microphone behind the tape ({how}), ms / likeness:", " ".join(found))
    # Where the reader stood, and where the microphone's sound really is on the tape, in samples; both counted, not timed.
    read, near, true = np.array([b[1] for b in blocks]), np.concatenate([b[2] for b in blocks]).astype(float), []
    for k in range(20, len(blocks) - 20, 10):
        part, at = near[k * voice.BLOCK : k * voice.BLOCK + 4000], int(read[k])
        far = joined[max(0, at - 3000) : at + 7000]
        if at < 3000 or len(far) < 10000 or rms(part) < 200 or rms(far) < 1e-3:
            continue
        like = np.fft.irfft(np.fft.rfft(far, 1 << 14) * np.conj(np.fft.rfft(part, 1 << 14)), 1 << 14)[:6001]
        best = int(np.abs(like).argmax())
        true.append((k, at - 3000 + best - k * voice.BLOCK, best - 3000, like[best] / np.linalg.norm(part) / np.linalg.norm(far[best : best + 4000])))
    print("the reader against the block count:", " ".join(f"{v:.0f}" for v in (read - np.arange(len(blocks)) * voice.BLOCK)[::40]))
    print("block: place on the tape less the count / less the reader / likeness:", " ".join(f"{k}:{a}/{b}/{c:.3f}" for k, a, b, c in true[::4]))
    if not true:
        return
    steady = float(np.median([a for _, a, _, _ in true]))
    for how, places in (("as read", read), ("steady", np.arange(len(blocks)) * voice.BLOCK + steady - 80)):
        filt, before, after = cancel.Canceller(), [], []
        for k in range(len(blocks)):
            spots = places[k] + np.arange(voice.BLOCK)
            if spots[0] < 100 or spots[-1] > len(joined) - 100:
                continue
            first = int(spots[0]) - 40
            mic = blocks[k][2]
            out = filt.clean(array("h", mic.tobytes()), cancel.between(np, joined[first : first + voice.BLOCK + 80], spots - first))
            before.append(rms(mic))
            after.append(rms(out))
        gone = 20 * np.log10(np.array(before) / np.array(after))
        print(f"the filter alone, reader {how}: dB less, every 5 s:", " ".join(f"{np.median(gone[i : i + 100]):.0f}" for i in range(0, len(gone), 100)), f"; apart {filt.apart * 1e6:.0f}")


def explain(began: float, blocks: list[array], played_: list[Any], raw: list[np.ndarray], cleaner: Any) -> None:
    """Every quarter of a second of a piece: how loud it was before and after the PC was taken out, what was played, and the likeness of both."""
    out = np.concatenate([np.zeros(voice.BLOCK) if one is None else one for one in played_]) * 32768
    heard, before = np.concatenate([np.frombuffer(one, np.int16) for one in blocks]).astype(float), np.concatenate(raw).astype(float)
    now, plain = whose.likeness(heard, out), whose.likeness(before, out)
    print(f"  from second {began:.1f}, {len(heard) / cancel.RATE:.1f} s long; place of the echo {cleaner.canceller.late}, after {cleaner.canceller.steps} steps; not known what was played in {sum(one is None for one in played_)} of {len(blocks)} blocks")
    for i in range(0, len(heard) - 1600, 4000):
        a, b = slice(i, i + 4000), slice(i // whose.STEP, (i + 4000) // whose.STEP)
        print(f"  {i / cancel.RATE:.2f}: before {rms(before[a]):.0f}, after {rms(heard[a]):.0f}, played {rms(out[a]):.0f}; likeness {np.median(now[b]):.2f}, before it was cleaned {np.median(plain[b]):.2f}")


def starts(hearing: ears.Ears, times: int = 8, seconds: float = 11.0) -> int:
    """How often is the PC taken for the user right after the start?"""
    wrong = 0
    clean, only = cancel.Cleaner.block, voice.only_the_user
    raw: list[np.ndarray] = []
    last: dict[str, Any] = {}

    def block(self: cancel.Cleaner, near: array, arrived: float) -> Any:
        near = last["room"](near) if last["room"] else near
        raw.append(np.frombuffer(near, np.int16).copy())
        last["cleaner"] = self
        return clean(self, near, arrived)

    def noted(blocks: list[array], played_: list[Any], before: list[Any]) -> list[array]:
        last["piece"] = (len(raw), list(blocks), list(played_))
        return only(blocks, played_, before)

    cancel.Cleaner.block, voice.only_the_user = block, noted  # type: ignore[assignment, method-assign]
    for n in range(times):
        raw.clear()
        last["room"] = Room(n) if "--room" in sys.argv else None
        got: list[tuple[bytes, Any, Any]] = []
        listener = voice.Listener(lambda data, got=got: got.append((data, last["piece"], last["cleaner"])), lambda reason: None, speech=ears.speech_detector(), playing=sound.level, played=played.Played(), room={})
        listener.start()
        time.sleep(seconds)
        listener.stop()
        time.sleep(0.6)
        texts = [hearing.readings(array("h", data[44:])) for data, _, _ in got]
        wrong += any(texts)
        print(f"start {n + 1}: heard {len(got)}, read {texts}", flush=True)
        for _, (count, blocks, sounds), cleaner in got:
            explain((count - len(blocks)) * voice.BLOCK_SECONDS, blocks, sounds, raw[count - len(blocks) : count], cleaner)
    cancel.Cleaner.block, voice.only_the_user = clean, only  # type: ignore[method-assign]
    print(f"nobody spoke, and words were heard in {wrong} of {times} starts")
    return 0


def main() -> int:
    import comtypes
    import sounddevice as sd

    comtypes.CoInitialize()
    print("sound card:", sound.volume(), "%;", [d["name"] for d in sd.query_devices()][:12])
    if sound.volume() is None:
        print("There is no sound card here: nothing to test.")
        return 0
    ears.download(ears.best_model())
    hearing = ears.Ears()
    hearing.load()
    talk = np.tile(said(TALK, 0), 24)
    talk *= 6000 / rms(talk)
    commands = [said(text, 1) for text in SAY]
    sound.set_volume(100)

    # 1. Is the tape what was played?
    record = played.Played().start()
    time.sleep(1.0)
    print("loopback:", record.why or "open")
    loud = np.repeat(np.clip(talk, -32000, 32000) / 32768, 3)[: 48000 * 240]
    gain, place = {"now": 1.0, "want": 1.0}, [0]

    def give(out: Any, frames: int, _time: Any, _status: Any) -> None:
        part = loud[place[0] : place[0] + frames]
        out[:] = 0
        out[: len(part), 0] = part * np.linspace(gain["now"], gain["want"], frames)[: len(part)]
        gain["now"] = gain["want"]
        place[0] += frames

    speaker = sd.OutputStream(48000, channels=1, dtype="float32", callback=give)
    speaker.start()
    time.sleep(3.0)
    tape = record.tape
    print(f"on the tape after 3 s: {len(tape.sound) / cancel.RATE:.1f} s, loudness {rms(tape.sound[-cancel.RATE:]):.4f}; its end is {1000 * (time.perf_counter() - tape.until):.0f} ms old")
    if rms(tape.sound[-cancel.RATE:]) < 1e-4:
        print("NOTHING arrived on the tape.")
        return 1
    record.stop()
    if "--starts" in sys.argv:
        return starts(hearing)

    # 2. The listener with it.
    levels: list[tuple[float, float, float]] = []
    clean = cancel.Cleaner.block
    queue: list[np.ndarray] = []
    course: list[tuple[float, float, bool, bool, bool]] = []
    silenced: list[tuple[float, float, Any]] = []  # sentences that were taken for the PC's
    state = {"user": 0.0, "blocks": 0, "ears": []}
    walls = Room() if "--room" in sys.argv else None

    def block(self: cancel.Cleaner, near: array, arrived: float) -> Any:
        near = walls(near) if walls else near
        if gain["now"] == gain["want"] == 1.0:  # the user speaks as loud as the PC does when it is not made low
            state["ears"].append(rms(near))
        state["blocks"] += 1
        user = queue.pop(0) if queue else None
        if user is not None:
            level = np.median(state["ears"][-100:] or [1200]) / 1200
            near = array("h", np.clip(np.frombuffer(near, np.int16) + user * level, -32768, 32767).astype(np.int16).tobytes())
        t = time.perf_counter()
        got = clean(self, near, arrived)
        if got and user is None:
            levels.append((rms(near), rms(got[0]), time.perf_counter() - t))
        state["cleaner"] = self
        course.append((rms(near), rms(got[0]) if got else -1.0, user is not None, gain["want"] < 1, bool(self.mended)))
        return got

    cancel.Cleaner.block = block  # type: ignore[method-assign]
    end = voice.Segmenter.finish

    def finish(self: voice.Segmenter) -> array | None:
        whole, voiced = voice._joined(self._blocks), self._voiced
        got = end(self)
        if voiced * voice.BLOCK_SECONDS >= voice.MIN_SPEECH and got is None:
            silenced.append((len(course) * voice.BLOCK_SECONDS, len(whole) / voice.SAMPLE_RATE, hearing.readings(whole)[:1]))
        return got

    voice.Segmenter.finish = finish  # type: ignore[method-assign]
    pieces: list[tuple[float, float, np.ndarray]] = []
    blocks: list[tuple[float, float, np.ndarray]] = []
    put, take = cancel.Tape.put, clean

    def noted(self: cancel.Tape, piece: Any, when: float) -> None:
        pieces.append((when, time.perf_counter(), np.asarray(piece, np.float32)))
        put(self, piece, when)

    def seen(self: cancel.Cleaner, near: array, arrived: float) -> Any:
        got = take(self, near, arrived)
        blocks.append((arrived, float(self.tape.at or 0) - len(near), np.frombuffer(near, np.int16).copy()))
        return got

    cancel.Tape.put = noted  # type: ignore[method-assign]
    clean = seen
    heard: list[tuple[float, bytes]] = []
    room: dict[str, Any] = {}

    lowered: list[bool] = []

    def quiet(on: bool) -> None:
        if "--lower" in sys.argv:
            gain["want"] = sound.LOW if on else 1.0
            lowered.append(on)

    def listen() -> voice.Listener:
        listener = voice.Listener(lambda data: heard.append((time.monotonic(), data)), lambda reason: print("ended:", reason), speech=ears.speech_detector(), playing=sound.level, played=played.Played(), room=room, quiet=quiet)
        listener.start()
        return listener

    def say_all() -> int:
        right = 0
        for text, wave_ in zip(SAY, commands, strict=True):
            before = len(heard)
            wave_ = wave_ * 1200 / rms(wave_[np.abs(wave_) > 300])
            wave_ = np.concatenate([wave_, np.zeros(-len(wave_) % voice.BLOCK)])
            queue.extend(wave_.reshape(-1, voice.BLOCK))
            time.sleep(len(wave_) / voice.SAMPLE_RATE + 4)
            texts = [t for _, data in heard[before:] for t in hearing.readings(array("h", data[44:]))]
            wants = instant.parse(text)
            fits = any(instant.parse(t) == wants or t.lower().strip(".!? ") == text for t in texts)
            right += fits
            print("right" if fits else "WRONG", "|", text, "|", texts, flush=True)
        return right

    listener = listen()
    time.sleep(20)  # it learns the way from the loudspeaker to the microphone; the first commands still come in the middle of that
    alone = len(heard)
    early = [t for _, data in heard for t in hearing.readings(array("h", data[44:]))[:1]]
    right = say_all()
    listener.stop()
    first, count = len(levels), len(blocks)
    time.sleep(3)
    print("the microphone was off, and is on again:")
    began, listener = len(heard), listen()
    time.sleep(4)
    alone += len(heard) - began
    later = say_all()
    listener.stop()
    speaker.stop()
    start = [20 * np.log10(np.median([a for a, _, _ in levels[i : i + 40]]) / (np.median([b for _, b, _ in levels[i : i + 40]]) + 1e-9)) for i in range(0, min(first, 800) - 39, 40)]
    print("dB less from the first start on, every 2 s:", " ".join(f"{x:.0f}" for x in start))
    after = [20 * np.log10(np.median([a for a, _, _ in levels[i : i + 20]]) / (np.median([b for _, b, _ in levels[i : i + 20]]) + 1e-9)) for i in range(first, min(first + 200, len(levels)), 20)]
    print("dB less in each of the first seconds after that:", " ".join(f"{x:.0f}" for x in after))
    print("heard before anybody spoke:", early, "; the voice was lowered", sum(lowered), "times")
    print("taken for the PC's own voice (second, length, words):", [(round(a, 1), round(b, 1), c) for a, b, c in silenced])
    print("second by second: before/after, u: the user speaks, l: made low, m: cleaned once more")
    for i in range(0, len(course) - 19, 20):
        part = course[i : i + 20]
        print(f"{i // 20}:{np.median([a for a, *_ in part]):.0f}/{np.median([b for _, b, *_ in part]):.0f}" + "".join(c for c, k in zip("ulm", (2, 3, 4), strict=True) if any(one[k] for one in part)), end=" ")
    print()
    del levels[first:], pieces[count * 5 :], blocks[count:]
    timing(pieces, blocks)
    if not levels:
        print("WRONG: nothing was cleaned:", listener.played.why)
        return 1
    half = levels[len(levels) // 3 :]
    gone = 20 * np.log10(np.median([a for a, _, _ in half]) / np.median([b for _, b, _ in half]))
    cleaner = state["cleaner"]
    print(f"heard while only the PC spoke: {alone}; commands right {right}/{len(SAY)}, after switching the microphone off and on {later}/{len(SAY)}; echo {np.median([a for a, _, _ in half]):.0f} -> {np.median([b for _, b, _ in half]):.0f}, {gone:.0f} dB less; "
          f"clocks apart {cleaner.canceller.apart * 1e6:.0f} millionths; {1000 * np.median([c for _, _, c in half]):.1f} ms for each 50 ms, waiting included")
    return 0 if right >= len(SAY) - 1 and later >= len(SAY) - 1 and gone > 10 else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    import os

    os._exit(code)
