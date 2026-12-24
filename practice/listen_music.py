"""Does Sky hear the user while music or a talk comes from the PC's own loudspeaker, and does it leave the singer alone?

    python practice/listen_music.py [--sound talk|song] [--loud 0] [--before] [-v]

--loud: how much louder the user is at the microphone than the loudspeaker, in dB. --before: without the guard against the PC's own sound.
Made-up voices say the commands and speak the talk; the song is a talk with chords and drums under it. Needs the same as practice/listen.py."""

import argparse
import os
import random
import sys
import threading
from array import array
from pathlib import Path
from typing import Any
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import practice.listen as L  # noqa: E402
from skyagent import agent as agent_module  # noqa: E402
from skyagent import cancel, ears, instant, sound, spelling, taskbrain, voice  # noqa: E402
from skyagent import echo as echo_module  # noqa: E402
from skyagent.config import Settings  # noqa: E402

TALK = ["The first people who came to this valley built their houses near the river.", "You can open the door and close the window when the summer is over.", "She said play it again and nobody would stop the music that night.",
        "In the morning we go down to the water and search for small stones.", "It was a long way back home and the train was late again.", "My father used to say that every new day is a gift.",
        "Please remember that rice needs much more water than wheat.", "Now let us go to the next page of our story.", "The old man looked at the sea and began to sing."]
SAY = ["pause the music", "next song", "open the calculator", "what time is it", "make it louder", "open the settings", "take a screenshot", "scroll down", "open YouTube", "mute the sound", "stop the music", "open my downloads folder", "show me the desktop", "set the volume to thirty percent"]
RATE, BLOCK = voice.SAMPLE_RATE, voice.BLOCK


def rms(x: np.ndarray) -> float:
    return float(np.sqrt((x**2).mean()) + 1e-9)


def played(kind: str, seconds: float, chance: random.Random) -> np.ndarray:
    parts: list[np.ndarray] = []
    while sum(map(len, parts)) < seconds * RATE:
        parts += [L.said(chance.choice(TALK), chance.choice([3, 21, 16])), np.zeros(int(RATE * chance.uniform(0.1, 0.5)), dtype=np.float32)]
    talk = np.concatenate(parts)[: int(seconds * RATE)]
    talk = talk / np.abs(talk).max() * 0.5
    if kind == "talk":
        return talk
    t = np.arange(len(talk)) / RATE
    chords = sum(np.sin(2 * np.pi * f * 2 ** (np.floor(t / 2) % 4 / 12) * t) for f in (220, 277, 330)) / 3
    drums = np.random.default_rng(1).standard_normal(len(t)) * np.exp(-(t % 0.5) * 30)
    return talk * 0.8 + chords * 0.12 + drums * 0.2


class Way:
    """From the loudspeaker to the microphone. "near": a good loudspeaker in a dry room. "laptop": a small one that distorts, a room with
    0.4 seconds of echo, and 100 thousandths of a second on the way through the programs and the air."""

    def __init__(self, room: str) -> None:
        self.hard = room == "laptop"
        long, fade, late = (0.4, 15, 0.1) if self.hard else (0.12, 35, 0.06)
        tail = np.exp(-np.arange(int(long * RATE)) / RATE * fade) * np.random.default_rng(2).standard_normal(int(long * RATE))
        tail[0] = np.sqrt((tail[1:] ** 2).sum()) * 1.5
        self.tail = np.concatenate([np.zeros(int(late * RATE)), tail / np.sqrt((tail**2).sum())])
        self.rest = np.zeros(len(self.tail) + BLOCK)

    def loud(self, out: np.ndarray) -> float:
        return rms(np.convolve(self.speaker(out, float(np.abs(out).max())), self.tail)[: len(out)])

    def speaker(self, far: np.ndarray, top: float) -> np.ndarray:
        return np.tanh(far / top * 1.5 + 0.1 * (far / top) ** 2) / 1.5 * top if self.hard else far

    def through(self, far: np.ndarray, top: float) -> np.ndarray:
        whole = np.convolve(self.speaker(far, top), self.tail)
        self.rest[: len(whole)] += whole
        now, self.rest = self.rest[:BLOCK].copy(), np.concatenate([self.rest[BLOCK:], np.zeros(BLOCK)])
        return now


class Own:
    """Sky's canceller, as it runs with real sound devices: pieces of 10 ms come from the loudspeaker in between, the microphone's
    blocks come late by a changing time, and the two clocks run apart."""

    def __init__(self, drift: float) -> None:
        self.tape, self.drift, self.done, self.clock = cancel.Tape(), drift, 0.0, 0.0
        self.cleaner = cancel.Cleaner(self.tape, lambda: self.clock, lambda s: setattr(self, "clock", self.clock + s))
        self.near = array("h", bytes(2 * BLOCK))
        self.past, self.chance = np.zeros(2 * cancel.NEAR + BLOCK), random.Random(1)

    def __call__(self, near: array, far: np.ndarray, n: int) -> tuple[array, float | None]:
        self.past = np.concatenate([self.past, far])[-RATE:]
        spots = np.arange(self.done, (n + 1) * BLOCK - cancel.NEAR - 1, 1 + self.drift / 1e6)  # places in what was played so far
        self.done = spots[-1] + 1 + self.drift / 1e6
        sound = cancel.between(np, self.past, spots - (n + 1) * BLOCK + len(self.past))
        if sound.any() or self.tape.until:
            self.tape.put(sound, 100 + spots[0] / RATE)
        near, self.near = self.near, near  # the block before: this one is still on its way through the programs
        self.clock = 100 + n * BLOCK / RATE + 0.03 + self.chance.choice([0.0, 0.002, 0.004, 0.012])
        got = self.cleaner.block(near, self.clock)
        return got if got else (near, None)


def _strands(_: float) -> Any:
    """The canceller of the browsers (WebRTC), for comparing. It needs pywebrtc-audio, which Sky itself does not."""
    from pywebrtc_audio import AudioProcessor

    one = AudioProcessor(sample_rate=RATE, echo_cancellation=True)
    return lambda near, far, _n: (array("h", one.process(np.frombuffer(near, np.int16), (far * 32000).astype(np.int16)).tobytes()), None)


cancellers = {"none": lambda _: None, "own": Own, "webrtc": _strands}


def meaning(text: str) -> str:
    return repr(instant.parse(text.replace("thirty percent", "30 percent"))).lower().replace("%", " percent")


def main() -> None:
    ask = argparse.ArgumentParser()
    ask.add_argument("--sound", default="talk")
    ask.add_argument("--loud", type=float, default=0)
    ask.add_argument("--before", action="store_true")
    ask.add_argument("--alone", action="store_true", help="nobody says anything")
    ask.add_argument("--twice", action="store_true", help="every command is said again a second later, as people do")
    ask.add_argument("--cancel", default="own", choices=list(cancellers))
    ask.add_argument("--itself", action="store_true", help="it is Sky that speaks: it stops when it is interrupted")
    ask.add_argument("--room", default="near", choices=["near", "laptop"])
    ask.add_argument("--drift", type=float, default=0, help="the clocks of loudspeaker and microphone, in millionths")
    ask.add_argument("--seed", type=int, default=5, help="another talk or song")
    ask.add_argument("-v", action="store_true")
    options = ask.parse_args()
    for pair in filter(None, os.environ.get("ECHO", "").split(",")):  # to try other numbers
        setattr(echo_module, pair.split("=")[0], float(pair.split("=")[1]))
    ears.folder = lambda model: Path(os.environ["SKY_SPEECH"]) / ears.MODELS[model][0]  # type: ignore[assignment]
    ears.memory_gb = lambda: 16.0  # type: ignore[assignment]
    hearing = ears.Ears()
    hearing.load()
    L._all_words("ok")
    spelling.available, spelling.known = lambda: True, lambda word: word.lower() in L._KNOWN  # type: ignore[assignment]
    from tests.test_offline import FakeHost  # type: ignore[attr-defined]

    agent = agent_module.Agent(Settings(), FakeHost(True))
    here = L.world("video")
    agent.look = lambda fresh=False: here  # type: ignore[method-assign,misc]
    chance = random.Random(options.seed)
    seconds = 12 + 9 * len(SAY)
    out = played(options.sound, seconds, chance)
    way = Way(options.room)
    out = out / way.loud(out) * 1200  # so that it arrives as loud at the microphone
    top = float(np.abs(out).max())
    user = np.zeros(len(out))
    wanted: list[tuple[float, float, str]] = []
    for i, text in enumerate([] if options.alone else SAY):
        wave = L.said(text, list(L.VOICES.values())[i % 8])
        at = int((10 + 9 * i) * RATE)
        wave = wave * 1200 * 10 ** (options.loud / 20) / rms(wave[np.abs(wave) > 0.02])
        if options.twice:
            wave = np.concatenate([wave, np.zeros(int(1.3 * RATE)), wave])
        wave = wave[: len(user) - at]
        user[at : at + len(wave)] += wave
        wanted.append((at / RATE, (at + len(wave)) / RATE, text))
    fan = np.random.default_rng(3).standard_normal(len(out)) * 25

    canceller = cancellers[options.cancel](options.drift)
    cutter = voice.Segmenter(ears.speech_detector())
    low, change, dips, got = 1.0, [1.0, 1.0], 0, []
    for n in range(len(out) // BLOCK):
        part = slice(n * BLOCK, (n + 1) * BLOCK)
        change = [change[-1], low]
        ramp = np.linspace(change[0], change[1], BLOCK)
        far = out[part] * ramp
        mic = user[part] + fan[part] + way.through(far, top)
        late = chance.randrange(-160, 160)  # Windows tells the loudest value of each hundredth of a second, not quite in step
        tens = [np.abs(out[max(0, n * BLOCK + late + 160 * k) :][:160]) for k in range(5)]
        level = 0.0 if options.before else float(np.sqrt(np.mean([t.max() ** 2 / top**2 / 4 if len(t) else 0 for t in tens])) * change[1])
        near = array("h", np.clip(mic, -32000, 32000).astype(np.int16).tobytes())
        if canceller is not None:
            near, heard = canceller(near, far / top / 2, n)
            level = heard if heard is not None else level
        took = cutter.feed(near, level, options.itself)
        if cutter.wants_quiet and low == 1.0:
            dips += 1
        low = (0.0 if cutter.heard else 1.0) if options.itself else sound.LOW if cutter.wants_quiet else 1.0
        if took is not None:
            got.append(((n + 1) * BLOCK / RATE - len(took) / RATE, (n + 1) * BLOCK / RATE, took))
    good, asked, wrong, nothing, false, acted = 0, 0, 0, 0, 0, 0
    with mock.patch.object(taskbrain, "choose", return_value=object()):
        answers = []
        for start, end, took in got:
            texts = hearing.readings(took, agent.names_here())
            agent._doubts.clear()
            text = agent.heard(texts).text if texts else ""
            doubt = agent._doubts.get(text)
            answers.append((start, end, texts, "" if doubt else text, (doubt.text, *doubt.choices) if doubt else ()))
    used = set()
    for a, b, text in wanted:
        hits = [i for i, (s, e, *_) in enumerate(answers) if s < b and e > a]
        used |= set(hits)
        fits = any(meaning(answers[i][3]) == meaning(text) for i in hits)
        good += fits
        asks = not fits and any(meaning(t) == meaning(text) for i in hits for t in answers[i][4])
        asked += asks
        wrong += not fits and any(instant.parse(answers[i][3]) for i in hits)
        nothing += not fits and not asks and not any(instant.parse(answers[i][3]) for i in hits)
        if options.v and not fits:
            print("  WRONG:" if any(instant.parse(answers[i][3]) for i in hits) else "  not:", text, "|", [(round(answers[i][1] - answers[i][0], 1), [t[:90] for t in answers[i][2]], answers[i][3][:60]) for i in hits])
    for i, (s, e, texts, meant, _) in enumerate(answers):
        if i not in used:
            false += 1
            acted += bool(meant and instant.parse(meant))
            if options.v:
                print("  nobody:", round(s, 1), round(e, 1), [t[:90] for t in texts])
    print(f"{options.sound:4} user {options.loud:+.0f} dB {'said twice ' if options.twice else ''}{'before' if options.before else 'now   '}: right {good}/{len(wanted)}, asks the right thing {asked}, something else {wrong}, nothing {nothing}; the PC's own sound taken for the user {false} times ({acted} would have done something); music lowered {dips} times in {seconds / 60:.1f} minutes")


if __name__ == "__main__":
    threading.excepthook = lambda _: None
    main()
    sys.stdout.flush()
    os._exit(0)
