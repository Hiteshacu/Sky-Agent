"""How long after the last word does Sky begin? Recordings of made-up voices run through Sky's real way of listening (voice.Segmenter, the
speech detector, App._early, App._understood), block by block as from a microphone.

    python practice/quick.py [--set spoken3.txt] [--each 2] [--part 1/3] [--pause 0.5] [-v]      (needs the same as listen.py)

waited: seconds of quiet until the sentence counted as finished. worked: seconds of computing after that; it depends on the computer.
cut: the sentence was taken before it was over. Reading the screen and the click itself are not in here, they need a real Windows.
"""

import argparse
import functools
import os
import queue
import re
import sys
import threading
import time
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import listen  # noqa: E402

from skyagent import agent as agent_module  # noqa: E402
from skyagent import ears, instant, spelling, taskbrain, ui, voice  # noqa: E402
from skyagent.config import Settings  # noqa: E402

FAN = 0.0015  # a quiet room


def with_pause(text: str, sid: int, pause: float) -> np.ndarray | None:
    """The sentence, or its two halves with a pause between them; None if there is no place where people stop."""
    if not pause:
        return listen.said(text, sid) * 0.5
    at = re.search(r"(?<=\w)[, ]+(?=(?:and|in|on|for|with|to|from|after)\b)", text)
    if not at or at.start() < 6:
        return None
    halves = [listen.said(half, sid) * 0.5 for half in (text[: at.start()], text[at.end() :])]
    halves = [h[: np.flatnonzero(np.abs(h) > 0.02 * np.abs(h).max())[-1] + 1] for h in halves]
    begins = np.flatnonzero(np.abs(halves[1]) > 0.02 * np.abs(halves[1]).max())[0]
    return np.concatenate([halves[0], np.zeros(int(pause * 16_000), dtype=np.float32), halves[1][begins:]])


def main() -> None:
    ask = argparse.ArgumentParser()
    ask.add_argument("--each", type=int, default=2)
    ask.add_argument("--set", default="spoken3.txt")
    ask.add_argument("--part", default="1/1")
    ask.add_argument("-v", action="store_true")
    ask.add_argument("--pause", type=float, default=0.0, help="the speaker stops to think for so long in the middle: is the sentence cut there?")
    options = ask.parse_args()
    part, parts = map(int, options.part.split("/"))
    ears.folder = lambda model: Path(os.environ["SKY_SPEECH"]) / ears.MODELS[model][0]  # type: ignore[assignment]
    ears.memory_gb = lambda: 16.0  # type: ignore[assignment]
    hearing = ears.Ears()
    if not hearing.load() or not hearing.second:
        sys.exit(f"the recognisers do not work: {hearing.problem}")
    listen._all_words("ok")
    spelling.available, spelling.known = lambda: True, lambda word: word.lower() in listen._KNOWN  # type: ignore[assignment]
    lines = [line.rpartition("|") for line in (Path(__file__).parent / "phrases" / options.set).read_text(encoding="utf-8").splitlines() if line and line[0] != "#"]
    from tests.test_offline import FakeHost  # type: ignore[attr-defined]

    agent = agent_module.Agent(Settings(), FakeHost(True))
    taken: list[object] = []
    app = SimpleNamespace(listening=None, agent=agent, ears=hearing, settings=Settings(), pending=None, busy=False, open_jobs=[], ui_queue=queue.Queue(), doubtful=False, _local_speech=lambda: True, _take_in=taken.append, era=0)
    for name in ("_still_quiet", "_special", "_understood", "_early", "_take_early", "_stop_said", "_new_words"):
        setattr(app, name, functools.partial(getattr(ui.App, name), app))
    chance = np.random.default_rng(1)
    voices = list(listen.VOICES.items())
    rows: list[tuple[float, float, bool, str]] = []
    with mock.patch.object(taskbrain, "choose", return_value=object()):
        for i, (head, _, text) in enumerate(lines):
            if i % parts != part - 1:
                continue
            here = listen.world(head.partition("|")[0])
            agent.look = lambda fresh=False, here=here: here  # type: ignore[method-assign,misc]
            for k in range(options.each):
                agent._seen = (time.monotonic(), 0, "", here)
                name, sid = voices[(i + k * 3) % len(voices)]
                wave = with_pause(text, sid, options.pause)
                if wave is None:
                    continue
                spoken = np.flatnonzero(np.abs(wave) > 0.02 * np.abs(wave).max())[-1]
                before = 8000
                whole = np.concatenate([np.zeros(before), wave[: spoken + 1], np.zeros(3 * 16_000)]).astype(np.float32)
                whole += chance.standard_normal(len(whole)).astype(np.float32) * FAN
                samples = array("h", (np.clip(whole, -1, 1) * 32000).astype(np.int16).tobytes())
                ends = (before + spoken) / 16_000
                cutter = voice.Segmenter(ears.speech_detector())
                taken.clear()
                worked, waited, got, clock = 0.0, 0.0, "", 0.0
                for at in range(0, len(samples) - voice.BLOCK, voice.BLOCK):
                    utterance = cutter.feed(samples[at : at + voice.BLOCK])
                    now = (at + voice.BLOCK) / 16_000
                    began = time.perf_counter()
                    clock = max(clock, now)  # the recording goes on while Sky thinks
                    if utterance is None and cutter.check_now:
                        quiet = app._early(cutter.so_far(), cutter.quiet_seconds)
                        clock += time.perf_counter() - began
                        if quiet <= 0:
                            worked, waited, got = clock - now, now - ends, str(taken[-1]) if taken else ""
                            break
                        cutter.end_silence = quiet
                    if utterance is not None:
                        got = app._understood(voice.to_wav(utterance), agent)
                        worked, waited = clock + time.perf_counter() - began - now, now - ends
                        break
                rows.append((waited, worked, waited < 0, text))
                if options.v or waited < 0 or waited + worked > 1.5:
                    print(f"{waited:5.2f} + {worked:4.2f} s | {text} | {got!r}{'   CUT' if waited < 0 else ''}")
    whole_time = sorted(w + c for w, c, cut, _ in rows if not cut)
    if whole_time:
        middle = lambda xs: sorted(xs)[len(xs) // 2]  # noqa: E731
        print(f"TOTAL {len(rows)} | waited, middle {middle([w for w, *_ in rows]):.2f} s | worked, middle {middle([c for _, c, *_ in rows]):.2f} s | together: middle {middle(whole_time):.2f} s, 9 of 10 under {whole_time[int(len(whole_time) * 0.9)]:.2f} s | cut {sum(c for *_, c, _ in rows)}")


if __name__ == "__main__":
    threading.excepthook = lambda _: None
    main()
    sys.stdout.flush()
    os._exit(0)
