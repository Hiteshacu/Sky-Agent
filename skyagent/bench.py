"""The workbench: one folder for each piece of work, the design and programming tools that are on this PC, and what they answered.

Nothing here decides anything. workshop.py asks the AI what to do next; this file does it and holds the limits that count
whatever the AI says: files are only written in the folder of the work, only known programs are started, without a shell,
without the keys that lie in the environment, and with an end to their time. This is no sandbox: a program that was started
can do what the user can do. That is why every start needs the user's Allow (see ``risk``).

The way of working, a result with a number for each action and "done" only with such a proof, follows the published design of
NVIDIA's NOCA (Apache-2.0, https://github.com/NVIDIA/NOCA). The code is our own.
"""

from __future__ import annotations

import glob
import hashlib
import os
import re
import struct
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

LONGEST = 120.0  # seconds for one program
MOST_LETTERS = 400_000  # of one file
SHOWN = 2600  # letters of an answer that the AI sees
KEPT_FILES = 60  # of one piece of work are listed


@dataclass(frozen=True, slots=True)
class Tool:
    names: tuple[str, ...]  # programs in the PATH
    what: str
    places: tuple[str, ...] = ()  # where Windows installers put it
    code: bool = False  # it runs what is written in a file, whatever that is
    get: str = ""  # the maker's page


TOOLS: dict[str, Tool] = {
    "python": Tool(("python", "python3"), "runs a script file, never -c or -m: python name.py", (r"%LOCALAPPDATA%\Programs\Python\Python3*\python.exe", r"%ProgramFiles%\Python3*\python.exe"), True, "https://www.python.org"),
    "node": Tool(("node",), "runs a script file, never -e: node name.js", (r"%ProgramFiles%\nodejs\node.exe",), True, "https://nodejs.org"),
    "iverilog": Tool(("iverilog",), "translates Verilog for a simulation: iverilog -g2012 -Wall -o sim.vvp design.v test.v", (r"C:\iverilog\bin\iverilog.exe", r"%ProgramFiles%\iverilog\bin\iverilog.exe", r"C:\oss-cad-suite\bin\iverilog.exe"), False, "https://steveicarus.github.io/iverilog/"),
    "vvp": Tool(("vvp",), "runs the simulation: vvp -n sim.vvp", (r"C:\iverilog\bin\vvp.exe", r"%ProgramFiles%\iverilog\bin\vvp.exe", r"C:\oss-cad-suite\bin\vvp.exe"), True, "https://steveicarus.github.io/iverilog/"),
    "yosys": Tool(("yosys",), "turns Verilog into gates and counts them, with a script file: yosys -s synth.ys", (r"C:\oss-cad-suite\bin\yosys.exe",), True, "https://github.com/YosysHQ/oss-cad-suite-build"),
    "ngspice": Tool(("ngspice_con", "ngspice"), "simulates an analog circuit: ngspice -b circuit.cir", (r"C:\Spice64\bin\ngspice_con.exe", r"%ProgramFiles%\Spice64\bin\ngspice_con.exe"), True, "https://ngspice.sourceforge.io"),
    "kicad-cli": Tool(("kicad-cli",), "checks and exports circuit boards: kicad-cli sch erc x.kicad_sch, kicad-cli pcb drc x.kicad_pcb, kicad-cli pcb export gerbers x.kicad_pcb", (r"%ProgramFiles%\KiCad\*\bin\kicad-cli.exe", r"%LOCALAPPDATA%\Programs\KiCad\*\bin\kicad-cli.exe"), False, "https://www.kicad.org"),
    "openscad": Tool(("openscad",), "makes a 3D part or a picture of it from a .scad file: openscad -o part.stl part.scad, openscad -o part.png part.scad", (r"%ProgramFiles%\OpenSCAD\openscad.com", r"%ProgramFiles%\OpenSCAD\openscad.exe"), False, "https://openscad.org"),
    "gcc": Tool(("gcc",), "translates C: gcc -Wall -o name.exe name.c", (r"C:\msys64\*\bin\gcc.exe",), False, "https://www.msys2.org"),
    "ffmpeg": Tool(("ffmpeg",), "changes films and sound: ffmpeg -n -i in.mp4 out.mp3", (), False, "https://ffmpeg.org"),
    "magick": Tool(("magick",), "changes pictures: magick in.png -resize 800x out.png", (r"%ProgramFiles%\ImageMagick*\magick.exe",), False, "https://imagemagick.org"),
    "pandoc": Tool(("pandoc",), "changes documents: pandoc in.md -o out.docx", (r"%LOCALAPPDATA%\Pandoc\pandoc.exe", r"%ProgramFiles%\Pandoc\pandoc.exe"), False, "https://pandoc.org"),
    "soffice": Tool(("soffice",), "changes office files: soffice --headless --convert-to pdf in.docx", (r"%ProgramFiles%\LibreOffice\program\soffice.com",), False, "https://www.libreoffice.org"),
}  # fmt: skip

# What a script would do beyond its own folder. It is told to the user with the question, and asked about every time.
_REACHES = (
    (re.compile(r"(?<![\w.])remove\s*\(|\b(?:rmtree|os\.remove|os\.unlink|os\.rmdir|unlink|rmdir|removedirs|send2trash|fs\.rm\w*)\s*\("), "deletes files"),
    (re.compile(r"\b(?:urllib|requests|httpx|aiohttp|socket|ftplib|smtplib|paramiko|https?\.(?:get|request)|fetch\s*\(|require\(['\"](?:https?|net|dgram)['\"]\))"), "uses the internet"),
    (re.compile(r"\b(?:subprocess|os\.system|os\.popen|os\.exec\w*|os\.spawn\w*|child_process|ShellExecute|startfile|\$system)\b|(?<![\w.])(?:popen|system)\s*\(|(?:^|;)\s*(?:shell|exec|system|!)\s*[\w-]", re.MULTILINE), "starts other programs"),
    (re.compile(r"\b(?:winreg|ctypes|win32api|win32com|pyautogui|pynput|keyboard)\b"), "reaches into Windows"),
    (re.compile(r"(?<![\w.])(?:eval|exec|compile|__import__)\s*\(|\bbase64\b|\bmarshal\b|\bimportlib\b|\bgetattr\s*\(\s*(?:os|sys|shutil|builtins)\b"), "holds hidden or made-up code"),
    (re.compile(r"\bos\.environ\b|\bgetenv\b|process\.env\b|\.ssh\b|\bcredential|Login Data"), "reads settings or passwords"),
    (re.compile(r"(?<![\w.])(?:[A-Za-z]:[\\/]|\\\\\w|/(?:home|etc|usr|mnt|root)/)|Path\.home\(\)|expanduser|\.\.[\\/]"), "goes outside its folder"),
)
_SECRET = re.compile(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH", re.IGNORECASE)
_NAME = re.compile(r"[\w][\w .()+-]{0,80}(?:[\\/][\w][\w .()+-]{0,80}){0,3}")
# Windows starts these with a double click, or another program does it by itself.
NEVER_WRITTEN = re.compile(r"\.(?:exe|dll|com|scr|bat|cmd|ps1|psm1|vbs|vbe|wsf|wsh|hta|msi|msc|reg|lnk|url|jar|cpl|inf|pif|scf|sys|appref-ms|xlsm|docm|pptm)$", re.IGNORECASE)


def find(name: str) -> str:
    """Where a program is, or ""."""
    tool = TOOLS.get(name)
    if tool is None:
        return ""
    for n in tool.names:
        place = shutil.which(n)
        if place and "WindowsApps" not in place:  # there Windows keeps stand-ins that only open its shop
            return place
    for pattern in tool.places:
        if "%" in (whole := os.path.expandvars(pattern)):
            continue
        if found := sorted(glob.glob(whole)):
            return found[-1]
    if name == "python" and not getattr(sys, "frozen", False):
        return sys.executable
    return ""


def on_this_pc() -> dict[str, str]:
    return {name: place for name in TOOLS if (place := find(name))}


_SAYS_NO = re.compile(r"^\s*(?:FAIL(?:ED|URES?)?\b(?!\s*[:=]?\s*(?:0|none|no)\s*$)|not ok\b)", re.MULTILINE)


@dataclass
class Result:
    """What came of one action. The number is how the AI names it as a proof."""

    number: int
    what: str
    ok: bool
    text: str
    change: int  # how many times a file had been changed until then
    ran: bool = False
    seconds: float = 0.0
    files: dict[str, int] = field(default_factory=dict)  # which version of each file was there

    def told(self, most: int = SHOWN) -> str:
        text = self.text.strip()
        if len(text) > most:  # the beginning says what it is, the end what came out
            text = f"{text[: most // 3]}\n… ({len(text) - most} letters left out) …\n{text[-2 * most // 3 :]}"
        return f"[{self.number}] {self.what} -> {'ok' if self.ok else 'FAILED'}" + (f"\n{text}" if text else "")


def measured(part: Path) -> str:
    """The real size of a 3D part, from its file: what the code meant is no proof. "60 x 40 x 5 mm, 11843 cubic mm"."""
    raw = part.read_bytes()
    count = int.from_bytes(raw[80:84], "little") if len(raw) >= 84 else 0
    if count and len(raw) == 84 + 50 * count:
        numbers = [v for i in range(count) for v in struct.unpack_from("<9f", raw, 84 + 50 * i + 12)]
    else:
        numbers = [float(v) for m in re.finditer(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", raw) for v in m.groups()]
    if not numbers or len(numbers) % 9:
        return ""
    corners = list(zip(numbers[::3], numbers[1::3], numbers[2::3], strict=True))
    size = ", ".join(f"{max(c[i] for c in corners) - min(c[i] for c in corners):g} mm along {axis}" for i, axis in enumerate("xyz"))
    volume = sum(a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2]) + a[2] * (b[0] * c[1] - b[1] * c[0]) for a, b, c in zip(corners[::3], corners[1::3], corners[2::3], strict=True)) / 6
    return f"{size}, {abs(volume):.0f} cubic mm of material"


@dataclass
class Bench:
    folder: Path
    tools: dict[str, str] = field(default_factory=lambda: on_this_pc())  # noqa: PLW0108 - looked up when it is needed
    results: list[Result] = field(default_factory=list)
    changes: int = 0
    versions: dict[str, int] = field(default_factory=dict)  # of each file that was written: the number of the change

    # ------------------------------------------------------------------ files

    def path(self, name: str) -> Path:
        """A file of this work. Any other place is refused."""
        name = name.strip().strip("\"'").replace("\\", "/")
        if not _NAME.fullmatch(name) or any(part in ("", ".", "..") or part != part.rstrip(" .") for part in name.split("/")):
            raise ValueError(f"“{name[:60]}” is no plain file name. Use a name like design.v; everything stays in the folder of this work")
        if re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)", name.split("/")[-1].split(".")[0], re.IGNORECASE):
            raise ValueError(f"Windows keeps the name “{name}” for itself")
        whole = (self.folder / name).resolve()
        if not whole.is_relative_to(self.folder.resolve()):
            raise ValueError("that is outside the folder of this work")
        return whole

    def write(self, name: str, text: str, add: bool = False) -> Result:
        path = self.path(name)
        if NEVER_WRITTEN.search(path.name):
            raise ValueError(f"I do not write files like “{path.suffix}”, which Windows starts by itself")
        before = path.read_text(encoding="utf-8") if add and path.is_file() else ""
        whole = before + ("" if not before or before.endswith("\n") else "\n") + text
        if len(whole) > MOST_LETTERS:
            raise ValueError("that file would be too large")
        self._changed(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(whole if whole.endswith("\n") else whole + "\n", encoding="utf-8", newline="\n")
        return self.note(f"{'added to' if before else 'wrote'} {name} ({whole.count(chr(10)) + 1} lines)", True, "")

    def replace(self, name: str, old: str, new: str) -> Result:
        """Change one place. It must be there exactly once, so that nothing else is changed by mistake."""
        text = self.path(name).read_text(encoding="utf-8")
        if old == new:
            raise ValueError("old and new text are the same, so nothing would change")
        if not old.strip() or text.count(old) != 1:
            raise ValueError(f"the old text is {'not' if text.count(old) == 0 else f'{text.count(old)} times'} in {name}. Read the file, and copy a longer piece of it exactly")
        self._changed(self.path(name))
        self.path(name).write_text(text.replace(old, new), encoding="utf-8", newline="\n")
        return self.note(f"changed {name}", True, "")

    def _changed(self, path: Path) -> None:
        self.changes += 1
        if path.is_file() and str(path) not in self.versions:  # a program made it: any earlier result may have used it
            for r in self.results:
                r.files[str(path)] = 0
        self.versions[str(path)] = self.changes

    def read(self, name: str) -> Result:
        return self.note(f"read {name}", True, self.path(name).read_text(encoding="utf-8", errors="replace"))

    def files(self) -> list[str]:
        found = sorted(p for p in self.folder.rglob("*") if p.is_file()) if self.folder.is_dir() else []
        return [f"{p.relative_to(self.folder).as_posix()} ({p.stat().st_size} bytes)" for p in found[:KEPT_FILES]]

    def note(self, what: str, ok: bool, text: str, ran: bool = False, seconds: float = 0.0) -> Result:
        self.results.append(Result(len(self.results) + 1, what, ok, text, self.changes, ran, seconds, dict(self.versions)))
        return self.results[-1]

    # --------------------------------------------------------------- programs

    def command(self, line: str) -> list[str]:
        """The words of a command, if it is one that may be started here. There is no shell, so nothing can be hidden behind the first program."""
        bare = re.sub(r"\"[^\"]*\"|'[^']*'", "", line)
        if not line.strip() or "\n" in line.strip() or re.search(r"[|<>&;`^]|\$\(|%\w+%", bare):
            raise ValueError("one program at a time, without |, >, && or ;. To keep what it writes, let the program write a file itself")
        words = [w.strip("\"'") for w in shlex.split(line.strip().replace("\\", "/"), posix=False)]
        name = re.sub(r"\.(?:exe|com)$", "", words[0].lower())
        name = "python" if name in ("py", "python3") else name
        if name not in TOOLS:
            own = (self.folder / words[0]).resolve()
            if own.is_relative_to(self.folder.resolve()) and own.is_file() and own.suffix.lower() in (".exe", "") and any(r.ran and r.ok and r.what.startswith("ran gcc") for r in self.results):
                return [str(own), *(self._word(w) for w in words[1:])]
            raise LookupError(f"“{words[0]}” is none of the programs I start. These are here: {', '.join(self.tools) or 'none'}")
        if name not in self.tools:
            raise LookupError(f"{name} is not on this PC. It is free: {TOOLS[name].get}. These are here: {', '.join(self.tools) or 'none'}")
        if any(re.match(r"-(?:wrapper|f?plugin|specs|B|L)|--?(?:lua-)?filter|-F", w) for w in words[1:]):
            raise ValueError("that option would start other programs; leave it out")
        if name in ("python", "node") and (len(words) < 2 or words[1].startswith("-")):
            raise ValueError(f"write the code into a file first, then: {name} name.{'py' if name == 'python' else 'js'}")
        return [self.tools[name], *(self._word(w) for w in words[1:])]

    def _word(self, word: str) -> str:
        """A part of a command: no place outside the folder."""
        value = word.partition("=")[2] or word
        if re.search(r"^[A-Za-z]:|^~|(?<![\w)\] -])/|(?:^|\W)[A-Za-z]:/|^-\w/", value) or ".." in re.split(r"[\\/]", value) or re.match(r"\w+://", value):
            raise ValueError(f"“{word[:60]}” is outside the folder of this work. Use only the names of files in it")
        return word

    def scripts(self, words: list[str]) -> list[Path]:
        """The files with code that this command would run."""
        name = next((n for n, place in self.tools.items() if place == words[0]), "")
        if not name:  # a program that was made here
            return [p for p in sorted(self.folder.rglob("*")) if p.suffix in (".c", ".h")] + [Path(words[0])]
        if name not in TOOLS or not TOOLS[name].code:
            return []
        named = [p for w in words[1:] if (p := self.folder / w).is_file()]
        # a script can use the others beside it, and a simulation was made from all of these
        beside = {"python": (".py", ".pyw"), "node": (".js", ".mjs", ".cjs"), "vvp": (".v", ".sv", ".vh"), "yosys": (".ys", ".tcl"), "ngspice": (".cir", ".sp", ".net", ".lib", ".spiceinit")}.get(name, ())
        return named + [p for p in sorted(self.folder.rglob("*")) if p.is_file() and p.suffix.lower() in beside and p not in named]

    def reaches(self, words: list[str]) -> list[str]:
        """What the code would do beyond its folder, as far as its words tell it. Not finding anything proves nothing."""
        code = "\n".join([*words[1:], ""]) + "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in self.scripts(words) if p.suffix.lower() not in (".vvp", ".exe", ""))
        return [told for pattern, told in _REACHES if pattern.search(code)]

    def seal(self, words: list[str]) -> str:
        """The command together with the code it runs: an Allow for one is no Allow for another."""
        seal = hashlib.sha256("\0".join(words).encode())
        for path in self.scripts(words):
            seal.update(path.name.encode() + b"\0" + path.read_bytes())
        return seal.hexdigest()

    def run(self, words: list[str], shown: str, stopped: Callable[[], bool], longest: float = LONGEST) -> Result:
        """Start the program, wait for its end, and keep what it wrote."""
        clean = {k: v for k, v in os.environ.items() if not _SECRET.search(k)}
        clean |= {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1"}
        before = self._look()
        began = time.monotonic()
        with tempfile.TemporaryFile() as out:
            process = subprocess.Popen(words, cwd=str(self.folder), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=clean,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)  # fmt: skip
            end = _together(process)
            why = ""
            try:
                while process.poll() is None:
                    if stopped():
                        why = "stopped by the user"
                    elif time.monotonic() - began > longest:
                        why = f"it did not end within {longest:.0f} seconds, so I stopped it"
                    elif os.fstat(out.fileno()).st_size > 20_000_000:
                        why = "it wrote without an end, so I stopped it"
                    if why:
                        break
                    time.sleep(0.05)
            finally:
                end()
            process.wait(timeout=10)
            out.seek(0)
            text = out.read(400_000).decode("utf-8", errors="replace").replace("\r\n", "\n")
        now = self._look()
        made = [n for n, seen in now.items() if before.get(n) != seen]
        text = self._with_lines(text.strip()) or "(it wrote nothing)"
        if made:
            text += f"\nnew or changed files: {', '.join(made[:12])}"
        for n in made:
            if n.lower().endswith(".stl") and (size := measured(self.folder / n)):
                text += f"\n{n} measured: {size}"
        if not why and process.returncode == 0 and _SAYS_NO.search(text):  # a simulator ends well, whatever the test found
            why = "exit code 0, but its own check says FAIL"
        return self.note(f"ran {shown}", not why and process.returncode == 0, f"{text}\n{why or f'exit code {process.returncode}'}", True, time.monotonic() - began)

    def _with_lines(self, text: str) -> str:
        """"test.v:7: error" says little to somebody who cannot count lines: the line itself is put under it."""
        told: list[str] = []
        seen: set[tuple[str, ...]] = set()
        for line in text.split("\n"):
            told.append(line)
            m = re.match(r"\s*(?:File \")?([\w./ -]+\.\w+)(?::|\", line )(\d+)", line)
            if m is None or m.groups() in seen or len(seen) >= 8 or not (self.folder / m[1]).is_file():
                continue
            seen.add(m.groups())
            lines = (self.folder / m[1]).read_text(encoding="utf-8", errors="replace").split("\n")
            if 0 < int(m[2]) <= len(lines) and (there := lines[int(m[2]) - 1].strip()):
                told.append(f"    that line is: {there[:140]}")
        return "\n".join(told)

    def _look(self) -> dict[str, tuple[int, int]]:
        return {p.relative_to(self.folder).as_posix(): ((s := p.stat()).st_size, s.st_mtime_ns) for p in self.folder.rglob("*") if p.is_file()}

    def fresh(self, number: int) -> Result | None:
        """The result with this number, if it can still prove something: it went well, and no file that was there then was
        changed after it. A file that was made later cannot have been a part of it."""
        found = self.results[number - 1] if 0 < number <= len(self.results) else None
        return found if found and found.ok and all(self.versions.get(name) == version for name, version in found.files.items()) else None

    def only_built(self, result: Result | None) -> bool:
        """A program that turns code into another program shows that the code can be read, not that it works."""
        return bool(result and result.ran and re.match(r"ran (?:iverilog|gcc)\b", result.what))


def _together(process: subprocess.Popen[bytes]) -> Callable[[], None]:
    """What ends the program with everything it started."""
    if os.name != "nt" or not hasattr(process, "_handle"):
        def end() -> None:
            if process.poll() is None:
                process.kill()
        return end
    from . import brain, winapi

    job = brain._die_with_us(process)

    def close() -> None:
        winapi.kernel32.CloseHandle(job)
        if process.poll() is None:
            process.kill()
    return close


def folder_for(task: str, home: Path) -> Path:
    """A new folder with a name made of the task: "Sky Agent/4 bit counter"."""
    words = re.sub(r"[^\w ]+", " ", task).split()
    small = {"a", "an", "the", "me", "please", "can", "could", "you", "design", "make", "create", "build", "write", "develop", "for", "with", "and", "that", "of", "to", "in", "it", "my", "program", "generate"}
    name = " ".join([w for w in words if w.lower() not in small][:5])[:48].strip() or "work"
    folder, n = home / name, 2
    while folder.exists():
        folder, n = home / f"{name} {n}", n + 1
    return folder
