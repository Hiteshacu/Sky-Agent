"""Start Sky Agent.

    python -m skyagent                      the program itself (normal use)
    python -m skyagent --task "open notepad and type hello"
    python -m skyagent --research "AI option trading algorithms" --depth deep
    python -m skyagent --doctor             check key, microphone, browsers
"""

from __future__ import annotations

import sys

if __name__ == "__main__" and len(sys.argv) == 1:  # the normal start: before anything large is loaded
    from . import guard

    sys.exit(guard.watch())

if __name__ == "__main__" and sys.argv[1:] == ["--read-pictures"]:  # a helper of the program, see reader.py
    from . import reader

    sys.exit(reader.serve())

import argparse
import io
import os
import time

from . import drawing, guard, modes, product, providers, winapi
from .agent import Agent
from .config import DATA_DIR, Settings


class ConsoleHost:
    """Runs the agent from a terminal: confirmations and questions use input()."""

    def __init__(self, target: int) -> None:
        self.target = target
        self.agent: Agent | None = None

    def status(self, text: str, state: str = "working") -> None:
        print(f"  … {text}", flush=True)

    def say(self, text: str) -> None:
        print(f"Sky: {text}", flush=True)

    def confirm(self, description: str, level: object, countdown: int) -> bool:
        try:
            answer = input(f"  ⚠ {description}. Allow? [y/N] ").strip().lower()
        except EOFError:  # no console to answer from: never allow
            print("  (no answer possible here, so: not allowed)")
            return False
        return answer in ("y", "yes")

    def ask(self, question: str) -> str | None:
        try:
            answer = input(f"  ? {question}\n  > ").strip()
        except EOFError:
            print("  (no answer possible here)")
            return None
        return answer or None

    def point(self, x: int, y: int, note: str = "") -> None:
        pass

    def draw(self, shapes: list[drawing.Shape], seconds: float) -> None:
        for shape in shapes:
            label = " ".join(shape.text.split())
            print(f"  ▢ {shape.kind} at {shape.rect.center}: {label}", flush=True)

    def clear_drawings(self) -> None:
        pass

    def own_window(self, hwnd: int) -> bool:
        return winapi.window_pid(hwnd) == winapi.own_process_id()

    def target_window(self) -> int:
        return self.target

    def start_research(self, topic: str, depth: str) -> None:
        """There is no background here: do it now."""
        if self.agent is not None:
            report = self.agent.research(topic, depth, self.status, lambda: False)
            print(f"Research on {topic}:\n{report.short(600)}\nReport: {report.html_path}")
            self.agent.open_report(report.html_path)


def _office() -> str:
    """Write one file of each kind in a temporary folder and read it again; what is wrong, or ""."""
    import tempfile
    from pathlib import Path

    from . import papers, reading, tables

    with tempfile.TemporaryDirectory(prefix="sky-check-", ignore_cleanup_errors=True) as folder:
        here = Path(folder)
        table = tables.write(here / "a.xlsx", [tables.Table(["Item", "Cost"], [["Rent", 500], ["Food", 210.5]], "Check")], chart=None)
        if tables.read(table).values("Cost") != [500, 210.5]:
            return "Excel files come back changed"
        for path in (papers.word(here / "b.docx", "Check", "Maple Leaf"), papers.slides(here / "c.pptx", "Check", "", [papers.Slide("Maple Leaf", ["one"])])):
            if "Maple Leaf" not in reading.text_of(path):
                return f"{path.suffix} files come back changed"
        text = b"BT /F1 12 Tf 60 700 Td (Maple Leaf) Tj ET"
        parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                 b"<</Length %d>>stream\n%s\nendstream" % (len(text), text), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        (here / "d.pdf").write_bytes(b"%PDF-1.4\n" + b"".join(b"%d 0 obj%s endobj\n" % (i, p) for i, p in enumerate(parts, 1)) + b"trailer<</Size 6/Root 1 0 R>>\n%%EOF")
        return "" if "Maple Leaf" in reading.text_of(here / "d.pdf") else "PDF files cannot be read"


def _doctor(settings: Settings) -> int:
    from . import apps
    from .config import keys_on_this_pc
    from . import taskbrain
    from .groq import check_services

    lines = [*check_services(settings), *taskbrain.check(settings)]
    ok = not lines[0].startswith("✗")
    print("\n".join(lines))
    waiting = [providers.PROVIDERS[n].title for n in keys_on_this_pc() if n not in settings.other_keys()]
    if waiting and product.ONLINE_AI:
        print("Keys on this PC that are not used (switch on under ⋯ → Settings → AI services):", ", ".join(waiting))
    print("Browsers:", ", ".join(apps.installed_browsers()) or "none found")
    try:
        import sounddevice as sd

        print("Microphone:", sd.query_devices(kind="input")["name"])
    except Exception as error:  # noqa: BLE001
        print("Microphone: not available -", error)
    from . import ears, ocr, reader, screen, spelling

    hearing = ears.Ears()
    hearing.better = settings.better_hearing
    print("Offline speech:", f"ready ({hearing.model} model)" if hearing.load() else hearing.problem or "not downloaded yet; that happens when the microphone is first used")
    print("Second recogniser:", "ready" + " (better hearing)" * (hearing.second == ears.BETTER) if hearing._other is not None else "not needed on this PC" if ears.SECOND not in ears.wanted() else "not downloaded yet")
    print("Telling voices from noise:", "ready" if ears.speech_detector() else "not available, only loudness counts")
    print("Reading words off pictures:", "ready" if ocr._worker.submit(ocr._reader).result(10) else "not part of this Windows")
    reads = reader.works() if reader.there() or product.INSTALLED else None
    ok = ok and reads is not False
    print("Reading code in pictures:", "ready" if reads else "not installed, Windows reads them less well" if reads is None else "FAILED")
    print("Spelling:", "ready" if spelling.available() else "not part of this Windows")
    try:
        wrong = _office()
    except Exception as error:  # noqa: BLE001
        wrong = f"{type(error).__name__}: {error}"
    ok = ok and not wrong
    print("Excel, Word, PowerPoint, PDF:", f"FAILED: {wrong}" if wrong else "ready")
    try:
        observation = screen.observe()
        print(f"Screen reading: OK ({len(observation.elements)} controls in '{observation.window.title[:40]}')")
    except Exception as error:  # noqa: BLE001
        ok = False
        print("Screen reading FAILED:", error)
    index = apps.AppIndex(DATA_DIR / "app_index.json")
    print("Start menu apps found:", len(index.apps()))
    return 0 if ok else 1


def main() -> int:
    winapi.make_process_dpi_aware()
    parser = argparse.ArgumentParser(prog="skyagent", description="Voice and text desktop agent.")
    parser.add_argument("--task", help="run one task in this terminal, then exit")
    parser.add_argument("--research", help="write a research report on a topic")
    parser.add_argument("--depth", default="standard", choices=["quick", "standard", "deep"])
    parser.add_argument("--mode", choices=list(modes.NAMES), help="how --task works (default: the mode in Settings)")
    parser.add_argument("--delay", type=float, default=3.0, help="seconds to switch windows before --task starts")
    parser.add_argument("--doctor", action="store_true", help="check the setup")
    parser.add_argument(guard.INSIDE, action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(guard.AGAIN, action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    settings = Settings.load()

    if options.doctor:
        return _doctor(settings)

    if options.research and not product.ONLINE_AI:
        options.task = f"do a {options.depth.replace('standard', '')} research on {options.research}".replace("  ", " ")

    elif options.research:
        from . import providers as services
        from . import research
        from .config import reports_dir
        from .groq import Groq

        report = research.run_research(
            Groq(settings.api_key, others=settings.other_keys(),
                 thinkers=services.models(settings.other_keys(), settings.local_model)), options.research, options.depth, reports_dir(),
            lambda m: print("  …", m, flush=True), lambda: False,
        )  # fmt: skip
        print(report.summary)
        print("\nReport:", report.html_path)
        return 0

    if options.task:
        from .inputs import Control

        print(f"Switch to the window to work in; starting in {options.delay:g}s. Esc Esc is not active here: press Ctrl+C to stop.")
        time.sleep(options.delay)
        host = ConsoleHost(winapi.root_window(winapi.foreground_window()))
        agent = Agent(settings, host)
        host.agent = agent
        control = Control()
        try:
            result = agent.run(options.task, control, mode=options.mode)
        except KeyboardInterrupt:
            control.stop()
            return 130
        print(("✓ " if result.success else "✗ ") + result.summary)
        for index, step in enumerate(result.steps, 1):
            print(f"  {index}. {step}")
        return 0 if result.success else 1

    guard.begin()
    guard.catch_all()
    guard.hold()
    try:
        from .ui import App

        App(settings, guarded=options.inside, again=options.again).run()
    except Exception as error:  # noqa: BLE001 - written down, and the outer process starts it again
        guard.fault("start", error)
        if not options.inside:
            raise
        os._exit(guard.FAULT)
    if options.inside:
        os._exit(0)  # the parts of Windows that are still loaded may fall while Python tidies up; that is no crash
    return 0


if __name__ == "__main__":
    sys.exit(main())
