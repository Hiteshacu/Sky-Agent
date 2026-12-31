"""The sound of a sentence goes to an AI that can hear, if the user allowed that.

The recognisers on this PC write words, and what they hear wrong is lost: "turn off the pills" for "turn off Bluetooth" in a noisy room. An AI
that gets the sound itself, and beside it the names in the window, hears twice as many such sentences right (19 of 46 instead of 9; made-up
voices, practice/aloud.py). It is asked while the recognisers here still work, so that hardly any time is lost, and never waited for if they agree.
What it says is one more hearing. If it is something quite different, or nothing comes in time, the words from this PC count as before."""

from __future__ import annotations

import base64
import difflib
import re
import threading
import time
from array import array
from collections.abc import Iterable, Sequence
from concurrent.futures import Future
from typing import Any

from . import names, providers, relay, taskbrain, voice
from .config import Settings

ON, OFF, ASK = "on", "off", "ask"
LONGEST = 3.0  # seconds for one answer; after that it is of no use
SHORTEST, MOST = 0.6, 25  # seconds of sound: a click and a lecture are not sent
WAITS = 0.7  # seconds that the sentence waits for it if the recognisers here do not agree
PAUSE = 2.0  # seconds: a sentence is over after at most so much quiet
LIKE = 0.45  # so much of it has to be like something that was heard here
PROMPT = """You write down what a person says to their Windows computer. You get the sound, and as background the names in the window in front of them.
- Write exactly the words that are spoken, all of them, also "uh", "no" and corrections, and nothing else. No answer, no explanation.
- The names in the window tell how names are spelled, and which of two words that sound alike is meant. Never write a name of the window that is not heard.
- Only noise or no speech: write -"""


def possible(settings: Settings) -> str:
    """The model of the chosen online AI that hears; "" if there is none."""
    if settings.task_ai != "online" or not settings.other_keys().get(settings.task_service):
        return ""
    if taskbrain.refused(settings):
        return ""
    service = providers.PROVIDERS.get(settings.task_service)
    return service.hears[0] if service and service.hears else ""


class Sound:
    def __init__(self) -> None:
        self._asked: tuple[array[int], int, Future[str]] | None = None  # the recording, where the speech in it ended, and the answer

    def begin(self, settings: Settings, samples: array[int], quiet: float, there: Iterable[str]) -> None:
        """The user has paused, for ``quiet`` seconds until now: it may listen already. Returns at once."""
        model = possible(settings)
        if settings.online_ears != ON or not model or not SHORTEST <= len(samples) / voice.SAMPLE_RATE <= MOST:
            return
        if relay.resting(f"{providers.PROVIDERS[settings.task_service].base} {model}"):  # it refused just now
            return
        end = len(samples) - int(quiet * voice.SAMPLE_RATE)
        if self._asked and self._is_it(samples) and abs(self._asked[1] - end) < voice.SAMPLE_RATE // 10:
            return  # the same pause, a moment later
        mind = taskbrain.TaskBrain(model, True, settings.other_keys()[settings.task_service], settings.task_service, exact=True)
        answer: Future[str] = Future()
        self._asked = samples, end, answer
        asked = question(samples, there)
        ends = time.monotonic() + LONGEST

        def work() -> None:
            try:
                answer.set_result(_words(mind.answer(asked, lambda: time.monotonic() > ends, 200)))
            except Exception as error:  # noqa: BLE001 - only one more hearing; without it everything goes on as before
                answer.set_exception(error)

        threading.Thread(target=work, name="sky-sound", daemon=True).start()

    def _is_it(self, samples: array[int]) -> bool:
        """The recording that was sent, which may have gone on since? What the room adds to a pause is not compared: a noisy one is never quiet."""
        assert self._asked is not None
        return len(samples) >= len(self._asked[0]) and samples[: len(self._asked[0])] == self._asked[0]

    def hearing(self, samples: array[int], wait: float) -> str:
        """What it heard in this sentence, if that is known within ``wait`` seconds."""
        if self._asked is None or not self._is_it(samples) or len(samples) - self._asked[1] > PAUSE * voice.SAMPLE_RATE:
            return ""
        try:
            return self._asked[2].result(wait)
        except Exception:  # noqa: BLE001 - too late, refused, no internet
            return ""


def question(samples: array[int], there: Iterable[str]) -> list[dict[str, Any]]:
    known = " | ".join(dict.fromkeys(" ".join(n.split())[:60] for n in there if n.strip()))[:1500]
    return [{"role": "system", "content": PROMPT}, {"role": "user", "content": f"WINDOW: {known or 'nothing is known'}\nWrite down what is said now.", "sound": base64.b64encode(voice.to_wav(samples)).decode("ascii")}]


def _words(answer: str) -> str:
    lines = [line.strip() for line in answer.strip().splitlines() if line.strip()]
    text = " ".join(lines).strip("\"“” ")
    return text if re.search(r"\w", text) and len(text) < 600 else ""


def with_it(readings: Sequence[str], heard: str) -> list[str]:
    """All hearings, the best one first."""
    if not heard or not readings:  # nothing was understood here: noise, and an AI finds words in noise too
        return list(readings)
    mine = names.plain(heard)
    others = [r for r in readings if names.plain(r) != mine]
    like = max(difflib.SequenceMatcher(None, mine, names.plain(r)).ratio() for r in readings)
    whole = len(mine) >= 0.85 * len(names.plain(readings[0]))  # sometimes it leaves a part of a sentence out
    return [heard, *others] if like >= LIKE and whole else [*readings, heard]
