"""What would Sky do inside programs? Claude is in front with a chat; ChatGPT (in Chrome), Slack, VS Code, Zoom, Discord and Spotify are open.
Nothing is clicked, no AI is asked.  python practice/phrases/apps.py [apps.txt] [-v]"""
import pathlib
import re
import sys
from contextlib import ExitStack
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
import practice.phrases.everyday as everyday  # noqa: E402
from skyagent import screen, winapi  # noqa: E402
from skyagent.winapi import Rect, WindowInfo  # noqa: E402
from tests.test_offline import FakeHost  # noqa: E402

OPEN = [WindowInfo(1, "Claude", "Chrome_WidgetWin_1", "claude.exe", 1), WindowInfo(2, "Rain gauges - ChatGPT - Google Chrome", "Chrome_WidgetWin_1", "chrome.exe", 2),
        WindowInfo(3, "general (Channel) - Maple Leaf - Slack", "Chrome_WidgetWin_1", "slack.exe", 3), WindowInfo(4, "main.py - shop - Visual Studio Code", "Chrome_WidgetWin_1", "code.exe", 4),
        WindowInfo(5, "Zoom Workplace", "ZPPTMainFrmWndClassEx", "zoom.exe", 5), WindowInfo(6, "#general | Maple Leaf - Discord", "Chrome_WidgetWin_1", "discord.exe", 6),
        WindowInfo(7, "Spotify Premium", "Chrome_WidgetWin_1", "spotify.exe", 7)]
CLAUDE = [("button", "Close sidebar", 10, 10), ("link", "New chat", 10, 60), ("link", "Search chats", 10, 100), ("link", "Projects", 10, 140), ("link", "Artifacts", 10, 180), ("text", "Recents", 10, 230),
          ("link", "Why rain falls", 10, 260), ("link", "Trip to the lake", 10, 300), ("link", "Budget for March", 10, 340), ("button", "Maple Leaf, settings", 10, 720),
          ("button", "Copy", 420, 500), ("button", "Retry", 480, 500), ("button", "Share", 1100, 10), ("button", "Add files, connectors, and more", 400, 720), ("button", "Model selector, Sonnet", 900, 720), ("button", "Use voice mode", 1050, 720), ("button", "Send message", 1100, 720)]
TEXT = "Why does it rain?\nRain is water that falls from clouds.\nClaude is AI and can make mistakes. Please double-check responses."


def claude(*_: object, **__: object) -> screen.Observation:
    things = [screen.Element(i, kind, name, Rect(x, y, x + (200 if x < 300 else 60), y + 28)) for i, (kind, name, x, y) in enumerate(CLAUDE, 1)]
    things += [screen.Element(90, "edit", "Write your prompt to Claude", Rect(400, 640, 1150, 710), value="", focused=True, editable=True), screen.Element(91, "document", "Claude", Rect(0, 0, 1200, 760))]
    return screen.Observation(OPEN[0], Rect(0, 0, 1200, 800), Rect(0, 0, 1200, 800), things, TEXT, "", [(Rect(420, 200 + 60 * i, 1000, 230 + 60 * i), t) for i, t in enumerate(TEXT.split("\n"))])


def world() -> ExitStack:
    stack = ExitStack()
    for where, what, how in ((winapi, "app_windows", lambda *_: list(OPEN)), (winapi, "foreground_window", lambda: 1), (winapi, "root_window", lambda h: h or 1), (winapi, "recording_toolbar", lambda *_: False),
                             (winapi, "window_text", lambda h: next((w.title for w in OPEN if w.hwnd == h), "")), (screen, "observe", claude), (screen, "out_of_view", lambda *_: []), (FakeHost, "target_window", lambda _: 1), (FakeHost, "own_window", lambda *_: False)):
        stack.enter_context(mock.patch.object(where, what, how))
    return stack


def main() -> None:
    names = [a for a in sys.argv[1:] if a.endswith(".txt")] or ["apps.txt"]
    count = [0, 0]
    with world():
        for line in (row for name in names for row in (HERE / name).read_text(encoding="utf-8").splitlines()):
            if not line or line[0] == "#":
                continue
            area, rest = line.split("|", 1)
            want, sentence = rest.rsplit("|", 1)
            got = " ".join(everyday.steps(sentence).split())
            good = bool(re.match(want, got.removeprefix("do: "), re.IGNORECASE))
            count[0] += good
            count[1] += 1
            if not good or "-v" in sys.argv:
                print("ok " if good else "BAD", f"{area:5}| {sentence:60} | {got[:170]}" + ("" if good else f"   WANT {want}"))
    print(count[0], "/", count[1])
    sys.exit(count[0] < count[1])


if __name__ == "__main__":
    main()
