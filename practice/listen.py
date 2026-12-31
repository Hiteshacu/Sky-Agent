"""How well does Sky understand speech? Made-up voices say the sentences of phrases/spoken.txt, and Sky's own two recognisers and
its own understanding (Agent.heard) work on them, with a pretended screen in front. Nothing is clicked.

    python practice/listen.py [--each 3] [--set spoken.txt] [--part 1/4] [-v]

Needs in SKY_VOICES the unpacked voices kokoro-multi-lang-v1_0 (Apache-2.0, from the sherpa-onnx project, "tts-models"), in SKY_SPEECH the
recognisers of ears.py, and numpy. Four of the voices are Indian. A voice from a computer is clearer than a person: the numbers are good for
comparing two versions, and no promise for a real room. Recordings are kept in SKY_VOICES/said, so that the second run is quicker.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from skyagent import agent as agent_module  # noqa: E402
from skyagent import ears, instant, jobs, sense, sight, spelling, taskbrain, ui  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.sense import Thing, World  # noqa: E402
from skyagent.winapi import Rect  # noqa: E402

VOICES = {"India 1": 31, "US 1": 3, "India 2": 33, "British 1": 21, "India 3": 32, "US 2": 16, "India 4": 34, "British 2": 26}
ROOT = Path(os.environ["SKY_VOICES"])
SCREENS: dict[str, tuple[str, tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {  # title, buttons and links, boxes, tabs
    "video": ("Clip Tube", ("Home", "Shorts", "Subscriptions", "Watch later", "Liked videos", "Subscribe", "Share", "Skip ad", "Full screen", "The Mango Song, funny comedy song for the family", "Monsoon Melodies", "Rain sounds for sleep"), ("Search",), ("Clip Tube", "Train times")),
    "mail": ("Maple mail", ("Compose", "Inbox", "Starred", "Sent Items", "Drafts", "Settings", "Log in", "Send", "Help"), ("To recipients", "Subject", "Message Body", "Search mail"), ("Inbox - Maple mail", "Train times")),
    "quiz": ("Practice quiz", ("Primary key", "Foreign key", "Unique index", "Stored procedure", "Previous", "Next question", "Clear answer", "Mark for review", "Submit quiz"), ("Your answer",), ("Practice quiz",)),
    "bus": ("Coast Bus Tickets", ("Offers", "Help", "Login", "Search buses", "View seats", "Sea Breeze", "Coast King", "Green Hills", "City Runner", "Lower deck", "Upper deck", "Udupi", "Bangalore"), ("From", "To", "Date of journey"), ("Coast Bus Tickets",)),
    "form": ("Join the garden club", ("Plan", "Balcony", "Backyard", "Send me the weekly newsletter", "I agree to the terms", "Next", "Back", "Clear form", "Submit application"), ("Full name", "Email address", "Phone number", "City", "About you"), ("Join the garden club",)),
    "desk": ("Notes", ("File", "Edit", "View"), ("Text editor",), ()),
}

KINDS = {"Plan": "combobox", "Balcony": "radio", "Backyard": "radio", "Send me the weekly newsletter": "checkbox", "I agree to the terms": "checkbox"}


def world(name: str) -> World:
    title, controls, fields, tabs = SCREENS[name]
    things = [*(Thing(n, "control") for n in controls), *(Thing(n, "field") for n in fields), *(Thing(n, "tab") for n in tabs)]
    things += [Thing(n, "window") for n in ("Google Chrome", "Notepad", title)]
    apps = ["Notepad", "Calculator", "Excel", "Word", "Settings", "Visual Studio Code", "File Explorer", "WhatsApp", "Google Chrome", "Spotify", "Camera", "Paint", "Photos", "Clock", "Maps", "Weather"]
    spots = tuple(sight.Spotted(n, KINDS.get(n, "button"), Rect(100, 100 + 40 * i, 300, 130 + 40 * i)) for i, n in enumerate(controls))
    return World(things + sense.on_this_pc(apps, ["chrome", "edge"], [], []), "text" if name == "desk" else "", name != "desk", "", ears.common_words(), (title, "Google Chrome") if name != "desk" else ("Notepad",), (), spots, Rect(0, 0, 1900, 1000))


def speaker():
    import sherpa_onnx

    k = ROOT
    words = k / "words.txt"
    listed = "".join(f"{w} {s}\n" for w, s in _ADDED.items()) + (k / "lexicon-us-en.txt").read_text(encoding="utf-8")
    if not words.exists() or words.read_text(encoding="utf-8") != listed:  # a second process may be reading it
        (new := k / f"words{os.getpid()}.txt").write_text(listed, encoding="utf-8")
        new.replace(words)
    model = sherpa_onnx.OfflineTtsKokoroModelConfig(model=str(k / "model.onnx"), voices=str(k / "voices.bin"), tokens=str(k / "tokens.txt"), data_dir=str(k / "espeak-ng-data"), dict_dir=str(k / "dict"), lexicon=str(words), lang="en-us")
    return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(kokoro=model, num_threads=2)))


_TTS = []
# The voices silently leave out words that are not in their list, which looks like bad hearing: these are added to it.
_ADDED = {"gmail": "ʤ ˈ i m ˌ A l", "recipients": "ɹ ə s ˈ ɪ p i ə n t s", "subscriptions": "s ə b s k ɹ ˈ ɪ p ʃ ə n z", "students": "s t ˈ u d ə n t s", "whatsapp": "w ˈ ʌ t s ˌ æ p", "spotify": "s p ˈ ɑ t ə f ˌ I", "downloads": "d ˈ W n l ˌ O d z", "highlights": "h ˈ I l ˌ I t s", "udupi": "ˈ u d ʊ p i", "melodies": "m ˈ ɛ l ə d i z", "videos": "v ˈ ɪ d i ˌ O z", "backgrounds": "b ˈ æ k ɡ ɹ ˌ W n d z", "details": "d ˈ i t A l z", "emails": "ˈ i m ˌ A l z", "everything's": "ˈ ɛ v ɹ i θ ˌ ɪ ŋ z", "favourites": "f ˈ A v ə ɹ ɪ t s", "finishes": "f ˈ ɪ n ɪ ʃ ɪ z", "grandma's": "ɡ ɹ ˈ æ n d m ˌ ɑ z", "icons": "ˈ I k ˌ ɑ n z", "lamp's": "l ˈ æ m p s", "minutes": "m ˈ ɪ n ɪ t s", "minutes'": "m ˈ ɪ n ɪ t s", "monday's": "m ˈ ʌ n d ˌ A z", "opened": "ˈ O p ə n d", "participants": "p ɑ ɹ t ˈ ɪ s ə p ə n t s", "room's": "ɹ ˈ u m z", "selected": "s ə l ˈ ɛ k t ɪ d", "that's": "ð ˈ æ t s", "thumbnails": "θ ˈ ʌ m n ˌ A l z", "wanted": "w ˈ ɑ n t ɪ d", "week's": "w ˈ i k s", "what's": "w ˈ ʌ t s", "whatever's": "w ˌ ʌ t ˈ ɛ v ə ɹ z", "apps": "ˈ æ p s", "coffee's": "k ˈ ɔ f i z", "degrees": "d ə ɡ ɹ ˈ i z", "dog's": "d ˈ ɔ ɡ z", "drive's": "d ɹ ˈ I v z", "favorites": "f ˈ A v ə ɹ ə t s", "line's": "l ˈ I n z", "makes": "m ˌ A k s", "monitors": "m ˈ ɑ n ə ɾ ə ɹ z", "phone's": "f ˈ O n z", "sound's": "s ˈ W n d z", "subtitles": "s ˈ ʌ b t ˌ I ɾ ᵊ l z", "supplier's": "s ə p l ˈ I ə ɹ z", "weather's": "w ˈ ɛ ð ə ɹ z", "where's": "w ˌ ɛ ɹ z", "jamie": "ʤ ˈ A m i", "realtek": "ɹ ˈ i l t ˌ ɛ k", "slideshow": "s l ˈ I d ʃ ˌ O"}
_SPOKEN = {"28 december": "twenty eighth december", "1042": "ten forty two", "10am": "ten a m", "4pm": "four p m", "3 ?pm": "three p m", "150%": "a hundred and fifty percent", "150": "a hundred and fifty", "450": "four hundred and fifty", "480": "four hundred and eighty", "12": "twelve", "125": "a hundred and twenty five", "3": "three", "7": "seven", "4": "four", "5": "five", "txt": "t x t", "brb": "b r b", "jpg": "j p g", "pdf": "p d f", "usb": "u s b", "3400k": "thirty four hundred k", "6500k": "sixty five hundred k", "1": "one", "2": "two", "6": "six", "8": "eight", "10": "ten", "200%": "two hundred percent", "200": "two hundred"}


def _all_words(text: str) -> str:
    """As it is spoken; an error if the voices do not know a word."""
    text = re.sub(r"\.(?=txt\b|com\b)", " dot ", text)
    for a, b in _SPOKEN.items():
        text = re.sub(rf"(?<!\w){a}(?!\w)", b, text, flags=re.IGNORECASE)
    if not _KNOWN:
        _KNOWN.update(line.split(" ", 1)[0].lower() for line in (ROOT / "lexicon-us-en.txt").read_text(encoding="utf-8").splitlines())
    if missing := [w for w in re.findall(r"\w+(?:'\w+)?", text.lower()) if w not in _KNOWN and w not in _ADDED]:
        sys.exit(f"the voices do not know {missing}: add them to _ADDED")
    return text


_KNOWN: set[str] = set()


def said(text: str, voice: int) -> np.ndarray:
    """16 kHz, from -1 to 1."""
    text = _all_words(text)
    path = ROOT / "said" / f"{hashlib.sha1(f'{voice} {text}'.encode()).hexdigest()[:16]}.npy"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        _TTS.append(speaker()) if not _TTS else None
        audio = _TTS[0].generate(text, sid=voice, speed=1.05)
        wave = np.asarray(audio.samples, dtype=np.float32)
        at = np.arange(0, len(wave), audio.sample_rate / 16_000)
        np.save(path, np.interp(at, np.arange(len(wave)), wave).astype(np.float32))
    return np.load(path)


def room(wave: np.ndarray, seed: int) -> np.ndarray:
    """A laptop a metre away in a normal room (echo as loud as the voice itself, gone after half a second), a fan, and a weak microphone."""
    chance = np.random.default_rng(seed)
    t = np.arange(int(0.35 * 16_000)) / 16_000
    echo = chance.standard_normal(len(t)) * np.exp(-t * 14)
    echo[0] = np.sqrt((echo[1:] ** 2).sum())
    wet = np.convolve(wave, echo / np.sqrt((echo**2).sum()))[: len(wave)]
    wet = np.pad(wet, (4800, 6400))
    spectrum = np.fft.rfft(chance.standard_normal(len(wet)))
    fan = np.fft.irfft(spectrum / np.sqrt(np.maximum(1.0, np.arange(len(spectrum)) / 60)), len(wet))
    fan *= np.sqrt((wet**2).mean() / (fan**2).mean()) / 10 ** (12 / 20)  # the voice is 12 dB louder
    return (wet + fan) * 0.06


def whole(name: str) -> str:
    return " ".join(re.sub(r"[^\w ]", " ", name.lower()).split())


_NUMBERS = {"twenty eighth": "28", "twenty eight": "28", "28th": "28"}


def does(text: str) -> str:
    """The actions with their names and words, written plainly."""
    commands = instant.parse(text)
    return repr([("go" if c.action in ("open_app", "switch_window", "open_url", "open_tab") else c.action, sorted((k, whole(str(v))) for k, v in c.args.items() if k not in ("named", "kind", "site", "browser"))) for c in commands]).replace("'title'", "'name'") if commands else ""


def judge(want: str, text: str, doubt: tuple[str, ...]) -> str:
    """right, asked (the right thing is what is asked), lost (nothing is done), WRONG (something else is done)"""
    def fits(t: str) -> bool:
        if want.startswith("JOB:"):
            low = whole(t)
            for a, b in _NUMBERS.items():
                low = low.replace(a, b)
            return jobs.is_job(t) and all(w in low for w in want[4:].split())
        if want[0] == "=":
            return does(t) == want[1:]
        if want == "TALK":
            return instant.parse(t) is None and not jobs.is_job(t)
        return instant.parse(t) is not None and bool(re.match(want, t.replace("“", '"').lower()))
    if doubt:
        return "asked" if any(fits(d) for d in doubt) else "lost"
    return "right" if fits(text) else "lost" if instant.parse(text) is None else "WRONG"


def main() -> None:
    ask = argparse.ArgumentParser()
    ask.add_argument("--each", type=int, default=3)
    ask.add_argument("--set", default="spoken.txt")
    ask.add_argument("--part", default="1/1")
    ask.add_argument("-v", action="store_true")
    ask.add_argument("--memory", type=float, default=16.0, help="GB the laptop has: under 6 the small first recogniser is used, under 7 the second one is not")
    ask.add_argument("--typed", action="store_true", help="the sentences themselves instead of what was heard: are the patterns right?")
    ask.add_argument("--same", default="", help="for the lists of everyday.py: heard is right if Sky does the same as with the typed sentence. The name of a file that keeps what that is, to compare versions")
    ask.add_argument("--better", action="store_true", help="with the larger recogniser for doubtful sentences, the setting Better hearing")
    options = ask.parse_args()
    part, parts = map(int, options.part.split("/"))
    ears.folder = lambda model: Path(os.environ["SKY_SPEECH"]) / ears.MODELS[model][0]  # type: ignore[assignment]
    ears.memory_gb = lambda: options.memory  # type: ignore[assignment]
    hearing = ears.Ears()
    hearing.better = options.better
    if not hearing.load() or not hearing.second and options.memory >= 7:
        sys.exit(f"the recognisers do not work: {hearing.problem}")
    _all_words("ok")
    spelling.available, spelling.known = lambda: True, lambda word: word.lower() in _KNOWN  # type: ignore[assignment]  # for the spelling checker of Windows
    lines = [line.rstrip("\n").rpartition("|") for line in (Path(__file__).parent / "phrases" / options.set).read_text(encoding="utf-8").splitlines() if line and line[0] != "#"]
    if options.same:
        kept = Path(options.same)
        if not kept.exists():
            kept.write_text(json.dumps({t: does(t) for _, _, t in lines if does(t) and "@" not in t and all(w in _KNOWN or w in _ADDED for w in re.findall(r"\w+(?:'\w+)?", t.lower()))}), encoding="utf-8")
        wanted = json.loads(kept.read_text(encoding="utf-8"))
        lines = [("desk|=" + wanted[t], "|", t) for _, _, t in lines if t in wanted]
    _all_words(" ".join(text for _, _, text in lines))
    from tests.test_offline import FakeHost  # type: ignore[attr-defined]

    agent = agent_module.Agent(Settings(), FakeHost(True))
    agent._seen = None
    judged = SimpleNamespace(ears=hearing, settings=Settings(), behind=False)
    result: dict[str, dict[str, int]] = {}
    voices = list(VOICES.items())
    with mock.patch.object(taskbrain, "choose", return_value=object()):
        for i, (head, _, text) in enumerate(lines):
            if i % parts != part - 1:
                continue
            screen, _, want = head.partition("|")
            here = world(screen)
            agent._seen = (time.monotonic(), 0, "", here)
            agent.look = lambda fresh=False, here=here: here  # type: ignore[method-assign,misc]
            for k in range(options.each):
                name, voice = voices[(i + k * (3 if options.each < 8 else 1)) % len(voices)]
                clean = np.zeros(1600, dtype=np.float32) if options.typed else said(text, voice)
                for how, wave in (("typed", clean),) if options.typed else (("near", clean), ("room", room(clean, i * 10 + k))):
                    samples = array("h", (np.clip(wave, -1, 1) * 32000).astype(np.int16).tobytes())
                    texts = [text] if options.typed else hearing.readings(samples, agent.names_here())
                    if texts and hearing.judges:
                        texts = ui.App._weighed(judged, samples, texts, agent)  # type: ignore[arg-type]
                    agent._doubts.clear()
                    reading = agent.heard(texts) if texts else sense.Reading("", 0.0)
                    unsure = agent._doubts.get(reading.text)
                    verdict = judge(want, reading.text, (unsure.text, *unsure.choices) if unsure else ())
                    result.setdefault(how, {}).setdefault(verdict, 0)
                    result[how][verdict] += 1
                    if verdict != "right" or options.v:
                        print(f"{verdict:5} {how} {name:9} | {text} | heard {texts} | {reading.score:.2f} {reading.text!r} {reading.choices or ''}")
    for how, counts in result.items():
        print("TOTAL", how, sum(counts.values()), counts)


if __name__ == "__main__":
    threading.excepthook = lambda _: None
    main()
    sys.stdout.flush()
    os._exit(0)
