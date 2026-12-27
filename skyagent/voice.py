"""Hands-free listening (speech is cut into sentences by silence) and spoken replies."""

from __future__ import annotations

import contextlib
import io
import queue
import threading
import time
import wave
from array import array
from collections import deque
from collections.abc import Callable, Iterator
from operator import mul
from typing import Any

from .cancel import MENDED, Canceller, Cleaner
from .echo import SETTLE, SURE, TEST, Echo
from .whose import HARDLY, YOUNG, only_the_user

SAMPLE_RATE = 16_000
BLOCK = 800  # 50 ms
BLOCK_SECONDS = BLOCK / SAMPLE_RATE
PRE_ROLL, MORE = 9, 18  # blocks kept from before speech started, so first sounds are not cut; and as long as the PC's sound was only just learnt
START_BLOCKS = 3  # this many loud blocks in a row start an utterance
END_SILENCE = 0.8  # seconds of quiet that end it, unless the words so far say otherwise
CHECK_AT = (6, 9, 12)  # after this many quiet blocks (0.3 s, 0.45 s, 0.6 s) the words so far are looked at
MIN_SPEECH = 0.2  # shorter sounds (clicks, coughs) are dropped; a quick "stop" is about 0.25 s
MAX_UTTERANCE = 45.0
MIN_LEVEL = 220.0
DEAD_AFTER = 5.0  # seconds
SILENT = 4.0  # seconds without anything from the microphone, not even quiet: it is gone
RETRY, COMES_BACK = 2.0, 900.0  # seconds between two tries to find it again, and after which that ends
FAINT = 25.0  # quieter than this is nothing at all, whatever the speech detector says
KEEP_LOW = 60  # blocks (3 s)
PARTLY_EVERY = 10  # blocks (0.5 s)


class Segmenter:
    """Finds utterances in a stream of audio blocks. Pure logic, no microphone."""

    def __init__(self, speech: Callable[[array[int]], bool] | None = None, echo: Echo | None = None) -> None:
        self.speech = speech  # tells speech from other sounds; without it, only loudness counts
        self.echo = echo or Echo()  # what this PC plays itself is not the user
        self.testing = 0  # blocks until it is known whether that was somebody, or only the music
        self._proof = 0
        self.wants_quiet = False  # the music should be low now
        self._keep = 0  # blocks for which it stays low after a sentence: what comes next is heard from its first word
        self.noise = 90.0
        self.active = False
        self._recent: deque[array[int]] = deque(maxlen=MORE)
        self._blocks: list[array[int]] = []
        self._played: list[Any] = []  # at each of these blocks: what the PC played, and what the microphone gave before that was taken out; None if not known
        self._voices: list[bool] = []  # was a voice in it?
        self._before: deque[tuple[Any, bool]] = deque(maxlen=MORE)  # the same for the blocks before the start
        self._past: deque[tuple[float, bool]] = deque(maxlen=MENDED)  # how loud the PC played at the newest blocks, and whether that was Sky itself
        self._given = MENDED  # blocks since the last sentence that was given away
        self._again = False  # the newest blocks are gone through once more
        self._ready: list[array[int]] = []  # sentences that were found so
        self.cleaner: Cleaner | None = None  # who takes the PC's sound out of the blocks
        self._loud = 0  # consecutive loud blocks before the start
        self._voiced = 0
        self._quiet = 0
        self._top = 0.0  # how loud this speaker is: much quieter sounds are not theirs
        self.end_silence = END_SILENCE
        self.level = 0.0  # of the last block

    @property
    def check_now(self) -> bool:
        """The speaker has just paused: a good moment to see whether the command is complete."""
        return self.active and not self.testing and self._quiet in CHECK_AT and self._voiced * BLOCK_SECONDS >= MIN_SPEECH

    @property
    def quiet_seconds(self) -> float:
        return self._quiet * BLOCK_SECONDS

    def so_far(self) -> array[int]:
        """The words so far; nothing if all of it was the PC's own voice."""
        try:
            played, before = zip(*(one or (None, None) for one in self._played), strict=True)
            blocks = only_the_user(self._blocks, played, before, YOUNG if self.cleaner and self.cleaner.young else HARDLY)
        except Exception:  # noqa: BLE001 - rather a word too many than none
            blocks = self._blocks
        said = sum(voice and (block is whole or any(block)) for voice, block, whole in zip(self._voices, blocks, self._blocks, strict=True))
        return _joined(blocks) if said * BLOCK_SECONDS >= MIN_SPEECH else array("h")

    def mend(self, blocks: list[tuple[array[int], Any]], anew: bool = False) -> None:
        """The last blocks once more, cleaned better; and what the PC played at each. ``anew``: nothing was known about the room until now.
        So all that was decided about these blocks was decided with the PC's sound in them, and is decided once more."""
        if anew:
            return self._from_there(blocks)
        count = min(len(blocks), len(self._blocks) or len(self._recent))
        for at in range(-count, 0):
            block, played = blocks[at]
            if self._blocks:
                self._blocks[at], self._played[at] = block, played
            else:
                self._recent[at], self._before[at] = block, (played, self._before[at][1])

    def _from_there(self, blocks: list[tuple[array[int], Any]]) -> None:
        count = min(len(blocks), len(self._past), self._given)
        if not count:
            return
        blocks, past = blocks[-count:], list(self._past)[-count:]
        keep, low = self._keep, self.wants_quiet
        self.reset()
        self.noise = min(self.noise, 90.0)
        self.echo.anew([_loudness(block) for block, _ in blocks], [_taken(block, played) for block, played in blocks], [out for out, _ in past])
        self._again = True
        for (block, played), (out, itself) in zip(blocks, past, strict=True):
            sentence = self.feed(block, out, itself, played)
            if sentence is not None:
                self._ready.append(sentence)
        self._again = False
        self._keep = max(self._keep, keep)
        self.wants_quiet = self.wants_quiet or low and self.active

    @property
    def threshold(self) -> float:
        return max(MIN_LEVEL, self.noise * 2.8)

    @property
    def shown_level(self) -> float:
        """0 to 1 for the picture: measured against this speaker, so that a quiet microphone moves it too."""
        if self.speech is None:
            return float(min(1.0, max(0.0, self.level - self.noise * 1.5) / 2500) ** 0.6)
        return float(min(1.0, self.level / max(200.0, self._top)) ** 0.6) if self.active else 0.0

    @property
    def heard(self) -> bool:
        """Somebody is speaking, and it is not only being found out."""
        return self.active and not self.testing

    def feed(self, block: array[int], out: float = 0.0, itself: bool = False, played: Any = None) -> array[int] | None:
        """Add a block; returns the whole utterance when one has just ended. ``out``: how loud this PC plays now, 0 to 1. ``played``: the sound itself, and the block before that was taken out.
        ``itself``: that is Sky's own voice; only somebody who is clearly there may interrupt it."""
        level = _loudness(block)
        self.level = level
        if not self._again:
            self._past.append((out, itself))
            self._given += 1
            if self._ready:
                if (sentence := self._feed(block, level, out, itself, played)) is not None:
                    self._ready.append(sentence)
                return self._ready.pop(0)
        return self._feed(block, level, out, itself, played)

    def _feed(self, block: array[int], level: float, out: float, itself: bool, played: Any) -> array[int] | None:
        echo = self.echo
        echo.block(level, out, learn=not self.active)
        talks = self.speech(block) if self.speech else None
        loud = level > self.threshold if talks is None else talks and level > max(FAINT, 0.1 * self._top)
        if echo.playing:
            loud = loud and (echo.still(level) if self.active else echo.clear(level, SURE) if itself else echo.clear(level) or echo.maybe)
        self._top = max(self._top * 0.99, level) if self.active else 0.0
        if not self.active:
            self._keep = max(0, self._keep - 1)
            self.wants_quiet = self._keep > 0
            self._recent.append(block)
            self._before.append((played, loud))
            self._loud = self._loud + 1 if loud else 0
            # Follow the room: quickly down, slowly up (so speech does not raise it).
            rate = 0.2 if level < self.noise else 0.02
            self.noise += (level - self.noise) * rate
            if self._loud >= START_BLOCKS:
                self.active = True
                roll = MORE if self._again else PRE_ROLL
                self._blocks = list(self._recent)[-roll:]
                self._played, self._voices = [one for one, _ in list(self._before)[-roll:]], [voice for _, voice in list(self._before)[-roll:]]
                self._voiced, self._quiet = self._loud, 0
                if echo.playing:
                    self.wants_quiet = not echo.known or echo.expected > 0.2 * level  # with headphones nothing has to be low
                    self.testing, self._proof = 0 if self._again or echo.clear(level) or not self.wants_quiet else SETTLE + TEST, 0
                    echo.test()
            return None
        self._blocks.append(block)
        self._played.append(played)
        self._voices.append(loud if talks is not None else level > self.threshold * 0.6)
        if self.testing:
            self.testing -= 1
            if self.testing == TEST:
                echo.settled()
            elif self.testing < TEST:
                self._proof += bool(talks if self.speech else level > self.threshold)
                if echo.goes_on(level, out, self.noise if self.speech is None else 0.0) and self._proof >= 2:
                    self.testing = 0
                    echo.was(somebody=True)
                elif not self.testing:
                    echo.was(somebody=False)
                    self.reset()
                    return None
        # A lower bar while speaking keeps soft word endings.
        if (level > self.threshold * 0.6 and (not echo.playing or echo.still(level))) if talks is None else loud:
            self._voiced += 1
            self._quiet = 0
            self.end_silence = END_SILENCE
        else:
            self._quiet += 1
        if (
            self._quiet * BLOCK_SECONDS >= self.end_silence
            or len(self._blocks) * BLOCK_SECONDS >= MAX_UTTERANCE
        ):
            if self._quiet == 0:  # cut off by length: probably steady noise, so adapt to it
                self.noise = max(self.noise, level * 0.8)
            return self.finish()
        return None

    def better(self) -> None:
        """So soon after the beginning, everything that was heard until now tells more about the room."""
        if self.cleaner and not self._again and self._blocks:
            self.mend(_safely(self.cleaner.better, []))

    def finish(self) -> array[int] | None:
        self.better()
        whole = self.so_far() if self._voiced * BLOCK_SECONDS >= MIN_SPEECH else None
        self._keep = KEEP_LOW if self.wants_quiet and self._blocks else 0
        self.reset()
        if whole:
            self._given = 0
        return whole or None

    def forget(self) -> None:
        self._keep = 0
        self.reset()

    def reset(self) -> None:
        self.active = False
        self.end_silence = END_SILENCE
        self._blocks, self._played, self._voices = [], [], []
        self._recent.clear()
        self._before.clear()
        self._loud = self._voiced = self._quiet = 0
        self._top = 0.0
        self.testing, self.wants_quiet = 0, self._keep > 0


def _loudness(block: array[int]) -> float:
    return float((sum(map(mul, block, block)) / max(len(block), 1)) ** 0.5)


def _taken(block: array[int], played: Any) -> float:
    """How loud what was taken out of this block is."""
    if not played or played[1] is None:
        return 0.0
    rest = played[1] * 32768 - block
    return float((rest @ rest / max(1, len(rest))) ** 0.5)


def _safely(call: Callable[..., Any], otherwise: Any, *args: Any) -> Any:
    """What is done with the words may fail; the microphone goes on listening."""
    try:
        return call(*args)
    except Exception:  # noqa: BLE001
        return otherwise


def _look_for_microphones() -> None:
    """The library knows only those that were there when it was loaded."""
    try:
        import sounddevice as sd

        sd._terminate()
        sd._initialize()
    except Exception:  # noqa: BLE001 - the next try to listen says what is wrong
        pass


def _joined(blocks: list[array[int]]) -> array[int]:
    whole = array("h")
    for block in blocks:
        whole.extend(block)
    return whole


def to_wav(samples: array[int]) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(samples.tobytes())
    return buffer.getvalue()


class Listener:
    """Listens on a background thread and reports each utterance as WAV bytes.

    Audio stays in memory; only the parts with speech are handed to ``on_utterance``.
    """

    def __init__(
        self,
        on_utterance: Callable[[bytes], object],
        on_end: Callable[[str], object],
        on_speaking: Callable[[bool], object] = lambda _: None,
        *,
        hands_free: bool = True,
        timeout: float = 300.0,
        muted: Callable[[], bool] = lambda: False,
        early: Callable[[array[int], float], float] | None = None,
        partly: Callable[[array[int]], object] | None = None,
        speech: Callable[[array[int]], bool] | None = None,
        on_dead: Callable[[], object] = lambda: None,
        on_lost: Callable[[], object] = lambda: None,
        playing: Callable[[], float] = lambda: 0.0,
        quiet: Callable[[bool], object] = lambda _: None,
        played: Any = None,
        room: dict[str, Any] | None = None,
    ) -> None:
        self.on_utterance, self.on_end, self.on_speaking = on_utterance, on_end, on_speaking
        self.hands_free, self.timeout, self.muted = hands_free, timeout, muted
        # Gets the words so far at a pause; returns how much quiet should end them, 0 if it took them already.
        self.early = early
        self.speech = speech  # tells a voice from other sounds
        self.on_dead = on_dead  # called once if the microphone gives no sound at all: it is switched off
        self.on_lost = on_lost  # the microphone was unplugged; it is looked for again
        self.playing, self.quiet = playing, quiet  # how loud this PC plays now, 0 to 1; make the music low, or as before
        self.room = {} if room is None else room  # what is known about the way from the loudspeaker to the microphone
        self.played = played  # gives the sound itself that this PC plays (skyagent/played.py); then it is taken out of the microphone
        self._played: deque[float] = deque(maxlen=100)
        self._last_out = 0.0
        self._sound: Any = None  # what the PC played during the newest block, and what the microphone gave
        self._mended: list[tuple[array[int], Any]] = []  # the blocks before it, cleaned better than before
        self._anew = False  # so much better that all has to be decided once more
        self.echo = Echo()  # what was learnt about this room stays
        self._heard_any = False
        self.partly = partly  # gets the words so far twice a second while somebody speaks
        self.level = 0.0  # how loud it is now, 0 to 1
        self._stop = threading.Event()
        self._forget = threading.Event()

    def forget(self) -> None:
        """Drop what is being said right now: it began before the user stopped everything."""
        self._forget.set()

    def start(self) -> None:
        threading.Thread(target=self._run, name="sky-listener", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        reason, lost = "", 0.0
        while True:
            self._heard_any = False
            try:
                reason = self._listen()
                break
            except Exception as error:  # noqa: BLE001 - no microphone, device unplugged, ...
                reason = f"Microphone problem: {error}"
            now = time.monotonic()
            if self._heard_any or not lost:
                if not self._heard_any or not self.hands_free:
                    break  # it never worked: say so at once
                lost = now
                self.on_speaking(False)
                self.on_lost()
            if now - lost > COMES_BACK or self._stop.wait(RETRY):
                break  # it did work and is gone, such as a headset: wait for it, or take the next one
            _look_for_microphones()
        self.on_end("" if self._stop.is_set() else reason)

    def _listen(self) -> str:
        import sounddevice as sd  # Imported here so the app runs without a microphone.

        blocks: queue.Queue[tuple[array[int], float]] = queue.Queue()

        def callback(data: object, _frames: int, _time: object, _status: object) -> None:
            blocks.put((array("h", bytes(data)), time.perf_counter()))  # type: ignore[call-overload]

        segmenter = Segmenter(self.speech, self.echo)
        clean = self._cleaned(segmenter)
        low = False
        dead = 0  # blocks without any sound; a working microphone always has a little
        last_speech = last_block = time.monotonic()
        timeout = self.timeout if self.hands_free else 8.0
        with sd.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=BLOCK, callback=callback
        ), self._as_before():
            while not self._stop.is_set():
                try:
                    block, arrived = blocks.get(timeout=0.2)
                except queue.Empty:
                    if time.monotonic() - last_block > SILENT:  # Windows does not always say that it was unplugged
                        raise OSError("it stopped giving sound") from None
                    continue
                last_block = time.monotonic()
                self._heard_any = True
                got = clean(block, arrived)
                block, plays = got or (block, self._plays())
                itself = self.muted()
                if itself and not (got and self.echo.known):  # Do not listen to our own voice, unless it can be told from the user's.
                    segmenter.forget()
                    last_speech = time.monotonic()
                    low = self._low(segmenter, low)
                    continue
                if self._forget.is_set():
                    self._forget.clear()
                    segmenter.forget()
                was_active = segmenter.heard
                if self._mended:
                    segmenter.mend(self._mended, self._anew)
                utterance = segmenter.feed(block, plays, itself, self._sound if got else None)
                low = self._low(segmenter, low)
                self.level = segmenter.shown_level
                dead = dead + 1 if dead >= 0 and segmenter.level < 1.5 else -1  # -1: it has given a sound
                if dead * BLOCK_SECONDS >= DEAD_AFTER:
                    dead = -1
                    self.on_dead()
                if utterance is None and self.early and segmenter.check_now:
                    segmenter.better()
                    so_far = segmenter.so_far()
                    quiet = _safely(self.early, END_SILENCE, so_far, segmenter.quiet_seconds) if so_far else END_SILENCE
                    if quiet <= 0:
                        segmenter.finish()
                        self.on_speaking(False)
                        last_speech = time.monotonic()
                        if not self.hands_free:
                            return ""
                        continue
                    segmenter.end_silence = quiet
                if self.partly and segmenter.heard and len(segmenter._blocks) % PARTLY_EVERY == 0 and not segmenter._quiet and (so_far := segmenter.so_far()):
                    _safely(self.partly, None, so_far)
                if segmenter.heard != was_active:
                    self.on_speaking(segmenter.heard)
                if segmenter.heard:
                    last_speech = time.monotonic()
                if utterance is not None:
                    self.on_utterance(to_wav(utterance))
                    if not self.hands_free:
                        return ""
                if time.monotonic() - last_speech > timeout:
                    return "Stopped listening: it was quiet for a while." if self.hands_free else "Didn't hear anything."
        # Stopped by the user in mid-sentence: still use what was said.
        utterance = segmenter.finish()
        if utterance is not None:
            self.on_utterance(to_wav(utterance))
        return ""


    def _cleaned(self, segmenter: Segmenter) -> Callable[[array[int], float], tuple[array[int], float] | None]:
        """What takes the PC's own sound out of a block; None if that is not possible here."""
        played = self.played
        try:
            if played and "way" not in self.room:
                self.room["way"] = Canceller()
                if "file" in self.room:  # from the last time the program ran
                    self.room["way"].load(self.room["file"])
            cleaner = Cleaner(played.tape, known=self.room["way"]) if played else None
        except ImportError:
            cleaner = None
        if cleaner is None:
            return lambda _block, _arrived: None
        known = played.changed
        segmenter.cleaner = cleaner

        def clean(block: array[int], arrived: float) -> tuple[array[int], float] | None:
            nonlocal known
            if played.changed != known:  # another loudspeaker sounds different
                known = played.changed
                cleaner.canceller.reset()
            got = _safely(cleaner.block, None, block, arrived)
            self._sound, self._mended, self._anew = cleaner.known, cleaner.mended, cleaner.anew
            return got  # type: ignore[no-any-return]

        return clean

    def _meter(self, ended: threading.Event) -> None:
        """How loud the PC plays, asked often: one moment says little about a twentieth of a second."""
        while not ended.wait(0.01):
            self._played.append(_safely(self.playing, 0.0))

    def _plays(self) -> float:
        now = [self._played.popleft() for _ in range(len(self._played))]
        if now:
            self._last_out = (sum(v * v for v in now) / len(now)) ** 0.5
        return self._last_out

    def _low(self, segmenter: Segmenter, low: bool) -> bool:
        """The music gets low while the user speaks, and is as before when they have finished."""
        if segmenter.wants_quiet != low:
            _safely(self.quiet, None, segmenter.wants_quiet)
        return segmenter.wants_quiet

    @contextlib.contextmanager
    def _as_before(self) -> Iterator[None]:
        """Whatever happens, the music is not left quiet."""
        ended = threading.Event()
        if self.played:
            self.played.start()
        threading.Thread(target=self._meter, args=(ended,), name="sky-meter", daemon=True).start()
        try:
            yield
        finally:
            ended.set()
            _safely(self.quiet, None, False)
            if self.played:
                self.played.stop()
            if "file" in self.room and "way" in self.room:
                _safely(self.room["way"].save, None, self.room["file"])


class Speaker:
    """Speaks text with the built-in Windows voice (SAPI), off the UI thread."""

    def __init__(self) -> None:
        self._queue: queue.Queue[str] = queue.Queue()
        self._quiet_at = 0.0
        self.speaking = False
        threading.Thread(target=self._loop, name="sky-speech", daemon=True).start()

    @property
    def audible(self) -> bool:
        """Speaking now, or stopped so recently that the room still echoes."""
        return self.speaking or time.monotonic() < self._quiet_at

    def say(self, text: str) -> None:
        if text.strip():
            self._queue.put(text.strip()[:600])

    def silence(self) -> None:
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        # The voice object belongs to the speech thread, so ask that thread to stop it.
        self._queue.put(_PURGE)

    def _loop(self) -> None:
        try:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
        except Exception:  # noqa: BLE001 - speech is optional.
            return
        async_flag, purge_flag = 1, 2
        while True:
            try:
                text = self._queue.get(timeout=0.1)
            except queue.Empty:
                text = ""
            try:
                if text == _PURGE:
                    voice.Speak("", async_flag | purge_flag)
                elif text:
                    self.speaking = True
                    voice.Speak(text, async_flag)
                if self.speaking and voice.WaitUntilDone(0):
                    self.speaking = False
                    self._quiet_at = time.monotonic() + 0.4
            except Exception:  # noqa: BLE001
                self.speaking = False


_PURGE = "\x00purge"
