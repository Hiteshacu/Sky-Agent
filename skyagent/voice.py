"""Hands-free listening (speech is cut into sentences by silence) and spoken replies."""

from __future__ import annotations

import io
import queue
import threading
import time
import wave
from array import array
from collections import deque
from collections.abc import Callable
from operator import mul
from typing import Any

SAMPLE_RATE = 16_000
BLOCK = 800  # 50 ms
BLOCK_SECONDS = BLOCK / SAMPLE_RATE
PRE_ROLL = 9  # blocks kept from before speech started, so first sounds are not cut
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
PARTLY_EVERY = 10  # blocks (0.5 s)


class Segmenter:
    """Finds utterances in a stream of audio blocks. Pure logic, no microphone."""

    def __init__(self, speech: Callable[[array[int]], bool] | None = None) -> None:
        self.speech = speech  # tells speech from other sounds; without it, only loudness counts
        self.noise = 90.0
        self.active = False
        self._recent: deque[array[int]] = deque(maxlen=PRE_ROLL)
        self._blocks: list[array[int]] = []
        self._loud = 0  # consecutive loud blocks before the start
        self._voiced = 0
        self._quiet = 0
        self._top = 0.0  # how loud this speaker is: much quieter sounds are not theirs
        self.end_silence = END_SILENCE
        self.level = 0.0  # of the last block

    @property
    def check_now(self) -> bool:
        """The speaker has just paused: a good moment to see whether the command is complete."""
        return self.active and self._quiet in CHECK_AT and self._voiced * BLOCK_SECONDS >= MIN_SPEECH

    @property
    def quiet_seconds(self) -> float:
        return self._quiet * BLOCK_SECONDS

    def so_far(self) -> array[int]:
        return _joined(self._blocks)

    @property
    def threshold(self) -> float:
        return max(MIN_LEVEL, self.noise * 2.8)

    @property
    def shown_level(self) -> float:
        """0 to 1 for the picture: measured against this speaker, so that a quiet microphone moves it too."""
        if self.speech is None:
            return float(min(1.0, max(0.0, self.level - self.noise * 1.5) / 2500) ** 0.6)
        return float(min(1.0, self.level / max(200.0, self._top)) ** 0.6) if self.active else 0.0

    def feed(self, block: array[int]) -> array[int] | None:
        """Add a block; returns the whole utterance when one has just ended."""
        level = (sum(map(mul, block, block)) / max(len(block), 1)) ** 0.5
        self.level = level
        talks = self.speech(block) if self.speech else None
        loud = level > self.threshold if talks is None else talks and level > max(FAINT, 0.1 * self._top)
        self._top = max(self._top * 0.99, level) if self.active else 0.0
        if not self.active:
            self._recent.append(block)
            self._loud = self._loud + 1 if loud else 0
            # Follow the room: quickly down, slowly up (so speech does not raise it).
            rate = 0.2 if level < self.noise else 0.02
            self.noise += (level - self.noise) * rate
            if self._loud >= START_BLOCKS:
                self.active = True
                self._blocks = list(self._recent)
                self._voiced, self._quiet = self._loud, 0
            return None
        self._blocks.append(block)
        # A lower bar while speaking keeps soft word endings.
        if level > self.threshold * 0.6 if talks is None else loud:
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

    def finish(self) -> array[int] | None:
        blocks, voiced = self._blocks, self._voiced * BLOCK_SECONDS
        self.reset()
        if not blocks or voiced < MIN_SPEECH:
            return None
        return _joined(blocks)

    def reset(self) -> None:
        self.active = False
        self.end_silence = END_SILENCE
        self._blocks = []
        self._recent.clear()
        self._loud = self._voiced = self._quiet = 0
        self._top = 0.0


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
    ) -> None:
        self.on_utterance, self.on_end, self.on_speaking = on_utterance, on_end, on_speaking
        self.hands_free, self.timeout, self.muted = hands_free, timeout, muted
        # Gets the words so far at a pause; returns how much quiet should end them, 0 if it took them already.
        self.early = early
        self.speech = speech  # tells a voice from other sounds
        self.on_dead = on_dead  # called once if the microphone gives no sound at all: it is switched off
        self.on_lost = on_lost  # the microphone was unplugged; it is looked for again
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

        blocks: queue.Queue[array[int]] = queue.Queue()

        def callback(data: object, _frames: int, _time: object, _status: object) -> None:
            blocks.put(array("h", bytes(data)))  # type: ignore[call-overload]

        segmenter = Segmenter(self.speech)
        dead = 0  # blocks without any sound; a working microphone always has a little
        last_speech = last_block = time.monotonic()
        timeout = self.timeout if self.hands_free else 8.0
        with sd.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=BLOCK, callback=callback
        ):
            while not self._stop.is_set():
                try:
                    block = blocks.get(timeout=0.2)
                except queue.Empty:
                    if time.monotonic() - last_block > SILENT:  # Windows does not always say that it was unplugged
                        raise OSError("it stopped giving sound") from None
                    continue
                last_block = time.monotonic()
                self._heard_any = True
                if self.muted():  # Do not listen to our own voice.
                    segmenter.reset()
                    last_speech = time.monotonic()
                    continue
                if self._forget.is_set():
                    self._forget.clear()
                    segmenter.reset()
                was_active = segmenter.active
                utterance = segmenter.feed(block)
                self.level = segmenter.shown_level
                dead = dead + 1 if dead >= 0 and segmenter.level < 1.5 else -1  # -1: it has given a sound
                if dead * BLOCK_SECONDS >= DEAD_AFTER:
                    dead = -1
                    self.on_dead()
                if utterance is None and self.early and segmenter.check_now:
                    quiet = _safely(self.early, END_SILENCE, segmenter.so_far(), segmenter.quiet_seconds)
                    if quiet <= 0:
                        segmenter.finish()
                        self.on_speaking(False)
                        last_speech = time.monotonic()
                        if not self.hands_free:
                            return ""
                        continue
                    segmenter.end_silence = quiet
                if self.partly and segmenter.active and len(segmenter._blocks) % PARTLY_EVERY == 0 and not segmenter._quiet:
                    _safely(self.partly, None, segmenter.so_far())
                if segmenter.active != was_active:
                    self.on_speaking(segmenter.active)
                if segmenter.active:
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
