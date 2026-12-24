"""Coding questions on REAL Windows, in real Edge, in a plain box and in the real Monaco, CodeMirror and Ace: the code is written, run,
and only the wrong lines are mended. The answers of the AI are fixed; no AI is asked and nothing leaves this computer.
It uses the real mouse, keyboard and clipboard: only for a computer that nobody works on, such as GitHub's.
    python practice/real_code.py <folder for pictures> <folder with node_modules and cm.js> [area ace cm monaco]
What stands in the editor is told by the editor itself to a small server here, not by Sky."""
import functools, http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time, urllib.parse
root = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root), str(root / "practice")]
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse and the keyboard; set SKY_REAL=1 on a computer that nobody works on")
OUT, LIB = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
from run_python import run_python  # noqa: E402
from skyagent import agent as am, inputs, screen, taskbrain, winapi  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

LONG = "    # " + "a remark that is so long that a plain box has to break it into several lines, " * 3
BROKEN = f'def total(prices):\n{LONG.rstrip()}\n    result = 0\n    for price in prices:\n        if price > 0:\n            result += prise\n    return result\n\n\nprint(total([3, -1, 4]))'
CASES = {
    "write": dict(question="Write a Python function called reverse_list that takes a list and returns a new list with the same things in reverse order.", code="def reverse_list(items):\n    pass",
                  tests="for x, y in (([1, 2, 3], [3, 2, 1]), ([], [])):\n    print(reverse_list(x), 'expected', y)\nassert reverse_list([1, 2, 3]) == [3, 2, 1], 'wrong answer'\nprint('2 of 2 tests passed')",
                  words="write the code for this question and run it, and if there is an error correct only that line",
                  answers=[{"plan": "", "code": "def reverse_list(items):\n    result = []\n    for x in items:\n        if True:\n            result.insert(0, y)\n    return result"},
                           {"why": "y", "fine": False, "changes": [{"first": 5, "last": 5, "new": "result.append(x)"}]},
                           {"why": "order", "fine": False, "changes": [{"first": 5, "last": 5, "new": "            result.insert(0, x)"}, {"first": 4, "last": 4, "new": "        if x is not None:"}]}],
                  end="def reverse_list(items):\n    result = []\n    for x in items:\n        if x is not None:\n            result.insert(0, x)\n    return result", runs=3),
    "mend": dict(question="This Python program should print the sum of the prices above zero, which is 7.", code=BROKEN, tests="", words="run the code and fix the error",
                 answers=[{"why": "name", "fine": False, "changes": [{"first": 6, "last": 6, "new": "            result += price"}]}, {"why": "", "fine": True, "changes": []}],
                 end=BROKEN.replace("prise", "price"), runs=2),
    "lines": dict(question="This Python program should print the words tea and milk, each in its own line.", code="def show(words):\n    for word in words\n        print(word)\n        print(word)\nshow(['tea', 'milk'])", tests="",
                  words="run this code and correct the errors, only the wrong lines",
                  answers=[{"why": "colon", "fine": False, "changes": [{"first": 2, "last": 2, "new": "    for word in words:"}]}, {"why": "twice", "fine": False, "changes": [{"first": 3, "last": 4, "new": "        print(word)"}]},
                           {"why": "", "fine": True, "changes": []}],
                  end="def show(words):\n    for word in words:\n        print(word)\nshow(['tea', 'milk'])", runs=3),
}  # fmt: skip
told: list[dict] = []


class Server(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = urllib.parse.urlsplit(path).path
        if path.startswith("/lib/"):
            return str(LIB / ("cm.js" if path == "/lib/cm.js" else f"node_modules/{path[5:]}"))
        return str(root / "practice" / "code.html")

    def answer(self, what):
        raw = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.startswith("/case"):
            return self.answer({k: v for k, v in CASES[self.path.split("=")[1]].items() if k in ("question", "code", "tests")})
        super().do_GET()

    def do_POST(self):
        new = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/run":
            time.sleep(0.5)
            return self.answer(run_python(new["code"], new["tests"]))
        told.append(new)
        self.answer(None)

    def log_message(self, *_): pass


class Fixed:
    title, online = "fixed answers", False

    def __init__(self, answers): self.answers, self.shown = list(answers), []

    def decide(self, messages, form, stop, most=0, deep=False):
        self.shown.append(messages[-1]["content"])
        return self.answers.pop(0)


class Host:
    def status(self, x="", *a, **k): print("     .", str(x)[:230].replace("\n", " / "), flush=True)
    def say(self, *a, **k): pass
    point = draw = clear_drawings = start_research = say
    def confirm(self, what, *a): asked.append(what); return True
    def ask(self, q): print("      asked:", q[:200]); return None
    def own_window(self, h): return False
    def target_window(self): return winapi.root_window(winapi.foreground_window())


def picture(name):
    try:
        screen.grab(winapi.Rect(0, 0, winapi.user32.GetSystemMetrics(0), winapi.user32.GetSystemMetrics(1))).save(OUT / f"code-{name}.png")
    except Exception as error:
        print("no picture:", error)


asked: list[str] = []
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Server))
threading.Thread(target=server.serve_forever, daemon=True).start()
browser = next(p for p in (pathlib.Path(os.environ[v]) / r"Microsoft\Edge\Application\msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles") if v in os.environ) if p.exists())
agent, good, count = am.Agent(Settings(), Host()), 0, 0
small = b"(\0\0\0\x02\0\0\0\x02\0\0\0\x01\0\x18\0" + bytes(24) + bytes(range(16))  # a picture of four points, as programs put it on the clipboard
for kind in sys.argv[3:] or ("area", "ace", "cm", "monaco"):
    for name, case in CASES.items():
        count += 1
        told.clear()
        asked.clear()
        mind = Fixed(case["answers"])
        taskbrain.choose = lambda settings, m=mind: m
        print(f"\n== {kind}, {name}", flush=True)
        program = subprocess.Popen([str(browser), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={tempfile.mkdtemp()}", "--window-size=1000,760", "--window-position=10,10", f"http://127.0.0.1:{server.server_port}/?k={kind}&c={name}"])
        for _ in range(80):
            time.sleep(0.4)
            if told:
                break
        time.sleep(2.5)
        window = next((w for w in winapi.app_windows() if w.title.startswith("Code Corner")), None)
        if not told or window is None:
            print("FAIL no page:", told, [w.title for w in winapi.app_windows()])
            picture(f"none-{kind}-{name}")
        else:
            winapi.focus_window(window.hwnd)
            time.sleep(1)
            now = screen.observe(None)
            print("     boxes:", [(e.name[:30], e.class_name[:40], e.rect) for e in now.elements if e.editable], "| hidden:", [(e.name[:30], e.class_name[:40], e.rect) for e in screen.hidden_inputs(window.hwnd)], flush=True)
            picture_kept = name == "mend"
            inputs._put_back([(8, small)]) if picture_kept else inputs.to_clipboard("words of the user")
            started = time.monotonic()
            try:
                result = agent.run(case["words"], Control())
            except Exception as error:
                import traceback
                traceback.print_exc()
                result = am.RunResult(f"{type(error).__name__}: {error}", False, [])
            took, runs = time.monotonic() - started, [t["code"] for t in told if t["what"] == "run"]
            kept = (8, small) in [(f, d[: len(small)]) for f, d in inputs._whole_clipboard() or []] if picture_kept else inputs.clipboard_text() == "words of the user"
            whole = "whole code again" in result.summary
            right = bool(result.success and runs and runs[-1].rstrip("\n") == case["end"] and len(runs) == case["runs"] and not whole and kept and len(asked) == 1 and not mind.answers)
            good += right
            print("OK  " if right else "FAIL", f"{kind} {name} {took:.1f} s, {len(runs)} runs, clipboard {'kept' if kept else 'LOST'}, asked {len(asked)} |", result.summary[:600].replace("\n", " / "), flush=True)
            if not right:
                picture(f"fault-{kind}-{name}")
                for code in runs:
                    print("       ran:", json.dumps(code))
                print("       last shown to the AI:", mind.shown[-1][-900:] if mind.shown else "nothing")
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(program.pid)], capture_output=True)
        if window:
            winapi.user32.PostMessageW(window.hwnd, 0x10, 0, 0)
        time.sleep(1.5)
print(f"\n{good} of {count} right")
sys.stdout.flush()
os._exit(0 if good == count else 1)
