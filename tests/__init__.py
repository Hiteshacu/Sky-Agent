"""The tests never touch what the user told Sky, and never start the AI by themselves."""

import tempfile
from pathlib import Path

from skyagent import graph, memory

_FOLDER = tempfile.TemporaryDirectory(prefix="sky-tests-", ignore_cleanup_errors=True)
_begin = memory.Memory.__init__
_count = 0


def _elsewhere(self, path, keep_talk=lambda: True):  # type: ignore[no-untyped-def]
    global _count
    if Path(path).resolve().parent == (Path(__file__).resolve().parent.parent / "data"):
        _count += 1
        path = Path(_FOLDER.name) / f"memory{_count}.json"
    _begin(self, path, keep_talk)


memory.Memory.__init__ = _elsewhere  # type: ignore[method-assign]


# What an agent did in a test is kept in no file: Windows cannot delete the folder of a test while the file in it is open.
from skyagent import agent  # noqa: E402

agent.Graph = lambda path, keep=lambda: True: graph.Graph(None, keep)  # type: ignore[assignment,misc]
_left = agent.unfinished.Unfinished.__init__


def _left_elsewhere(self, path, keep):  # type: ignore[no-untyped-def]
    global _count
    if Path(path).resolve().parent == (Path(__file__).resolve().parent.parent / "data"):
        _count += 1
        path = Path(_FOLDER.name) / f"unfinished{_count}.json"
    _left(self, path, keep)


agent.unfinished.Unfinished.__init__ = _left_elsewhere  # type: ignore[method-assign]


# A test never asks a real AI for the next step, and never reaches one online. Tests of longer tasks bring their own.
from skyagent import taskbrain  # noqa: E402

REAL_ONLINE = taskbrain.TaskBrain._online  # for a test that also replaces the connection
taskbrain.on_this_pc = lambda fresh=False: []  # type: ignore[assignment]
taskbrain.TaskBrain._laptop = taskbrain.TaskBrain._online = lambda *_, **__: (_ for _ in ()).throw(AssertionError("a test asked a real AI"))  # type: ignore[method-assign,assignment,return-value]

# No test starts the helper that reads pictures.
from skyagent import reader  # noqa: E402

reader.util = type("NoParts", (), {"find_spec": staticmethod(lambda _: None)})  # type: ignore[assignment]

# The same programs on every computer, not the ones that happen to be installed on this one.
from skyagent import apps  # noqa: E402

_PROGRAMS = (
    "Adobe Acrobat", "Calculator", "Calendar", "Camera", "Clock", "Command Prompt", "Control Panel", "Excel", "File Explorer", "Firefox", "Google Chrome",
    "Microsoft Edge", "Microsoft Store", "Notepad", "Outlook", "Paint", "Photos", "PowerPoint", "Resource Monitor", "Settings", "Snipping Tool", "Sticky Notes",
    "Task Manager", "Telegram", "Terminal", "Visual Studio Code", "Voice Recorder", "Weather", "WhatsApp", "Word",
)  # fmt: skip
_load = apps.AppIndex._load


def _programs(self):  # type: ignore[no-untyped-def]
    if Path(self.cache_file).resolve().parent == (Path(__file__).resolve().parent.parent / "data"):
        return [apps.App(name, f"test.{name}") for name in _PROGRAMS]
    return _load(self)


apps.AppIndex._load = _programs  # type: ignore[method-assign]

# Nor does it start a program or write into the user's documents. Tests of the workshop bring their own answers.
from skyagent import bench, workshop  # noqa: E402

workshop.home = lambda: Path(_FOLDER.name) / "work"  # type: ignore[assignment]
bench.on_this_pc = lambda: {"python": "python", "iverilog": "iverilog", "vvp": "vvp"}
bench.Bench.run = lambda *_, **__: (_ for _ in ()).throw(AssertionError("a test started a program"))  # type: ignore[method-assign,assignment,return-value]

# Nor does it start or look for the program that runs the open source model.
from skyagent import localai  # noqa: E402

REAL_WAKE = localai.wake
localai.wake = lambda *_, **__: False  # type: ignore[assignment]

# Nor does it look which window of this PC lies at some place, or move one out of the way. Tests of that bring their own.
from skyagent import touch  # noqa: E402

touch.root_at = lambda x, y: 0  # type: ignore[assignment]
touch.screen.at = lambda x, y: []

# Nor does it touch the sound, the music or the screen of this PC.
from skyagent import sound  # noqa: E402

sound.volume = lambda: None  # type: ignore[assignment]
sound.set_volume = lambda percent: None  # type: ignore[assignment]
sound.mute = lambda on=None: None  # type: ignore[assignment]
sound.level = lambda: 0.0
sound.players = lambda: None  # type: ignore[assignment]
sound.media = lambda do: False  # type: ignore[assignment]
sound.pause_all = lambda: 0
sound.brightness = lambda change=0, to=None: None  # type: ignore[assignment]
sound._programs = lambda: iter(())
