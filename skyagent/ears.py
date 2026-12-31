"""Speech recognition on this PC: small, free, offline and quick, but weaker on names than Whisper.

Two small recognisers of different makes listen to the same words: they seldom make the same mistake, and
sense.py takes the reading that fits what is on the screen. They are Moonshine v2 (MIT licence) and, on PCs with
enough memory, NVIDIA's Parakeet 110M (CC-BY-4.0), run by sherpa-onnx (Apache-2.0). With "Better hearing" the much
larger Parakeet Ultra (CC-BY-4.0) listens once more, but only when the two quick ones do not agree on a clear
command: a plain "scroll down" stays as fast as it is, and a doubtful sentence costs half a second instead of a wrong click.
Parakeet is also told the names on the screen: "Udupi" beside the pointer is heard as that, and not as "you do be".
"""

from __future__ import annotations

import base64
import ctypes
import math
import os
import re
import shutil
import tarfile
import threading
import time
from array import array
from collections import deque
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from .config import DATA_DIR
from .fetch import Stopped, fetch

_BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
# name: (archive, bytes, SHA-256, memory the PC should have)
MODELS = {
    "small": ("sherpa-onnx-moonshine-tiny-en-quantized-2026-02-27", 29_858_559, "9ec31b342d8fa3240c3b81b8f82e1cf7e3ac467c93ca5a999b741d5887164f8d", 0),
    "large": ("sherpa-onnx-moonshine-base-en-quantized-2026-02-27", 111_266_225, "43232c1d13013d37317163baec3135bd771a186a4356f28c889bab453bb0e891", 6),
}
SECOND = "second"
MODELS[SECOND] = ("sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8", 108_035_095, "f628312e9fdf8686374cb01a69425c41732529d540860311f16f37cbc32cfe9b", 7)
BETTER = "better"  # the judge for doubtful sentences: three times the memory of the 110M
MODELS[BETTER] = ("sherpa-onnx-nemo-parakeet-tdt-0.6b-ultra-int8", 487_805_035, "daf0c8a415d98707b4d0815387d9fce02449725710f7447062578a5dd823d50b", 11)  # as rebuilt on 25 December 2026
_FILES = ("encoder_model.ort", "decoder_model_merged.ort", "tokens.txt")
_SECOND_FILES = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
_WEIGHTS = "encoder.int8.weights"  # the large one keeps the numbers of its encoder beside it; the encoder finds the file by itself
EXPECTED = 2.0  # how much the names on the screen count: more of it, and they are heard where nobody said them
MOST_NAMES = 150
SHORT = 24_000  # samples: one or two words
_HUSH = [(i * i * 7919 % 10_007) / 5003.5 - 1 for i in range(4800)]  # 0.3 s of even noise, from -1 to 1
KEPT = 4  # recordings whose words are remembered for a moment
QUICK_ONES = 1  # threads of each of the two quick recognisers. They run beside each other: with two each they waited for one another, and on a busy PC took half as long again
MAX_SECONDS = 20  # longer speech is dictation: for the better recognition only


def memory_gb() -> float:
    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in ("total", "free", "a", "b", "c", "d", "e"))]

    status = Status()
    status.size = ctypes.sizeof(status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return float(status.total) / 2**30


def best_model() -> str:
    """The larger one makes a third fewer mistakes but needs 370 MB of memory instead of 165."""
    memory = memory_gb()
    return next(name for name in ("large", "small") if memory >= MODELS[name][3])


def wanted() -> list[str]:
    """What this PC should have."""
    return [best_model(), *([SECOND] if memory_gb() >= MODELS[SECOND][3] else [])]


def missing() -> list[str]:
    return [m for m in wanted() if not installed(m)]


def better_possible() -> bool:
    return memory_gb() >= MODELS[BETTER][3]


def remove(model: str) -> None:
    """Also what was loaded of it so far."""
    shutil.rmtree(folder(model), ignore_errors=True)
    folder(model).with_name(f"{folder(model).name}.tar.bz2.part").unlink(missing_ok=True)


def _files(model: str) -> tuple[str, ...]:
    return (*_SECOND_FILES, _WEIGHTS) if model == BETTER else _SECOND_FILES if model == SECOND else _FILES


def folder(model: str) -> Path:
    return DATA_DIR / "speech" / MODELS[model][0]


def installed(model: str) -> bool:
    return all((folder(model) / f).is_file() for f in _files(model))


def usable() -> str:
    """The model that can be used now, or ""."""
    wanted = best_model()
    return next((m for m in dict.fromkeys((wanted, "small")) if installed(m)), "")


def download(model: str, progress: Callable[[int], object] = lambda _: None, stopped: Callable[[], bool] = lambda: False) -> None:
    """Get a model from the sherpa-onnx project and check that it is exactly the expected file."""
    archive, size, digest, _ = MODELS[model]
    base = DATA_DIR / "speech"
    base.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(base).free < size * 5 // 2 + 300_000_000:  # the archive and what is in it
        raise OSError(f"there is not enough room on the disk ({(size * 5 // 2 + 300_000_000) // 1_000_000} MB are needed)")
    packed = base / f"{archive}.tar.bz2"
    unpacked = base / f"{archive}.new"
    try:
        fetch(_BASE + packed.name, size, digest, packed, lambda done: progress(done * 100 // size), stopped)
        shutil.rmtree(unpacked, ignore_errors=True)
        unpacked.mkdir()
        needed = {f"{archive}/{name}": name for name in (*_files(model), *{SECOND: (), BETTER: ("README.md",)}.get(model, ("LICENSE",)))}  # with the licence
        with tarfile.open(packed, "r|bz2") as tar:  # once from start to end: going back would unpack it all again
            for member in tar:
                name = needed.pop(member.name.removeprefix("./"), "") if member.isfile() else ""
                if name and (source := tar.extractfile(member)):
                    with (unpacked / name).open("wb") as file:
                        while chunk := source.read(1 << 20):
                            if stopped():
                                raise Stopped
                            file.write(chunk)
                if not needed:
                    break
        if needed:
            raise ValueError("the file is not complete")
        remove(model)
        unpacked.rename(folder(model))
    except Stopped:
        if packed.exists():
            packed.replace(packed.with_name(packed.name + ".part"))  # complete, but not unpacked: not to be loaded again next time
        raise
    finally:
        packed.unlink(missing_ok=True)
        shutil.rmtree(unpacked, ignore_errors=True)


class SpeechDetector:
    """Tells a voice from a fan, typing, music or a door: Silero VAD (MIT licence), 0.2 MB, comes with the program."""

    WINDOW = 512
    FACTOR = 3 / 32768  # laptop microphones are often very quiet

    def __init__(self, threshold: float = 0.6) -> None:
        import sherpa_onnx

        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(Path(__file__).with_name("silero_vad.int8.onnx"))
        config.silero_vad.threshold = threshold
        config.silero_vad.min_silence_duration = 0.05
        config.silero_vad.min_speech_duration = 0.05
        config.sample_rate = 16_000
        self._model = sherpa_onnx.VadModel.create(config)
        self._left = array("h")

    def __call__(self, block: array[int]) -> bool:
        """Is somebody speaking in this block?"""
        self._left.extend(block)
        found = False
        while len(self._left) >= self.WINDOW:
            window, self._left = self._left[: self.WINDOW], self._left[self.WINDOW :]
            found = self._model.is_speech([min(1.0, max(-1.0, s * self.FACTOR)) for s in window]) or found
        return found


def speech_detector() -> SpeechDetector | None:
    """None if it does not work on this PC: then only loudness counts."""
    try:
        return SpeechDetector()
    except Exception:  # noqa: BLE001
        return None


def common_words() -> frozenset[str]:
    """Ordinary English words: those the recogniser has as one piece. Names like "WhatsApp" are not among them."""
    words = set()
    try:
        for line in (folder(usable() or "small") / "tokens.txt").read_text(encoding="utf-8").splitlines():
            piece = base64.b64decode(line.split()[0]).decode("utf-8", "ignore")
            if piece.startswith("\u2581") and piece[1:].isalpha():
                words.add(piece[1:].lower())
    except (OSError, ValueError, IndexError):
        pass
    return frozenset(words)


def _only_quiet_since(before: array[int], samples: array[int]) -> bool:
    """Is this the same recording, and what came after it only a moment without any new sound?"""
    more = len(samples) - len(before)
    if not 0 <= more <= 11_000 or samples[: len(before)] != before:
        return False
    end = before[-3200:]
    return not more or max(map(abs, samples[len(before) :])) <= 1.6 * max(60, max(map(abs, end)))


def _unquoted(text: str) -> str:
    """Nobody says quotation marks: recognisers put them around words they are not sure of."""
    return re.sub(r"[\"“”]", "", text).strip()


def expected(names: Iterable[str]) -> str:
    """The names on the screen in the form the recogniser takes: short ones whole, of long ones the beginning."""
    found: dict[str, None] = {}
    for name in names:
        words = re.findall(r"[A-Za-z]+(?:'[a-z]+)?", name)[:3]
        said = " ".join(words)
        if 4 <= len(said) <= 30 and len(words) == len(re.findall(r"[^\W_]+(?:'[a-z]+)?", name)[:3]):  # letters it can write
            found[said] = found[said.lower()] = None
        if len(found) >= 2 * MOST_NAMES:
            break
    return "/".join(found)


def _pieces(model: str) -> str:
    """The recogniser's word pieces as the list that cuts names into them; made once from its own file."""
    path = folder(model) / "pieces.vocab"
    if not path.is_file():
        lines = (folder(model) / "tokens.txt").read_text(encoding="utf-8").splitlines()
        path.write_text("".join(f"{piece}\t-{number}\n" for piece, _, number in (line.rpartition(" ") for line in lines) if piece), encoding="utf-8")
    return str(path)


class Ears:
    """The recogniser, loaded in the background so that the app starts at once."""

    def __init__(self) -> None:
        self._recogniser: Any = None
        self._other: Any = None
        self._takes_names = False  # can the second recogniser be told what is on the screen?
        self._judge: Any = None  # the large one, for what the two quick ones do not agree on
        self._judge_names = False
        self._judge_lock = threading.Lock()
        self._judged: deque[tuple[array[int], str]] = deque(maxlen=KEPT)
        self._lock = threading.Lock()
        self._other_lock = threading.Lock()
        self._last: deque[tuple[array[int], list[str], bool]] = deque(maxlen=KEPT)  # the last recordings, and what was understood: the end of one and the beginning of the next are looked at in turns
        self._reading = threading.Lock()  # who asks about the same words a moment later gets the same answer, and does not have it worked out twice
        self._loading = threading.Lock()
        self.better = False  # the setting "Better hearing"
        self.model = self.second = ""
        self.alike = False  # did both quick recognisers write the same for the last words?
        self.seconds = 0.0  # how long the first recogniser took for the last words
        self.problem = ""

    @property
    def ready(self) -> bool:
        return self._recogniser is not None

    def load(self) -> bool:
        """Load what this PC should use now. Also after a change: what is there goes on listening until the new one is ready."""
        with self._loading:
            self._load_other()
            self._load_judge()
            model = usable()
            if not model or model == self.model:
                return self.ready
            with self._lock:
                try:
                    import sherpa_onnx

                    where = folder(model)
                    self._recogniser = sherpa_onnx.OfflineRecognizer.from_moonshine_v2(
                        encoder=str(where / _FILES[0]), decoder=str(where / _FILES[1]), tokens=str(where / _FILES[2]), num_threads=QUICK_ONES)
                    self.model = model
                    self._hear(array("h", bytes(16_000)))  # the first run is slow: have it behind us
                except Exception as error:  # noqa: BLE001 - too old a processor, damaged file: go on without it
                    self._recogniser, self.problem = None, str(error)[:200]
            return self.ready

    def _load_other(self) -> None:
        """The second quick recogniser."""
        if SECOND not in wanted() or not installed(SECOND) or self.second != SECOND and (new := self._transducer(SECOND)) is None:
            with self._other_lock:
                self._other, self.second = None, ""
        elif self.second != SECOND and new is not None:
            with self._other_lock:
                (self._other, self._takes_names), self.second = new, SECOND
                self._last.clear()

    def _load_judge(self) -> None:
        """The large one, if it is switched on, here and works."""
        if not (self.better and better_possible() and installed(BETTER)):
            with self._judge_lock:
                self._judge = None
                self._judged.clear()
        elif self._judge is None and (new := self._transducer(BETTER)) is not None:
            with self._judge_lock:
                self._judge, self._judge_names = new

    @property
    def judges(self) -> bool:
        return self._judge is not None

    def _transducer(self, model: str) -> tuple[Any, bool] | None:
        """The recogniser, and whether it can be told the names on the screen. None: it does not work here."""
        try:
            import sherpa_onnx

            encoder, decoder, joiner, tokens = (str(folder(model) / f) for f in _SECOND_FILES)
            threads = QUICK_ONES if model != BETTER else 4 if (os.cpu_count() or 2) >= 8 else 2
            parts = {"encoder": encoder, "decoder": decoder, "joiner": joiner, "tokens": tokens, "num_threads": threads, "model_type": "nemo_transducer"}
            try:
                new = sherpa_onnx.OfflineRecognizer.from_transducer(**parts, decoding_method="modified_beam_search", modeling_unit="bpe", bpe_vocab=_pieces(model), hotwords_score=EXPECTED)
                self._read(new, array("h", bytes(32_000)), expected(["Settings"]))
                return new, True
            except Exception:  # noqa: BLE001 - then without the names on the screen, as before
                new = sherpa_onnx.OfflineRecognizer.from_transducer(**parts)
                self._read(new, array("h", bytes(32_000)))
                return new, False
        except Exception:  # noqa: BLE001 - the others are enough to go on
            return None

    def judge(self, samples: array[int], names: Iterable[str] = ()) -> str:
        """What the large recogniser understood; "" without one. Asked early, while it is still quiet, the answer is there when it is needed."""
        if self._judge is None or not samples or len(samples) > MAX_SECONDS * 16_000:
            return ""
        with self._judge_lock:
            for before, known in self._judged:
                if _only_quiet_since(before, samples):
                    return known
            if self._judge is None:  # it was just switched off
                return ""
            text = _unquoted(self._read(self._judge, samples, expected(names)) if self._judge_names else self._read(self._judge, samples))
            self._judged.append((samples, text))
            return text

    def readings(self, samples: array[int], names: Iterable[str] = ()) -> list[str]:
        """What each of the recognisers understood, the better one first. ``names``: what is on the screen."""
        if not samples or len(samples) > MAX_SECONDS * 16_000 or self._other is None:
            self.alike = False
            return [t for t in (_unquoted(self.hear_all(samples)),) if t]
        with self._reading:
            for before, known, self.alike in reversed(self._last):
                if _only_quiet_since(before, samples):
                    return list(known)  # the same sentence, looked at once more a moment later
            return self._read_both(samples, names)

    def _read_both(self, samples: array[int], names: Iterable[str]) -> list[str]:
        started, second = time.monotonic(), [""]

        def also() -> None:
            with self._other_lock:
                if self._other is not None:  # it may just have been switched off
                    second[0] = self._read(self._other, samples, expected(names)) if self._takes_names else self._read(self._other, samples)

        helper = threading.Thread(target=also, daemon=True)
        helper.start()
        first = self.hear(samples)
        self.seconds = time.monotonic() - started
        helper.join(3)
        found = list(dict.fromkeys(_unquoted(t) for t in (first, second[0]) if t))
        self.alike = bool(first and second[0]) and len(found) == 1
        if found and not helper.is_alive():
            self._last.append((samples, found, self.alike))
        return found

    def hear(self, samples: array[int]) -> str:
        """The words in 16 kHz samples; "" if nothing was understood or it is not loaded."""
        if not self.ready or not samples or len(samples) > MAX_SECONDS * 16_000:
            return ""
        with self._lock:
            return self._hear(samples)

    def hear_all(self, samples: array[int]) -> str:
        """Also longer speech: it is cut where it is quietest."""
        words = []
        while len(samples) > MAX_SECONDS * 16_000:
            blocks = range((MAX_SECONDS - 8) * 16_000, MAX_SECONDS * 16_000 - 1600, 1600)
            cut = min(blocks, key=lambda i: sum(map(abs, samples[i : i + 1600 : 8]))) + 800
            words.append(self.hear(samples[:cut]))
            samples = samples[cut:]
        return " ".join(w for w in (*words, self.hear(samples)) if w)

    def _hear(self, samples: array[int]) -> str:
        return self._read(self._recogniser, samples)

    @staticmethod
    def _read(recogniser: Any, samples: array[int], names: str = "") -> str:
        loudest = max(1, max(samples), -min(samples))
        factor = min(0.7 / loudest, 20 / 32768)  # quiet microphones are common on laptops
        stream = recogniser.create_stream(names) if names else recogniser.create_stream()
        # Sky waits only a moment after the last word. With too little quiet behind it that word is misheard more often.
        if 0 < len(samples) < SHORT:  # and a single word also with nothing before it
            room = math.sqrt(sum(s * s for s in samples[-1600:]) / len(samples[-1600:]))  # as loud as the room is after the word
            hush = array("h", (int(h * max(2.0, min(room, loudest / 20)) * 1.7) for h in _HUSH))
            samples = hush + samples + hush
        end = samples[-1600:]
        if len(samples) > 8000 and max(map(abs, end)) < loudest / 5:
            samples = samples + end * 6
        stream.accept_waveform(16_000, array("f", (s * factor for s in samples)))
        recogniser.decode_stream(stream)
        text = str(stream.result.text).strip()
        words = text.lower().split()
        # In noise it repeats itself: "Stop stop stop stop".
        if len(words) >= 4 and len(set(words)) <= len(words) // 3:
            return ""
        half = len(words) // 2
        if words and len(words) % 2 == 0 and [w.strip(".,") for w in words[:half]] == [w.strip(".,") for w in words[half:]]:
            text = " ".join(text.split()[:half])  # "Go back. Go back." after one "go back"
        return text
